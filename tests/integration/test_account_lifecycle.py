import secrets
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import psycopg


def test_verification_expiry_resend_and_single_consume(client, postgres_dsn, monkeypatch):
    sent = []
    codes = iter([100101, 100102, 100103])

    async def capture_code(email, code):
        sent.append(code)

    monkeypatch.setattr("app.auth.routes.send_verification_email", capture_code)
    monkeypatch.setattr("app.auth.queries.secrets.randbelow", lambda _: next(codes))
    email = f"new-{secrets.token_hex(6)}@example.org"
    assert client.post("/auth/signup", json={
        "name": "Synthetic buyer", "email": email, "password": "sample-password",
    }).status_code == 200
    with psycopg.connect(postgres_dsn) as conn:
        conn.execute("""
            UPDATE shop_verification_codes SET expires_at=clock_timestamp()
            WHERE user_id=(SELECT id FROM shop_users WHERE email=%s)
            """, (email,))
    assert client.post("/auth/verify-email", json={"email": email, "code": sent[0]}).status_code == 400

    for _ in range(2):
        assert client.post("/auth/resend-code", json={"email": email}).status_code == 200
    assert client.post("/auth/verify-email", json={"email": email, "code": sent[1]}).status_code == 400
    with ThreadPoolExecutor(max_workers=2) as workers:
        statuses = workers.map(lambda _: client.post(
            "/auth/verify-email", json={"email": email, "code": sent[2]},
        ).status_code, range(2))
        assert sorted(statuses) == [200, 400]


def test_reset_supersedes_and_has_one_winner(client, shop, monkeypatch):
    tokens = []

    async def capture_link(email, reset_link):
        tokens.append(parse_qs(urlsplit(reset_link).query)["token"][0])

    monkeypatch.setattr("app.auth.routes.send_reset_email", capture_link)
    email = shop["buyer"]["email"]
    for _ in range(2):
        assert client.post("/auth/forgot-password", json={"email": email}).status_code == 200
    new_password = "Replacement-Synthetic-Password"

    def reset(token):
        return client.post("/auth/reset-password", json={"token": token, "new_password": new_password})

    assert reset(tokens[0]).status_code == 400
    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(lambda _: reset(tokens[1]).status_code, range(2))) == [200, 400]
    assert client.post("/auth/login", json={"email": email, "password": new_password}).status_code == 200


def test_recovery_failure_is_neutral_and_validation_redacts_input(client, shop, monkeypatch):
    async def provider_failure(*args):
        raise RuntimeError("private provider error")

    monkeypatch.setattr("app.auth.routes.send_reset_email", provider_failure)
    known = client.post("/auth/forgot-password", json={"email": shop["buyer"]["email"]})
    missing = client.post("/auth/forgot-password", json={"email": "missing-account@example.org"})
    assert known.status_code == missing.status_code == 200 and known.json() == missing.json()
    password = "€" * 30
    invalid = client.post("/auth/signup", json={
        "name": "Synthetic buyer", "email": "synthetic@example.org", "password": password,
    })
    assert invalid.status_code == 422
    assert "72 UTF-8 bytes" in invalid.text and password not in invalid.text
    assert "input" not in invalid.json()["detail"][0]


def test_existing_legacy_bcrypt_password_still_logs_in(client, postgres_dsn, shop):
    from app.auth.security import pwd_context

    password = "€" * 30 + "some more text"
    with psycopg.connect(postgres_dsn) as conn:
        conn.execute(
            "UPDATE shop_users SET password_hash=%s WHERE id=%s",
            (pwd_context.hash(password[:72]), shop["buyer"]["id"]),
        )
    response = client.post("/auth/login", json={
        "email": shop["buyer"]["email"], "password": password,
    })
    assert response.status_code == 200
