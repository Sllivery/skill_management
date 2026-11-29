"""接口的请求和响应模型。"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from app.skills.models import IndexMode, SkillLevel, SkillStatus


class Role(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(BaseModel):
    role: Role
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    """前端每次发送完整对话历史，最后一条是本轮的用户输入。"""

    messages: list[ChatMessage] = Field(min_length=1)

    @model_validator(mode="after")
    def _last_message_from_user(self) -> "ChatRequest":
        if self.messages[-1].role is not Role.USER:
            raise ValueError("最后一条消息必须是 user")
        return self


class SkillOut(BaseModel):
    """GET /api/skills 里的一条记录。正文不下发，agent 通过工具按需读取。"""

    name: str
    # 校验失败的 skill 没有可用的描述
    description: str | None
    level: SkillLevel
    source_dir: str
    status: SkillStatus
    # 被哪个级别的同名 skill 覆盖
    overridden_by: SkillLevel | None
    # 覆盖了哪些级别的同名 skill
    overrides: list[SkillLevel]
    files: list[str]
    error: str | None
    # 在索引里自己那一行占用的 token，没有被注入索引时为 0
    index_tokens: int
    # 正文占用的 token
    body_tokens: int


class SkillIndexOut(BaseModel):
    mode: IndexMode
    # 注入 prompt 的整段索引的估算 token 数
    tokens: int
    budget: int
    # 索引里 skill 的个数，只算已加载的
    skill_count: int


class SkillsSummary(BaseModel):
    ready: int
    shadowed: int
    error: int


class SkillsResponse(BaseModel):
    loaded_at: datetime
    summary: SkillsSummary
    # 需要提醒但不影响加载的情况，例如同一级别下有同名的 skill
    warnings: list[str]
    # 注入 prompt 的 skill 索引的长度信息
    index: SkillIndexOut
    # 包含全部状态的 skill，按已加载、已覆盖、加载失败排列
    skills: list[SkillOut]


class SkillChanges(BaseModel):
    """重新加载之后，相比上一次有哪些 skill 被新增、移除或修改。"""

    added: list[str]
    removed: list[str]
    updated: list[str]


class ReloadSkillsResponse(SkillsResponse):
    changes: SkillChanges
