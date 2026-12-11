from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.auth.dependencies import Principal, get_current_user, is_admin, require_admin
from app.db import get_pool

router = APIRouter(prefix="/orders", tags=["returns"])
OrderId = Annotated[int, Path(gt=0, le=2_147_483_647)]


class ReturnRequest(BaseModel):
    order_item_id: int = Field(gt=0, le=2_147_483_647)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ReturnDecision(BaseModel):
    decision: Literal["approve", "reject"]
    restock: bool = False

    @model_validator(mode="after")
    def check_restock(self):
        if self.restock and self.decision != "approve":
            raise ValueError("Only approved returns can be restocked")
        return self


class ReturnOut(BaseModel):
    id: int
    order_id: int
    order_item_id: int
    reason: str
    status: Literal["requested", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None
    refund_amount: float | None
    restocked: bool


@router.post("/{order_id}/returns", response_model=ReturnOut, status_code=201)
async def request_return(
    order_id: OrderId, payload: ReturnRequest,
    current_user: Principal = Depends(get_current_user),
):
    async with get_pool().acquire() as conn, conn.transaction():
        item = await conn.fetchrow(
            """
            SELECT o.status, o.fulfillment_status FROM shop_orders o
            JOIN shop_order_items i ON i.order_id = o.id
            WHERE o.id = $1 AND i.id = $2 AND o.user_id = $3
            FOR SHARE OF o
            """,
            order_id, payload.order_item_id, current_user["user_id"],
        )
        if item is None:
            raise HTTPException(404, "Order item not found")
        if item["status"] != "Paid" or item["fulfillment_status"] != "Delivered":
            raise HTTPException(409, "Returns require a paid, delivered order")
        result = await conn.fetchrow(
            """
            INSERT INTO public.shop_order_returns (order_item_id, reason)
            VALUES ($1, $2) ON CONFLICT (order_item_id) DO NOTHING
            RETURNING *, $3::integer AS order_id
            """,
            payload.order_item_id, payload.reason, order_id,
        )
        if result is None:
            raise HTTPException(409, "A return already exists for this order item")
        return ReturnOut.model_validate(dict(result))


@router.get("/admin/returns", response_model=list[ReturnOut])
async def pending_returns(
    after_id: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    _: Principal = Depends(require_admin),
):
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT r.*, i.order_id FROM public.shop_order_returns r
            JOIN shop_order_items i ON i.id = r.order_item_id
            WHERE r.status = 'requested' AND r.id > $1
            ORDER BY r.id LIMIT $2
            """,
            after_id, limit,
        )
    return [dict(row) for row in rows]


@router.get("/{order_id}/returns", response_model=list[ReturnOut])
async def list_returns(order_id: OrderId, current_user: Principal = Depends(get_current_user)):
    async with get_pool().acquire() as conn:
        order_owner = await conn.fetchval("SELECT user_id FROM shop_orders WHERE id = $1", order_id)
        if order_owner is None or (
            str(order_owner) != current_user["user_id"] and not is_admin(current_user)
        ):
            raise HTTPException(404, "Order not found")
        rows = await conn.fetch(
            """
            SELECT r.*, i.order_id FROM public.shop_order_returns r
            JOIN shop_order_items i ON i.id = r.order_item_id
            WHERE i.order_id = $1
            ORDER BY r.id
            """,
            order_id,
        )
    return [dict(row) for row in rows]


@router.patch("/{order_id}/returns/{return_id}", response_model=ReturnOut)
async def decide_return(
    order_id: OrderId, return_id: OrderId, payload: ReturnDecision,
    admin: Principal = Depends(require_admin),
):
    async with get_pool().acquire() as conn, conn.transaction():
        record = await conn.fetchrow(
            """
            SELECT r.status, o.user_id, o.status AS order_status, o.fulfillment_status,
                   i.product_id, i.quantity, i.unit_price * i.quantity AS amount
            FROM public.shop_order_returns r
            JOIN shop_order_items i ON i.id = r.order_item_id
            JOIN shop_orders o ON o.id = i.order_id
            WHERE r.id = $1 AND o.id = $2
            FOR UPDATE OF r
            """,
            return_id, order_id,
        )
        if record is None:
            raise HTTPException(404, "Return not found")
        if record["status"] != "requested":
            raise HTTPException(409, "Return has already been decided")

        amount = transaction_id = None
        new_status = "rejected"
        if payload.decision == "approve":
            if record["order_status"] != "Paid" or record["fulfillment_status"] != "Delivered":
                raise HTTPException(409, "Order is no longer eligible for a refund")
            new_status = "approved"
            amount = record["amount"]
            wallet_id = await conn.fetchval(
                """
                UPDATE shop_wallets SET balance = balance + $2
                WHERE user_id = $1 RETURNING id
                """,
                record["user_id"], amount,
            )
            if wallet_id is None:
                raise HTTPException(409, "The customer has no wallet")
            transaction_id = await conn.fetchval(
                """
                INSERT INTO shop_wallet_transactions (wallet_id, amount, type)
                VALUES ($1, $2, 'Credit') RETURNING id
                """,
                wallet_id, amount,
            )
            if payload.restock:
                restocked_id = await conn.fetchval(
                    """
                    UPDATE shop_inventory SET quantity = quantity + $2, updated_at = NOW()
                    WHERE product_id = $1 RETURNING product_id
                    """,
                    record["product_id"], record["quantity"],
                )
                if restocked_id is None:
                    raise HTTPException(409, "The product has no inventory record")

        row = await conn.fetchrow(
            """
            UPDATE public.shop_order_returns
            SET status = $2, decided_at = NOW(), decided_by = $3,
                refund_amount = $4, wallet_transaction_id = $5, restocked = $6
            WHERE id = $1
            RETURNING *, $7::integer AS order_id
            """,
            return_id, new_status, admin["user_id"], amount, transaction_id, payload.restock, order_id,
        )
        return ReturnOut.model_validate(dict(row))
