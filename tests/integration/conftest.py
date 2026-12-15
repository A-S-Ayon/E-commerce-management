import secrets
import subprocess
import time
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


def docker(*arguments, script=None):
    return subprocess.run(
        ["docker", *arguments], input=script, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture(scope="session")
def postgres_server():
    password = secrets.token_hex(16)
    container = docker(
        "run", "--rm", "-d", "-p", "127.0.0.1::5432",
        "-e", f"POSTGRES_PASSWORD={password}", "postgres:16-bookworm",
    )
    try:
        port = docker("port", container, "5432/tcp").rsplit(":", 1)[1]
        dsn = f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres"
        for _ in range(100):
            try:
                with psycopg.connect(dsn, connect_timeout=1):
                    break
            except psycopg.OperationalError:
                time.sleep(0.2)
        else:
            pytest.fail("Disposable PostgreSQL did not become ready")
        yield container, dsn
    finally:
        docker("stop", container)


LOCAL = sorted((ROOT / "db/migrations").glob("*.sql"))
# The shop baseline already represents the schema before checkout consistency.
SHOP_UPGRADES = sorted(
    path for path in (ROOT / "supabase/migrations").glob("*.sql")
    if path.name >= "20261211000100"
)


def apply_scripts(container, database, scripts):
    for path in scripts:
        docker("exec", "-i", container, "psql", "-X", "-v", "ON_ERROR_STOP=1",
               "-U", "postgres", "-d", database, script=path.read_text())


@pytest.fixture(scope="session")
def postgres_dsn(postgres_server):
    container, dsn = postgres_server
    apply_scripts(container, "postgres", LOCAL + SHOP_UPGRADES)
    return dsn


@pytest.fixture(scope="session")
def upgrade_database(postgres_server, postgres_dsn):
    # Create cluster-wide mock roles only after the plain install has succeeded.
    container, _ = postgres_server
    with psycopg.connect(postgres_dsn, autocommit=True) as conn:
        conn.execute("CREATE DATABASE upgrade")
    dsn = postgres_dsn.rsplit("/", 1)[0] + "/upgrade"
    apply_scripts(container, "upgrade", LOCAL)
    with psycopg.connect(dsn) as conn:
        conn.execute("""
            CREATE ROLE anon NOLOGIN;
            CREATE ROLE authenticated NOLOGIN;
            CREATE ROLE service_role NOLOGIN;
            ALTER DEFAULT PRIVILEGES IN SCHEMA public
                GRANT ALL ON TABLES TO anon, authenticated, service_role;
            ALTER DEFAULT PRIVILEGES IN SCHEMA public
                GRANT ALL ON SEQUENCES TO anon, authenticated, service_role;
            """)
    # Seed the state observed in knowledge before any of the three shop upgrades.
    with psycopg.connect(dsn) as conn:
        conn.execute("""
            INSERT INTO shop_users (name, email, password_hash, role_id)
            SELECT name, name || '@example.org', 'unused', id
            FROM shop_roles CROSS JOIN (VALUES ('buyer'), ('other'), ('none')) AS users(name)
            WHERE role_name = 'Customer';

            INSERT INTO shop_addresses
                (user_id, recipient_name, address_line1, city, postal_code, country, is_default)
            SELECT id, name, street, 'Testville', '00000', 'US', flag
            FROM shop_users JOIN (VALUES
                ('buyer', 'A', true), ('buyer', 'B', true), ('buyer', 'C', false),
                ('other', 'D', true), ('none', 'E', false)
            ) AS addresses(owner_name, street, flag) ON name = owner_name
            ORDER BY street;
            """)
    apply_scripts(container, "upgrade", SHOP_UPGRADES)
    return dsn


@pytest.fixture
def client(postgres_dsn, monkeypatch):
    # This DSN comes exclusively from the fixture's disposable container.
    monkeypatch.setenv("DATABASE_URL", postgres_dsn)
    monkeypatch.setenv("JWT_SECRET", "local-synthetic-test-signing-key-do-not-reuse")
    monkeypatch.setenv("BREVO_API_KEY", "local-test-only")
    monkeypatch.setenv("MAIL_FROM", "audit@example.org")
    monkeypatch.setenv("COHERE_API_KEY", "local-test-only")
    monkeypatch.setenv("SUPPORT_MODE", "disabled")
    monkeypatch.delenv("SUPPORT_RETRIEVAL_URL", raising=False)
    monkeypatch.delenv("SUPPORT_RETRIEVAL_KEY", raising=False)

    from app.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "DATABASE_URL", postgres_dsn)
    monkeypatch.setattr(settings, "SUPPORT_MODE", "disabled")
    monkeypatch.setattr(settings, "SUPPORT_RETRIEVAL_URL", None)
    monkeypatch.setattr(settings, "SUPPORT_RETRIEVAL_KEY", None)
    with TestClient(app) as http:
        yield http


@pytest.fixture
def shop(client, postgres_dsn):
    from app.auth.security import hash_password

    password = "Synthetic-Account-Test42"
    hashed = hash_password(password)
    with psycopg.connect(postgres_dsn) as conn:
        identities = {}
        for label in ("admin", "buyer", "other"):
            role = "Admin" if label == "admin" else "Customer"
            email = f"{label}-{secrets.token_hex(6)}@example.org"
            user_id = conn.execute(
                """
                INSERT INTO shop_users (name, email, password_hash, role_id, is_verified)
                SELECT %s, %s, %s, id, true FROM shop_roles WHERE role_name = %s
                RETURNING id
                """, (label, email, hashed, role),
            ).fetchone()[0]
            conn.execute("INSERT INTO shop_wallets (user_id,balance) VALUES (%s,100)", (user_id,))
            identities[label] = {"id": user_id, "email": email}
        category = conn.execute(
            "INSERT INTO shop_categories (name) VALUES (%s) RETURNING id",
            (secrets.token_hex(6),),
        ).fetchone()[0]
        product = conn.execute(
            "INSERT INTO shop_products (category_id,name,price) VALUES (%s,'Fixture product',12.50) RETURNING id",
            (category,),
        ).fetchone()[0]
        conn.execute("INSERT INTO shop_inventory (product_id,quantity) VALUES (%s,8)", (product,))

    for account in identities.values():
        response = client.post("/auth/login", json={"email": account["email"], "password": password})
        assert response.status_code == 200
        account["headers"] = {"Authorization": f"Bearer {response.json()['access_token']}"}
    return identities | {"category": category, "product": product}


@pytest.fixture
def buyer_address(client, shop):
    response = client.post("/addresses", headers=shop["buyer"]["headers"], json={
        "recipient_name": "Test Buyer", "address_line1": "1 Test Street",
        "city": "Testville", "postal_code": "00000", "country": "US",
    })
    assert response.status_code == 201
    return response.json()["id"]
