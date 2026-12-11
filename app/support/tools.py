from typing import Annotated

from langchain_core.tools import tool
from pydantic import StringConstraints

from app.config import Settings
from app.db import get_pool
from app.support.retrival import make_retriever

SearchTerm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


@tool
async def check_product_availability(product_name: SearchTerm) -> str:
    """Look up an active product's price and stock level by name."""
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT p.name, p.price, COALESCE(i.quantity, 0) AS stock
            FROM shop_products p
            LEFT JOIN shop_inventory i ON i.product_id = p.id
            WHERE strpos(lower(p.name), lower($1)) > 0 AND p.is_active
            ORDER BY p.name, p.id
            LIMIT 5
            """,
            product_name,
            timeout=3,
        )
    if not rows:
        return "No active products found."
    return "\n".join(f"{row['name']} — ${row['price']:.2f} — {row['stock']} in stock" for row in rows)


def make_tools(settings: Settings):
    tools = [check_product_availability]
    retrieve = make_retriever(settings)
    if retrieve is not None:
        @tool
        async def search_documents(query: SearchTerm) -> str:
            """Look up store policy such as refund or shipping terms."""
            return await retrieve(query)

        tools.append(search_documents)
    return tools
