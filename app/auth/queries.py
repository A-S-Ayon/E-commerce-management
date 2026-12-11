import secrets

import asyncpg


async def get_user_by_id(conn: asyncpg.Connection, user_id: str):
    return await conn.fetchrow(
        """
        SELECT u.name, u.role_id, u.is_verified, r.role_name
        FROM shop_users u JOIN shop_roles r ON r.id = u.role_id
        WHERE u.id = $1
        """,
        user_id,
    )


async def get_user_by_email(conn: asyncpg.Connection, email: str, *, lock: bool = False):
    query = """
        SELECT id, name, email, password_hash, role_id, is_verified
        FROM shop_users WHERE email = $1
    """
    return await conn.fetchrow(query + (" FOR UPDATE" if lock else ""), email)


async def create_user_with_wallet(conn: asyncpg.Connection, name: str, email: str, password_hash: str):
    role_id = await conn.fetchval("SELECT id FROM shop_roles WHERE role_name = 'Customer'")
    if role_id is None:
        raise RuntimeError("Customer role is missing")
    user_id = await conn.fetchval(
        """
        INSERT INTO shop_users (name, email, password_hash, role_id)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (email) DO NOTHING
        RETURNING id
        """,
        name, email, password_hash, role_id,
    )
    if user_id is not None:
        await conn.execute("INSERT INTO shop_wallets (user_id, balance) VALUES ($1, 0)", user_id)
    return user_id


async def invalidate_reset_tokens(conn: asyncpg.Connection, user_id):
    await conn.execute(
        "UPDATE shop_password_resets SET used = TRUE WHERE user_id = $1 AND NOT used",
        user_id,
    )


async def create_password_reset(conn: asyncpg.Connection, user_id) -> str:
    await invalidate_reset_tokens(conn, user_id)
    token = secrets.token_urlsafe(32)
    await conn.execute(
        """
        INSERT INTO shop_password_resets (user_id, token, expires_at)
        VALUES ($1, $2, clock_timestamp() + interval '30 minutes')
        """,
        user_id, token,
    )
    return token


async def reset_password_with_token(conn: asyncpg.Connection, token: str, new_hash: str) -> bool:
    user_id = await conn.fetchval(
        "SELECT user_id FROM shop_password_resets WHERE token = $1", token,
    )
    if user_id is None:
        return False
    # Issue and consume take the same account lock before touching challenges.
    await conn.fetchval("SELECT id FROM shop_users WHERE id = $1 FOR UPDATE", user_id)
    consumed = await conn.fetchval(
        """
        UPDATE shop_password_resets SET used = TRUE
        WHERE token = $1 AND user_id = $2 AND NOT used AND expires_at > clock_timestamp()
        RETURNING id
        """,
        token, user_id,
    )
    if consumed is None:
        return False
    await conn.execute("UPDATE shop_users SET password_hash = $2 WHERE id = $1", user_id, new_hash)
    await invalidate_reset_tokens(conn, user_id)
    return True


async def create_verification_code(conn: asyncpg.Connection, user_id) -> str:
    code = f"{secrets.randbelow(1_000_000):06d}"
    await conn.execute(
        "UPDATE shop_verification_codes SET used = TRUE WHERE user_id = $1 AND NOT used",
        user_id,
    )
    await conn.execute(
        """
        INSERT INTO shop_verification_codes (user_id, code, expires_at)
        VALUES ($1, $2, clock_timestamp() + interval '15 minutes')
        """,
        user_id, code,
    )
    return code


async def verify_user_with_code(conn: asyncpg.Connection, user_id, code: str) -> bool:
    consumed = await conn.fetchval(
        """
        UPDATE shop_verification_codes SET used = TRUE
        WHERE id = (
            SELECT id FROM shop_verification_codes
            WHERE user_id = $1 AND NOT used
            ORDER BY created_at DESC, id DESC LIMIT 1
        ) AND code = $2 AND expires_at > clock_timestamp()
        RETURNING id
        """,
        user_id, code,
    )
    if consumed is None:
        return False
    await conn.execute("UPDATE shop_users SET is_verified = TRUE WHERE id = $1", user_id)
    return True
