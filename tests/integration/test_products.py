import psycopg
import pytest


def test_product_admin_projection(client, postgres_dsn, shop):
    admin = shop["admin"]["headers"]
    payload = {"category_id": shop["category"], "name": "New product", "price": 12}
    created = client.post("/products", headers=admin, json=payload)
    assert created.status_code == 201 and created.json()["category_name"]
    path = f"/products/{created.json()['id']}"
    deactivated = client.put(path, headers=admin, json=payload | {"is_active": False})
    assert deactivated.status_code == 200 and deactivated.json()["name"] == payload["name"]
    assert client.get(path).status_code == 404
    listing = client.get("/products", params={"category_id": shop["category"]})
    assert listing.status_code == 200
    assert [row["id"] for row in listing.json()] == [shop["product"]]
    stock = client.patch(path + "/stock", headers=admin, json={"quantity": 4})
    assert stock.status_code == 200 and stock.json()["stock"] == 4
    assert client.patch("/products/2147483647/stock", headers=admin, json={"quantity": 4}).status_code == 404
    with psycopg.connect(postgres_dsn) as conn:
        assert conn.execute(
            "SELECT is_active FROM shop_products WHERE id=%s", (created.json()["id"],)
        ).fetchone() == (False,)


def test_product_write_rolls_back_when_audit_fails(client, shop, monkeypatch):
    async def audit_failure(*args):
        raise RuntimeError("Synthetic audit failure")

    monkeypatch.setattr("app.products.routes.log_admin_action", audit_failure)
    path = f"/products/{shop['product']}"
    with pytest.raises(RuntimeError, match="Synthetic audit failure"):
        client.put(path, headers=shop["admin"]["headers"], json={
            "category_id": shop["category"], "name": "Hidden", "price": 25, "is_active": False,
        })
    result = client.get(path)
    assert result.status_code == 200 and result.json()["name"] == "Fixture product"
