"""对话接口：用 SSE 推送一轮回复的全过程。"""

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.agent.client import LlmClient, build_llm_client
from app.agent.runner import AgentRunner
from app.config import Settings, get_settings
from app.schemas import ChatRequest
from app.skills.models import SkillSnapshot
from app.skills.registry import SkillRegistry

router = APIRouter(prefix="/api")


def get_llm_client(request: Request, settings: Settings = Depends(get_settings)) -> LlmClient:
    """模型客户端在第一次请求时创建，之后复用。"""
    client: LlmClient | None = getattr(request.app.state, "llm_client", None)
    if client is None:
        client = build_llm_client(settings)
        request.app.state.llm_client = client
    return client


def current_snapshot(request: Request) -> SkillSnapshot:
    """取当前的 skill 快照。

    快照是整体替换的，一轮对话里模型看到的索引和能加载的 skill 都来自开始时的这一份。
    注册表还没有初始化时（例如没有执行启动流程），按没有任何 skill 处理。
    """
    registry: SkillRegistry | None = getattr(request.app.state, "skill_registry", None)
    return registry.current if registry is not None else SkillSnapshot()


def format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(
    payload: ChatRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    client: LlmClient = Depends(get_llm_client),
) -> StreamingResponse:
    if not settings.api_key_configured:
        raise HTTPException(
            status_code=500,
            detail="服务端未配置 GLM_API_KEY，请在 backend/.env 中设置后重启服务",
        )

    # 在开流之前取快照：整轮对话都用同一份，不受中途重新加载的影响
    snapshot = current_snapshot(request)
    runner = AgentRunner(client, settings)

    async def event_stream() -> AsyncIterator[str]:
        events = runner.run(payload.messages, snapshot)
        try:
            async for event in events:
                if await request.is_disconnected():
                    break
                yield format_sse(event.type, event.data)
        finally:
            # 用户中断或断开时，关掉对模型服务的请求
            await events.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
