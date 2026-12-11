from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest


@pytest.mark.parametrize("decision,restock,balance,stock", [
    ("approve", True, 100, 8),
    ("approve", False, 100, 6),
    ("reject", False, 75, 6),
])
def test_delivered_item_return(client, postgres_dsn, shop, buyer_address, decision, restock, balance, stock):
    owner = shop["buyer"]["headers"]
    other = shop["other"]["headers"]
    admin = shop["admin"]["headers"]
    product_id = shop["product"]
    assert client.post("/cart/items", headers=owner, json={
        "product_id": product_id, "quantity": 2,
    }).status_code == 201
    checkout = client.post("/orders/checkout", headers=owner, json={"address_id": buyer_address})
    assert checkout.status_code == 201
    order = checkout.json()
    url = f"/orders/{order['id']}/returns"
    payload = {"order_item_id": order["items"][0]["id"], "reason": "Item did not fit"}

    assert client.post(url, headers=owner, json=payload).status_code == 409
    assert client.post(url, headers=other, json=payload).status_code == 404
    for status in ("Shipped", "Out for Delivery", "Delivered"):
        assert client.patch(f"/orders/{order['id']}/fulfillment", headers=admin, json={
            "status": status,
        }).status_code == 200
    # Refund is based on the sale snapshot, even after catalog prices change.
    with psycopg.connect(postgres_dsn) as conn:
        conn.execute("UPDATE shop_products SET price=40 WHERE id=%s", (product_id,))

    request = client.post(url, headers=owner, json=payload)
    assert request.status_code == 201
    return_id = request.json()["id"]
    assert client.post(url, headers=owner, json=payload).status_code == 409
    assert client.get(url, headers=other).status_code == 404
    assert client.get("/orders/admin/returns", headers=other).status_code == 403
    pending = client.get("/orders/admin/returns", headers=admin)
    assert pending.status_code == 200 and any(record["id"] == return_id for record in pending.json())

    decision_payload = {"decision": decision, "restock": restock}
    assert client.patch(f"{url}/{return_id}", headers=owner, json=decision_payload).status_code == 403
    with ThreadPoolExecutor(max_workers=2) as workers:
        decisions = list(workers.map(lambda _: client.patch(
            f"{url}/{return_id}", headers=admin, json=decision_payload,
        ), range(2)))
    assert sorted(response.status_code for response in decisions) == [200, 409]
    result = client.get(url, headers=owner).json()[0]
    assert result["status"] == {"approve": "approved", "reject": "rejected"}[decision]
    assert result["refund_amount"] == (25 if decision == "approve" else None)
    assert result["restocked"] is restock
    assert client.get("/wallet", headers=owner).json()["balance"] == balance
    assert client.get(f"/products/{product_id}").json()["stock"] == stock
    with psycopg.connect(postgres_dsn) as conn:
        linked_refund = conn.execute(
            """
            SELECT t.type, t.amount FROM shop_order_returns r
            JOIN shop_wallet_transactions t ON t.id = r.wallet_transaction_id
            WHERE r.id = %s
            """,
            (return_id,),
        ).fetchone()
    assert linked_refund == (("Credit", 25) if decision == "approve" else None)
