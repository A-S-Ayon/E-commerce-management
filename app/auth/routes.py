import logging
from collections.abc import Awaitable, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, status
from starlette.concurrency import run_in_threadpool

from app.auth.dependencies import Principal, get_current_user
from app.auth.queries import (
    create_password_reset,
    create_user_with_wallet,
    create_verification_code,
    get_user_by_email,
    reset_password_with_token,
    verify_user_with_code,
)
from app.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    ProfileResponse,
    ResendCodeRequest,
    ResetPasswordRequest,
    SignupRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from app.auth.security import create_access_token, hash_password, verify_password
from app.config import settings
from app.db import get_pool
from app.email.mailer import send_reset_email, send_verification_email

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)


async def deliver(send: Callable[..., Awaitable[None]], email: str, content: str) -> None:
    try:
        await send(email, content)
    except Exception as exc:
        logger.warning("Account email delivery failed (%s)", type(exc).__name__)


@router.get("/me", response_model=ProfileResponse)
async def read_current_user(current_user: Principal = Depends(get_current_user)):
    return {
        "id": current_user["user_id"],
        "name": current_user["name"],
        "role_id": current_user["role_id"],
    }


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest):
    token = None
    async with get_pool().acquire() as conn, conn.transaction():
        user = await get_user_by_email(conn, payload.email, lock=True)
        if user:
            token = await create_password_reset(conn, user["id"])

    if token is not None:
        target = urlsplit(settings.FRONTEND_RESET_URL)
        params = [(key, value) for key, value in parse_qsl(target.query) if key != "token"]
        params.append(("token", token))
        link = urlunsplit(target._replace(query=urlencode(params)))
        await deliver(send_reset_email, user["email"], link)
    return {"message": "If that email is registered, a reset link has been sent."}


@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest):
    new_hash = await run_in_threadpool(hash_password, payload.new_password)
    async with get_pool().acquire() as conn, conn.transaction():
        if not await reset_password_with_token(conn, payload.token, new_hash):
            raise HTTPException(400, "Invalid or expired reset token")
    return {"message": "Password has been reset successfully"}


@router.post("/signup")
async def signup(payload: SignupRequest):
    hashed = await run_in_threadpool(hash_password, payload.password)
    async with get_pool().acquire() as conn, conn.transaction():
        user_id = await create_user_with_wallet(conn, payload.name, payload.email, hashed)
        if user_id is None:
            raise HTTPException(400, "Email already registered")
        code = await create_verification_code(conn, user_id)

    await deliver(send_verification_email, payload.email, code)
    return {"message": "Signup successful. Check your email for a verification code."}


@router.post("/verify-email", response_model=TokenResponse)
async def verify_email(payload: VerifyEmailRequest):
    async with get_pool().acquire() as conn, conn.transaction():
        user = await get_user_by_email(conn, payload.email, lock=True)
        if not user or user["is_verified"]:
            raise HTTPException(400, "Invalid email or code")
        if not await verify_user_with_code(conn, user["id"], payload.code):
            raise HTTPException(400, "Invalid email or code")
        token = create_access_token(user["id"], user["role_id"])
    return TokenResponse(access_token=token)


@router.post("/resend-code")
async def resend_code(payload: ResendCodeRequest):
    code = None
    async with get_pool().acquire() as conn, conn.transaction():
        user = await get_user_by_email(conn, payload.email, lock=True)
        if user and not user["is_verified"]:
            code = await create_verification_code(conn, user["id"])

    if code is not None:
        await deliver(send_verification_email, user["email"], code)
    return {"message": "If that email needs verification, a new code has been sent."}


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest):
    async with get_pool().acquire() as conn:
        user = await get_user_by_email(conn, payload.email)

    stored_hash = user["password_hash"] if user else None
    if not await run_in_threadpool(verify_password, payload.password, stored_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user["is_verified"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Please verify your email before logging in")
    return TokenResponse(access_token=create_access_token(user["id"], user["role_id"]))
