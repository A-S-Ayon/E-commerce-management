import psycopg
import pytest


def test_admin_orders_reject_unknown_status(client, shop):
    response = client.get("/orders/admin/all", headers=shop["admin"]["headers"], params={"status": "Shipped"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", "status"]


@pytest.mark.parametrize("status", [None, "Pending", "Paid", "Cancelled"])
def test_admin_orders_status_filter(client, shop, postgres_dsn, status):
    buyer_id = shop["buyer"]["id"]
    with psycopg.connect(postgres_dsn) as conn:
        conn.execute("""
            INSERT INTO shop_orders (user_id, total_amount, status)
            SELECT %s, 10, unnest(enum_range(NULL::order_status))
            """, (buyer_id,))

    response = client.get(
        "/orders/admin/all", headers=shop["admin"]["headers"],
        params={} if status is None else {"status": status},
    )
    assert response.status_code == 200
    rows = [row for row in response.json() if row["user_id"] == str(buyer_id)]
    assert sorted(row["status"] for row in rows) == ([status] if status else ["Cancelled", "Paid", "Pending"])
    for row in rows:
        assert set(row) == {"id", "user_id", "customer_name", "email", "total_amount", "status", "created_at"}
