import asyncio
import logging

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

from app.auth.dependencies import get_current_user
from app.config import settings
from app.support.schemas import ChatRequest, ChatResponse, SupportStatus

router = APIRouter(prefix="/support", tags=["support"])
logger = logging.getLogger(__name__)


def configure_support(app: FastAPI) -> None:
    app.state.support_graph = None
    app.state.support_status = "disabled"
    if settings.SUPPORT_MODE == "disabled":
        return

    try:
        from app.support.graph import build_graph

        app.state.support_graph = build_graph(settings)
    except Exception as exc:
        logger.warning("Support initialization failed (%s)", type(exc).__name__)
        app.state.support_status = "degraded"
    else:
        app.state.support_status = "ready"


@router.get("/status", response_model=SupportStatus)
async def support_status(request: Request):
    return SupportStatus(status=request.app.state.support_status)


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request, _: dict = Depends(get_current_user)):
    graph = request.app.state.support_graph
    if graph is None:
        raise HTTPException(503, "Support is unavailable")
    try:
        async with asyncio.timeout(20):
            result = await graph.ainvoke(
                {"messages": [("user", payload.message)]}, config={"recursion_limit": 8},
            )
        reply = result["messages"][-1].text
    except Exception as exc:
        request.app.state.support_status = "degraded"
        logger.warning("Support request failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Support is temporarily unavailable") from None
    request.app.state.support_status = "ready"
    return ChatResponse(reply=reply)
