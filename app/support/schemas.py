from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ChatResponse(BaseModel):
    reply: str


class SupportStatus(BaseModel):
    status: Literal["disabled", "ready", "degraded"]
