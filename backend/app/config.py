"""应用配置。优先级：环境变量 > backend/.env > 默认值。"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.skills.models import SkillLevel

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# 默认的 skill 来源：项目根目录下的 skills/ 按级别分成三个目录
DEFAULT_SKILL_SOURCES = [
    {"level": "company", "path": "skills/company"},
    {"level": "team", "path": "skills/team"},
    {"level": "personal", "path": "skills/personal"},
]


class SkillSource(BaseModel):
    """一个 skill 来源目录和它的级别。相对路径相对于项目根目录。"""

    level: SkillLevel
    path: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    glm_api_key: str = ""
    glm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    glm_model: str = "glm-5.4"
    # "default" 表示不发送 thinking 参数，由模型服务决定。
    # 注意 glm-5.3 系列始终思考，不支持 disabled
    glm_thinking: Literal["default", "enabled", "disabled"] = "enabled"
    # 模型输出的 token 数上限；设为空则不发送该参数
    glm_max_tokens: int | None = 65536
    glm_temperature: float = 1.0
    request_timeout_seconds: float = 120.0
    # 每次请求最多携带多少条历史消息，避免上下文无限增长
    max_history_messages: int = 20
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # skill 来源目录。环境变量 SKILL_SOURCES 用 JSON 数组覆盖，例如
    # SKILL_SOURCES='[{"level":"team","path":"/shared/skills"}]'
    skill_sources: list[SkillSource] = Field(
        default_factory=lambda: [SkillSource(**source) for source in DEFAULT_SKILL_SOURCES],
    )
    # skill 索引的 token 预算。超出后降级为只注入名字，再超出则不注入
    skill_index_token_budget: int = 8000
    # 索引里单条 description 最多保留的字符数
    skill_index_desc_max_chars: int = 200
    # 一轮对话里最多执行多少轮工具调用，之后模型必须给出回答
    max_tool_rounds: int = 8
    # read_skill_file 能读取的文件大小上限（字节）
    skill_file_max_bytes: int = 204800
    # 单次工具返回给模型的内容最多多少个字符，超出截断
    tool_result_max_chars: int = 20000

    @property
    def api_key_configured(self) -> bool:
        return bool(self.glm_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
