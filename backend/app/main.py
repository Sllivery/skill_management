"""FastAPI 应用入口。"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.skills import router as skills_router
from app.config import PROJECT_ROOT, Settings, get_settings
from app.skills.index import IndexOptions
from app.skills.registry import SkillRegistry

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """把应用自己的日志输出到标准错误。root logger 已有 handler 时不会重复配置。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # 启动时扫描一次 skill，之后只在 /reload 时重新扫描
        index_options = IndexOptions(
            token_budget=settings.skill_index_token_budget,
            description_max_chars=settings.skill_index_desc_max_chars,
        )
        registry = SkillRegistry(settings.skill_sources, PROJECT_ROOT, index_options)
        await registry.load()
        app.state.skill_registry = registry
        yield

    app = FastAPI(title="skill_management API", version="0.1.0", lifespan=lifespan)
    # 开发时前端跑在 Vite 的端口上，通过代理访问 /api；这里放行是为了直接跨域调用也能用
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(chat_router)
    app.include_router(skills_router)

    # 配置只在启动时读取一次，修改 backend/.env 之后需要重启后端
    logger.info(
        "生效的配置：模型 %s，接口 %s，思考模式 %s，历史消息上限 %s 条",
        settings.glm_model,
        settings.glm_base_url,
        settings.glm_thinking,
        settings.max_history_messages,
    )
    if settings.api_key_configured:
        logger.info("GLM_API_KEY 已配置")
    else:
        logger.warning("没有配置 GLM_API_KEY，对话功能不可用：请在 backend/.env 中填写后重启后端")

    @app.get("/api/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "model": settings.glm_model,
            "api_key_configured": settings.api_key_configured,
        }

    return app


app = create_app()
