from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
import asyncpg
from app.db import get_pool
from app.errors import database_error
from app.auth.dependencies import get_current_user, is_admin, require_admin
from app.orders.queries import (
    get_order_with_items, list_user_orders, lock_checkout_request, record_checkout_order, run_checkout,
)
from app.orders.schemas import OrderOut, OrderSummary
from fastapi import Query
from app.orders.queries import list_all_orders
from app.orders.schemas import AdminOrderOut
from fastapi import Response
from app.invoices.pdf import generate_invoice_pdf
from app.orders.schemas import CheckoutRequest
from app.orders.queries import update_fulfillment_status, confirm_receipt, get_status_history
from app.orders.schemas import FulfillmentUpdate, FulfillmentOut, ReceiptConfirmOut, StatusHistoryOut
from app.orders.queries import cancel_order_db
from app.orders.schemas import CancelOrderResponse





router = APIRouter(prefix="/orders", tags=["orders"])



@router.get("", response_model=list[OrderSummary])
async def my_orders(current_user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await list_user_orders(conn, current_user["user_id"])
    return [dict(r) for r in rows]


@router.get("/admin/all", response_model=list[AdminOrderOut])
async def admin_list_orders(
    status: Literal["Pending", "Paid", "Cancelled"] | None = Query(default=None),
    admin: dict = Depends(require_admin),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await list_all_orders(conn, status)
    return [{**dict(r), "user_id": str(r["user_id"])} for r in rows]


@router.get("/{order_id}", response_model=OrderOut)
async def order_detail(order_id: int, current_user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        order, items, invoice = await get_order_with_items(order_id=order_id, conn=conn)
        if not order or str(order["user_id"]) != current_user["user_id"]:
            raise HTTPException(404, "Order not found")
    return {
        **dict(order),
        "user_id": str(order["user_id"]),
        "items": [dict(i) for i in items],
        "invoice_number": invoice["invoice_number"] if invoice else None,
    }


@router.get("/{order_id}/invoice")
async def download_invoice(order_id: int, current_user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        order, items, invoice = await get_order_with_items(conn, order_id)

    if not order:
        raise HTTPException(404, "Order not found")

    # Ownership check: only the order's own customer, or an admin, can download it
    if str(order["user_id"]) != current_user["user_id"] and not is_admin(current_user):
        raise HTTPException(404, "Order not found")

    if not invoice:
        raise HTTPException(404, "Invoice not generated for this order")

    pdf_bytes = generate_invoice_pdf(
        dict(order), [dict(i) for i in items], invoice["invoice_number"]
    )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{invoice["invoice_number"]}.pdf"'
        },
    )



@router.post("/checkout", response_model=OrderOut, status_code=201)
async def checkout(
    payload: CheckoutRequest,
    current_user: dict = Depends(get_current_user),
    idempotency_key: Annotated[str | None, Header(
        min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$",
    )] = None,
):
    user_id = current_user["user_id"]
    try:
        async with get_pool().acquire() as conn, conn.transaction():
            order_id = None
            if idempotency_key is not None:
                request = await lock_checkout_request(conn, user_id, idempotency_key, payload.address_id)
                if request["address_id"] != payload.address_id:
                    raise HTTPException(409, "Idempotency key already used for another checkout request")
                order_id = request["order_id"]

            if order_id is None:
                order_id = await run_checkout(conn, user_id, payload.address_id)
                if idempotency_key is not None:
                    await record_checkout_order(conn, user_id, idempotency_key, order_id)

            order, items, invoice = await get_order_with_items(conn, order_id)
            return OrderOut.model_validate({
                **dict(order),
                "user_id": str(order["user_id"]),
                "items": [dict(i) for i in items],
                "invoice_number": invoice["invoice_number"] if invoice else None,
            })
    except asyncpg.PostgresError as exc:
        raise database_error(exc, rejected="Checkout could not be completed") from None


@router.patch("/{order_id}/fulfillment", response_model=FulfillmentOut)
async def update_order_fulfillment(
    order_id: int, payload: FulfillmentUpdate, admin: dict = Depends(require_admin)
):
    pool = get_pool()
    async with pool.acquire() as conn:
        updated, error = await update_fulfillment_status(
            conn, order_id, payload.status, admin["user_id"]
        )
        if error:
            raise HTTPException(400, error)
    return dict(updated)


@router.post("/{order_id}/confirm-receipt", response_model=ReceiptConfirmOut)
async def confirm_order_receipt(order_id: int, current_user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        updated, error = await confirm_receipt(conn, order_id, current_user["user_id"])
        if error:
            raise HTTPException(400, error)
    return dict(updated)


@router.get("/{order_id}/status-history", response_model=list[StatusHistoryOut])
async def get_order_status_history(order_id: int, current_user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        order = await conn.fetchrow("SELECT user_id FROM shop_orders WHERE id = $1", order_id)
        if not order or (str(order["user_id"]) != current_user["user_id"] and not is_admin(current_user)):
            raise HTTPException(404, "Order not found")
        rows = await get_status_history(conn, order_id)
    return [dict(r) for r in rows]



#@routner.post decorator registers the funtion below as a handler for that endpoint
@router.post("/{order_id}/cancel", response_model=CancelOrderResponse)
async def cancel_order(order_id: int, current_user: dict = Depends(get_current_user)):
    pool = get_pool()
    try:
        async with pool.acquire() as conn:
            await cancel_order_db(conn, order_id, current_user["user_id"], is_admin(current_user))
    except asyncpg.PostgresError as exc:
        raise database_error(exc, rejected="Order cannot be cancelled") from None
    return {"message": f"Order {order_id} has been cancelled"}