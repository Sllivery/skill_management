"""接口的请求模型。"""

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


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
