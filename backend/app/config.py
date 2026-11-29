"""应用配置。优先级：环境变量 > backend/.env > 默认值。"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    glm_api_key: str = ""
    glm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    glm_model: str = "glm-5.4"
    # "default" 表示不发送 thinking 参数，由模型服务决定
    glm_thinking: Literal["default", "enabled", "disabled"] = "enabled"
    # 模型输出的 token 数上限；设为空则不发送该参数
    glm_max_tokens: int | None = 65536
    glm_temperature: float = 1.0
    request_timeout_seconds: float = 120.0
    # 每次请求最多携带多少条历史消息，避免上下文无限增长
    max_history_messages: int = 20
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def api_key_configured(self) -> bool:
        return bool(self.glm_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
