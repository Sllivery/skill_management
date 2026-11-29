"""测试用的假模型客户端和辅助函数。"""

import asyncio
import json
from collections.abc import AsyncIterator

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from app.agent.client import LlmEvent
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


class FakeClient:
    """按脚本依次产出事件；脚本里的异常会在轮到它时抛出。"""

    def __init__(self, script: list[LlmEvent | Exception]) -> None:
        self._script = script
        self.requests: list[list[dict[str, str]]] = []

    async def stream(self, messages: list[dict[str, str]]) -> AsyncIterator[LlmEvent]:
        self.requests.append(messages)
        for item in self._script:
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
