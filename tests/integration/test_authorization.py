import psycopg


def test_role_and_order_ownership(client, postgres_dsn, shop, buyer_address):
    admin = shop["admin"]["headers"]
    owner = shop["buyer"]["headers"]
    other = shop["other"]["headers"]
    product = {"category_id": shop["category"], "name": "Admin test", "price": 12}
    credit = {"user_id": str(shop["buyer"]["id"]), "amount": 10}

    for headers, expected in ((admin, (201, 200)), (other, (403, 403))):
        assert client.post("/products", headers=headers, json=product).status_code == expected[0]
        assert client.post("/wallet/credit", headers=headers, json=credit).status_code == expected[1]
        assert client.get("/analytics/sales", headers=headers).status_code == expected[1]
        assert client.get("/orders/admin/all", headers=headers).status_code == expected[1]

    assert client.post("/cart/items", headers=owner, json={
        "product_id": shop["product"], "quantity": 1,
    }).status_code == 201
    checkout = client.post("/orders/checkout", headers=owner, json={"address_id": buyer_address})
    assert checkout.status_code == 201
    path = f"/orders/{checkout.json()['id']}"
    for suffix in ("", "/invoice", "/status-history"):
        assert client.get(path + suffix, headers=owner).status_code == 200
        assert client.get(path + suffix, headers=other).status_code == 404
        assert client.get(path + suffix, headers=admin).status_code == (200 if suffix else 404)
    assert client.post(path + "/cancel", headers=other).status_code == 400
    assert client.patch(path + "/fulfillment", headers=other, json={
        "status": "Shipped",
    }).status_code == 403
    assert client.post(path + "/cancel", headers=admin).status_code == 200

    with psycopg.connect(postgres_dsn) as conn:
        conn.execute("""
            UPDATE shop_users SET role_id=(SELECT id FROM shop_roles WHERE role_name='Customer')
            WHERE id=%s
            """, (shop["admin"]["id"],))
    assert client.get("/analytics/sales", headers=admin).status_code == 403
    assert client.get(path + "/invoice", headers=admin).status_code == 404
    assert client.get("/auth/me", headers=admin).json()["name"] == "admin"
