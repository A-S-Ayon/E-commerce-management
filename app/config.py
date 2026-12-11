from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24

    BREVO_API_KEY: str
    MAIL_FROM: str
    FRONTEND_RESET_URL: str = "http://localhost:3000/reset-password"
    SUPPORT_MODE: Literal["disabled", "stateless"] = "disabled"
    COHERE_API_KEY: SecretStr | None = None
    SUPPORT_RETRIEVAL_URL: str | None = None
    SUPPORT_RETRIEVAL_KEY: SecretStr | None = None

    model_config = SettingsConfigDict(env_file=".env", 
                                      env_file_encoding="utf-8",
                                       extra="ignore")


settings = Settings()