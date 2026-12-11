from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.addresses.routes import router as addresses_router
from app.analytics.routes import router as analytics_router
from app.auth.routes import router as auth_router
from app.cart.routes import router as cart_router
from app.db import close_db_pool, init_db_pool
from app.errors import invalid_request, unhandled_database_error
from app.orders.returns import router as returns_router
from app.orders.routes import router as orders_router
from app.products.routes import categories_router, router as products_router
from app.reviews.routes import router as reviews_router
from app.support.routes import configure_support, router as support_router
from app.wallet.routes import router as wallet_router
from app.wishlist.routes import router as wishlist_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await init_db_pool()
        configure_support(app)
        yield
    finally:
        app.state.support_graph = None
        await close_db_pool()


app = FastAPI(lifespan=lifespan)
app.add_exception_handler(asyncpg.PostgresError, unhandled_database_error)
app.add_exception_handler(RequestValidationError, invalid_request)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "https://frontend-shopify-psi.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(support_router)
app.include_router(auth_router)
app.include_router(categories_router)
app.include_router(products_router)
app.include_router(cart_router)
app.include_router(wallet_router)
app.include_router(orders_router)
app.include_router(returns_router)
app.include_router(addresses_router)
app.include_router(reviews_router)
app.include_router(wishlist_router)
app.include_router(analytics_router)
