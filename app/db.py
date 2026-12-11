import asyncpg

from app.config import settings

# ---------- Application Database Pool ----------

pool: asyncpg.Pool | None = None


async def init_db_pool():
    """Initialize asyncpg connection pool for application queries."""
    global pool

    pool = await asyncpg.create_pool(
        dsn=settings.DATABASE_URL,
        min_size=2,
        max_size=3,
    )


async def close_db_pool():

    global pool

    if pool is not None:
        await pool.close()
        pool = None


def get_pool() -> asyncpg.Pool:

    if pool is None:
        raise RuntimeError("Database pool not initialized.")
    return pool
