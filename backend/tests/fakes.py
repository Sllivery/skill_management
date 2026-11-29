"""测试用的假模型客户端和辅助函数。"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from app.agent.client import LlmEvent, TextDelta
from app.config import Settings


class IsolatedSettings(Settings):
    """只从构造参数和字段默认值取配置的 Settings。

    测试不应该受开发者本机的 backend/.env 和环境变量影响。
    """

    model_config = SettingsConfigDict(env_file=None)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)


Step = LlmEvent | Exception


class FakeClient:
    """按脚本产出事件的假模型客户端。

    script 是每一次模型调用各自的事件列表；只有一次调用时可以直接传这一轮的事件。
    脚本里的异常会在轮到它时抛出。
    """

    def __init__(self, script: list[Step] | list[list[Step]]) -> None:
        self.calls: list[list[Step]] = script if script and all(isinstance(item, list) for item in script) else [script]
        self.requests: list[list[dict[str, Any]]] = []
        self.tools: list[list[dict[str, Any]] | None] = []

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> AsyncIterator[LlmEvent]:
        self.requests.append(messages)
        self.tools.append(tools)
        # 脚本用完之后模型不再调用工具，只回一段固定的文字
        steps = self.calls[len(self.requests) - 1] if len(self.requests) <= len(self.calls) else [TextDelta("好的"), Finish("stop")]
        for item in steps:
            if isinstance(item, Exception):
                raise item
            yield item


def make_settings(**overrides) -> Settings:
    return IsolatedSettings(**{"glm_api_key": "test-key", **overrides})


def collect(agen: AsyncIterator) -> list:
    """把异步生成器产出的事件收集成列表。"""

    async def drain() -> list:
        return [item async for item in agen]

    return asyncio.run(drain())


def parse_sse(body: str) -> list[tuple[str, dict]]:
    """把 SSE 文本解析成 (event, data) 列表。"""
    events = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = line[len("data: ") :]
        events.append((name, json.loads(data)))
    return events
