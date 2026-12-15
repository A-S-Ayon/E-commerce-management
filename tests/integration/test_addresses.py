import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest


@pytest.mark.parametrize("existing_default", [False, True])
def test_concurrent_default_addresses(client, postgres_dsn, shop, existing_default):
    buyer = shop["buyer"]
    payload = {
        "recipient_name": "Test Buyer", "address_line1": "1 Test Street",
        "city": "Testville", "postal_code": "00000", "country": "US", "is_default": True,
    }

    def create(label):
        return client.post("/addresses", headers=buyer["headers"], json=payload | {"label": label})

    if existing_default:
        assert create("original").status_code == 201

    with ThreadPoolExecutor(max_workers=2) as workers:
        # Hold the same customer until both requests have reached the database.
        with psycopg.connect(postgres_dsn) as gate:
            gate.execute("SELECT id FROM shop_users WHERE id = %s FOR UPDATE", (buyer["id"],))
            requests = [workers.submit(create, label) for label in ("home", "work")]
            with psycopg.connect(postgres_dsn, autocommit=True) as observer:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    waiting = observer.execute("""
                        SELECT count(*) FROM pg_stat_activity
                        WHERE datname = current_database() AND wait_event_type = 'Lock'
                          AND query ILIKE '%shop_users%'
                        """).fetchone()[0]
                    if waiting == 2:
                        break
                    time.sleep(0.02)
                else:
                    pytest.fail("Both requests must wait for the customer lock")
        responses = [request.result(timeout=10) for request in requests]

    assert [response.status_code for response in responses] == [201, 201]
    addresses = client.get("/addresses", headers=buyer["headers"]).json()
    assert len(addresses) == 2 + int(existing_default)
    defaults = [row["id"] for row in addresses if row["is_default"]]
    assert len(defaults) == 1
    assert defaults[0] in {response.json()["id"] for response in responses}
