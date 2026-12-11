import psycopg


def test_catalog_search_filters_and_paginates(client, postgres_dsn, shop):
    with psycopg.connect(postgres_dsn) as conn:
        ids = {}
        for name, active in (("Caliper 100%", True), ("Caliper 1000", True), ("Hidden caliper", False)):
            ids[name] = conn.execute(
                """
                INSERT INTO shop_products (category_id, name, price, is_active)
                VALUES (%s, %s, 10, %s) RETURNING id
                """,
                (shop["category"], name, active),
            ).fetchone()[0]
    params = {"q": "CALIPER", "category_id": shop["category"], "limit": 1}

    response = client.get("/products", params=params)
    assert response.status_code == 200 and [row["id"] for row in response.json()] == [ids["Caliper 100%"]]
    assert [row["id"] for row in client.get(
        "/products", params=params | {"offset": 1},
    ).json()] == [ids["Caliper 1000"]]
    assert client.get("/products", params=params | {"offset": 2}).json() == []
    assert [row["id"] for row in client.get(
        "/products", params={"q": "100%", "category_id": shop["category"]},
    ).json()] == [ids["Caliper 100%"]]
    assert client.get("/products", params={"limit": 101}).status_code == 422
    assert client.get("/products", params={"q": "   "}).status_code == 422
