from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints


def check_password_bytes(password: str) -> str:
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password must fit in 72 UTF-8 bytes")
    return password


NewPassword = Annotated[str, Field(min_length=8), AfterValidator(check_password_bytes)]
AccountEmail = Annotated[EmailStr, Field(max_length=255)]


class AuthRequest(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)


class SignupRequest(AuthRequest):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    email: AccountEmail
    password: NewPassword


class LoginRequest(AuthRequest):
    email: AccountEmail
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ProfileResponse(BaseModel):
    id: str
    name: str
    role_id: int


class ForgotPasswordRequest(AuthRequest):
    email: AccountEmail


class ResetPasswordRequest(AuthRequest):
    token: Annotated[str, Field(min_length=1, max_length=255)]
    new_password: NewPassword


class VerifyEmailRequest(AuthRequest):
    email: AccountEmail
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class ResendCodeRequest(AuthRequest):
    email: AccountEmail
