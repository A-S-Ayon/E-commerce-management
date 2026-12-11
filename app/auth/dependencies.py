from typing import TypedDict
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError

from app.auth.queries import get_user_by_id
from app.auth.security import decode_access_token
from app.db import get_pool

bearer_scheme = HTTPBearer()
ADMIN_ROLE = "Admin"


class Principal(TypedDict):
    user_id: str
    name: str
    role_id: int
    role_name: str


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> Principal:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(credentials.credentials)
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise credentials_exception
        user_id = str(UUID(subject))
    except (InvalidTokenError, ValueError):
        raise credentials_exception from None

    async with get_pool().acquire() as conn:
        user = await get_user_by_id(conn, user_id)
    if not user or not user["is_verified"]:
        raise credentials_exception
    return {
        "user_id": user_id,
        "name": user["name"],
        "role_id": user["role_id"],
        "role_name": user["role_name"],
    }


def is_admin(user: Principal) -> bool:
    return user["role_name"] == ADMIN_ROLE


async def require_admin(current_user: Principal = Depends(get_current_user)) -> Principal:
    if not is_admin(current_user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return current_user
