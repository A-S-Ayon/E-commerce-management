import logging

import asyncpg
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def database_error(error: asyncpg.PostgresError, *, rejected: str | None = None) -> HTTPException:
    if rejected and error.sqlstate in {"P0001", "23503", "23505", "23514"}:
        return HTTPException(400, rejected)
    if error.sqlstate in {"23503", "23514", "22003", "22001"}:
        return HTTPException(400, "Invalid values or referenced resource")
    if error.sqlstate == "23505":
        return HTTPException(409, "Resource already exists")
    logger.error("Database operation failed (SQLSTATE %s)", error.sqlstate)
    return HTTPException(500, "Database operation failed")


async def unhandled_database_error(_: Request, error: asyncpg.PostgresError) -> JSONResponse:
    response = database_error(error)
    return JSONResponse({"detail": response.detail}, status_code=response.status_code)


async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    # Validation errors can otherwise echo request bodies, credentials and tokens.
    details = [{key: item[key] for key in ("loc", "msg", "type")} for item in error.errors()]
    return JSONResponse({"detail": details}, status_code=422)
