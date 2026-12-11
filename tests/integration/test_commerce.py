import psycopg
import pytest


@pytest.mark.parametrize("quantity", [2, 9])
def test_checkout_and_refund(client, postgres_dsn, shop, buyer_address, quantity):
    headers = shop["buyer"]["headers"]
    product = shop["product"]
    assert client.post("/cart/items", headers=headers, json={
        "product_id": product, "quantity": quantity,
    }).status_code == 201

    response = client.post("/orders/checkout", headers=headers, json={"address_id": buyer_address})
    if quantity > 8:
        assert response.status_code == 400
        assert client.get("/wallet", headers=headers).json()["balance"] == 100
        assert client.get(f"/products/{product}").json()["stock"] == 8
        assert client.get("/cart", headers=headers).json()[0]["quantity"] == quantity
        assert client.get("/orders", headers=headers).json() == []
        return

    assert response.status_code == 201
    order = response.json()
    order_id = order["id"]
    assert order["total_amount"] == 25
    assert order["items"][0]["quantity"] == 2
    detail = client.get(f"/orders/{order_id}", headers=headers)
    assert detail.status_code == 200 and detail.json()["id"] == order_id
    invoice = client.get(f"/orders/{order_id}/invoice", headers=headers)
    assert invoice.status_code == 200 and invoice.content.startswith(b"%PDF-")
    assert client.get("/cart", headers=headers).json() == []
    assert client.get("/wallet", headers=headers).json()["balance"] == 75
    assert client.get(f"/products/{product}").json()["stock"] == 6
    assert client.post(f"/orders/{order_id}/cancel", headers=headers).status_code == 200
    assert client.post(f"/orders/{order_id}/cancel", headers=headers).status_code == 400
    assert client.get("/wallet", headers=headers).json()["balance"] == 100
    assert client.get(f"/products/{product}").json()["stock"] == 8
    with psycopg.connect(postgres_dsn) as conn:
        ledger = conn.execute(
            """
            SELECT t.type, t.amount FROM shop_wallet_transactions t
            JOIN shop_wallets w ON w.id=t.wallet_id WHERE w.user_id=%s ORDER BY t.id
            """, (shop["buyer"]["id"],),
        ).fetchall()
    assert ledger == [("Debit", 25), ("Credit", 25)]


def test_response_lookup_error_rolls_back_checkout(client, shop, buyer_address, monkeypatch):
    from asyncpg import UndefinedColumnError

    async def broken_projection(*args, **kwargs):
        raise UndefinedColumnError("synthetic internal field name")

    monkeypatch.setattr("app.orders.routes.get_order_with_items", broken_projection)
    headers = shop["buyer"]["headers"]
    assert client.post("/cart/items", headers=headers, json={
        "product_id": shop["product"], "quantity": 1,
    }).status_code == 201
    response = client.post("/orders/checkout", headers=headers, json={"address_id": buyer_address})
    assert response.status_code == 500
    assert response.json() == {"detail": "Database operation failed"}
    assert client.get("/wallet", headers=headers).json()["balance"] == 100
    assert client.get("/orders", headers=headers).json() == []
    assert client.get("/cart", headers=headers).json()[0]["quantity"] == 1


def test_simultaneous_checkout_on_one_cart_charges_once(client, shop, buyer_address):
    from concurrent.futures import ThreadPoolExecutor

    headers = shop["buyer"]["headers"]
    assert client.post("/cart/items", headers=headers, json={
        "product_id": shop["product"], "quantity": 2,
    }).status_code == 201
    with ThreadPoolExecutor(max_workers=2) as workers:
        statuses = workers.map(lambda _: client.post(
            "/orders/checkout", headers=headers, json={"address_id": buyer_address},
        ).status_code, range(2))
        assert sorted(statuses) == [201, 400]
    assert client.get("/wallet", headers=headers).json()["balance"] == 75
    assert client.get(f"/products/{shop['product']}").json()["stock"] == 6
    assert len(client.get("/orders", headers=headers).json()) == 1


def test_idempotent_checkout_reuses_order_under_concurrent_requests(client, shop, buyer_address):
    from concurrent.futures import ThreadPoolExecutor

    owner = shop["buyer"]["headers"]
    headers = owner | {"Idempotency-Key": "fixture-order-attempt"}
    assert client.post("/cart/items", headers=owner, json={
        "product_id": shop["product"], "quantity": 2,
    }).status_code == 201

    def checkout(_):
        return client.post("/orders/checkout", headers=headers, json={"address_id": buyer_address})

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = workers.map(checkout, range(2))
    assert first.status_code == second.status_code == 201
    order = first.json()
    assert order == second.json()
    assert order["total_amount"] == sum(item["line_total"] for item in order["items"])
    assert client.get("/wallet", headers=owner).json()["balance"] == 75
    assert client.get(f"/products/{shop['product']}").json()["stock"] == 6
    assert len(client.get("/orders", headers=owner).json()) == 1
    assert client.post("/orders/checkout", headers=headers, json={
        "address_id": buyer_address + 1,
    }).status_code == 409

    # A newer cart does not turn an earlier request into another charge.
    assert client.post("/cart/items", headers=owner, json={
        "product_id": shop["product"], "quantity": 1,
    }).status_code == 201
    assert checkout(None).json()["id"] == order["id"]
    assert client.get("/cart", headers=owner).json()[0]["quantity"] == 1


def test_checkout_rejects_deactivated_cart_item_without_charge(client, postgres_dsn, shop, buyer_address):
    headers = shop["buyer"]["headers"]
    assert client.post("/cart/items", headers=headers, json={
        "product_id": shop["product"], "quantity": 1,
    }).status_code == 201
    with psycopg.connect(postgres_dsn) as conn:
        conn.execute("UPDATE shop_products SET is_active=false WHERE id=%s", (shop["product"],))
    response = client.post("/orders/checkout", headers=headers, json={"address_id": buyer_address})
    assert response.status_code == 400
    assert client.get("/wallet", headers=headers).json()["balance"] == 100
    assert client.get("/orders", headers=headers).json() == []


def test_checkout_keeps_price_snapshot_during_catalog_update(client, postgres_dsn, shop, buyer_address):
    import time
    from concurrent.futures import ThreadPoolExecutor

    headers = shop["buyer"]["headers"]
    product = shop["product"]
    assert client.post("/cart/items", headers=headers, json={
        "product_id": product, "quantity": 2,
    }).status_code == 201

    with ThreadPoolExecutor(max_workers=1) as workers:
        with psycopg.connect(postgres_dsn) as inventory_lock:
            inventory_lock.execute(
                "SELECT product_id FROM shop_inventory WHERE product_id=%s FOR UPDATE", (product,),
            )
            pending = workers.submit(
                client.post, "/orders/checkout", headers=headers, json={"address_id": buyer_address},
            )
            with psycopg.connect(postgres_dsn, autocommit=True) as admin:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    waiting = admin.execute("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_stat_activity
                            WHERE query LIKE 'SELECT public.checkout(%' AND wait_event_type = 'Lock'
                        )
                        """).fetchone()[0]
                    if waiting:
                        break
                    time.sleep(0.02)
                assert waiting, "Checkout did not reach the locked inventory row"
                admin.execute("UPDATE shop_products SET price=30 WHERE id=%s", (product,))
        result = pending.result(timeout=10)

    assert result.status_code == 201
    order = result.json()
    assert order["total_amount"] == order["items"][0]["line_total"] == 25
    assert order["items"][0]["unit_price"] == 12.5
    assert client.get("/wallet", headers=headers).json()["balance"] == 75
    assert client.get(f"/products/{product}").json()["price"] == 30
