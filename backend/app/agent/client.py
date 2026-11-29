"""模型客户端：把 GLM 的流式接口封装成统一的事件流。

智谱的接口兼容 OpenAI 格式，所以直接用 openai SDK 指定 base_url 调用。
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
import logging
from typing import Any, Protocol

import openai
from openai import AsyncOpenAI

from app.config import Settings


@dataclass(frozen=True)
class TextDelta:
    """一段回复正文。"""

    content: str


@dataclass(frozen=True)
class ReasoningDelta:
    """一段思考过程，只有开启思考模式时才会出现。"""

    content: str


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass(frozen=True)
class Finish:
    reason: str


@dataclass(frozen=True)
class ToolCall:
    """模型发起的一次工具调用。"""

    id: str
    name: str
    # JSON 格式的参数字符串
    arguments: str


@dataclass(frozen=True)
class ToolCalls:
    """一次模型调用结束时，模型要求的全部工具调用。没有工具调用时不会产生这个事件。"""

    calls: list[ToolCall]


LlmEvent = TextDelta | ReasoningDelta | Usage | Finish | ToolCalls


class LlmError(Exception):
    """调用模型服务失败。code 供前端区分处理，message 是给用户看的说明。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LlmClient(Protocol):
    def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> AsyncIterator[LlmEvent]: ...


logger = logging.getLogger(__name__)

# 智谱的错误码
_CONTENT_FILTERED_CODES = {"1301"}
# 同样是 HTTP 429，背后的原因不同，按上游错误码区分
_RATE_LIMIT_REASONS = {
    "1113": "模型服务账户额度不足，请充值或更换模型",
    "1302": "模型服务并发数已达上限，请稍后重试",
    "1305": "模型服务当前访问量过大，请稍后重试",
}


def _error_code(body: object) -> str | None:
    """从错误响应体里取出上游错误码。SDK 通常已经解开了外层的 error，这里两种结构都兼容。"""
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    code = error.get("code") if isinstance(error, dict) else body.get("code")
    return None if code is None else str(code)


def _upstream_detail(exc: openai.APIStatusError) -> str:
    """上游返回的说明，例如 "上游错误码 1113：余额不足或无可用资源包,请充值。"。

    SDK 拼好的 message 带着 "Error code: 400 -" 前缀，所以优先用响应体里的原文。
    """
    body = exc.body
    message = exc.message
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        message = body["message"]
    code = _error_code(body)
    return f"上游错误码 {code}：{message}" if code else message


def _translate_error(exc: openai.APIError) -> LlmError:
    # 子类要排在父类前面判断
    if isinstance(exc, openai.AuthenticationError):
        return LlmError("unauthorized", f"API Key 无效或已失效（{_upstream_detail(exc)}）")
    if isinstance(exc, openai.RateLimitError):
        reason = _RATE_LIMIT_REASONS.get(_error_code(exc.body), "请求被模型服务限流，请稍后重试")
        return LlmError("rate_limited", f"{reason}（{_upstream_detail(exc)}）")
    if isinstance(exc, openai.APITimeoutError):
        return LlmError("timeout", "模型服务响应超时，请稍后重试")
    if isinstance(exc, openai.APIConnectionError):
        return LlmError("network_error", "无法连接模型服务，请检查网络后重试")
    if isinstance(exc, openai.APIStatusError):
        if _error_code(exc.body) in _CONTENT_FILTERED_CODES:
            return LlmError("content_filtered", "内容触发安全审核，已被拦截")
        if exc.status_code == 400:
            return LlmError("bad_request", f"请求被模型服务拒绝（{_upstream_detail(exc)}）")
        return LlmError(
            "upstream_error",
            f"模型服务返回错误（HTTP {exc.status_code}，{_upstream_detail(exc)}）",
        )
    return LlmError("unknown_error", "发生未预期的错误，请稍后重试")


def build_llm_client(settings: Settings) -> LlmClient:
    return GlmClient(settings)


class GlmClient:
    def __init__(self, settings: Settings, *, http_client: object | None = None, max_retries: int = 1) -> None:
        self._model = settings.glm_model
        self._thinking = settings.glm_thinking
        self._max_tokens = settings.glm_max_tokens
        self._temperature = settings.glm_temperature
        self._client = AsyncOpenAI(
            api_key=settings.glm_api_key or "missing",
            base_url=settings.glm_base_url.rstrip("/"),
            timeout=settings.request_timeout_seconds,
            max_retries=max_retries,
            http_client=http_client,
        )

    async def stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> AsyncIterator[LlmEvent]:
        extra_body = {} if self._thinking == "default" else {"thinking": {"type": self._thinking}}
        # max_tokens 为 None 时不传这个键，避免发出 "max_tokens": null
        optional: dict[str, Any] = {} if self._max_tokens is None else {"max_tokens": self._max_tokens}
        if tools:
            optional["tools"] = tools
        # 同一次工具调用的 id、name、arguments 可能分在多个数据块里，按 index 拼接。
        # 用 index 排序而不是按出现的先后：模型可能先发出 index 大的调用
        pending: dict[int, dict[str, str]] = {}
        # 没有 index 的模型用 id 区分；这类调用按出现顺序排在有 index 的之后
        unindexed: list[dict[str, str]] = []
        try:
            stream = await self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                stream=True,
                temperature=self._temperature,
                extra_body=extra_body,
                **optional,
            )
            # 智谱默认在最后一个数据块里返回 usage
            async with stream:
                async for chunk in stream:
                    if chunk.usage is not None:
                        yield Usage(
                            prompt_tokens=chunk.usage.prompt_tokens or 0,
                            completion_tokens=chunk.usage.completion_tokens or 0,
                            total_tokens=chunk.usage.total_tokens or 0,
                        )
                    for choice in chunk.choices:
                        if choice.delta is None:
                            continue
                        # reasoning_content 是智谱的扩展字段，不在 OpenAI 的类型定义里
                        reasoning = (choice.delta.model_extra or {}).get("reasoning_content")
                        if reasoning:
                            yield ReasoningDelta(reasoning)
                        if choice.delta.content:
                            yield TextDelta(choice.delta.content)
                        for item in choice.delta.tool_calls or ():
                            if item.index is not None:
                                slot = pending.setdefault(item.index, {"id": "", "name": "", "arguments": ""})
                            elif item.id and any(slot["id"] == item.id for slot in unindexed):
                                slot = next(slot for slot in unindexed if slot["id"] == item.id)
                            else:
                                slot = {"id": "", "name": "", "arguments": ""}
                                unindexed.append(slot)
                            if item.id:
                                slot["id"] = item.id
                            if item.function:
                                slot["name"] += item.function.name or ""
                                slot["arguments"] += item.function.arguments or ""
                        if choice.finish_reason:
                            yield Finish(choice.finish_reason)
            assembled = [pending[key] for key in sorted(pending)] + unindexed
            if assembled:
                # 模型没有给 id 时自己生成一个，回传工具结果时要用它对应
                yield ToolCalls(
                    [
                        ToolCall(
                            id=slot["id"] or f"call_{position}",
                            name=slot["name"],
                            arguments=slot["arguments"],
                        )
                        for position, slot in enumerate(assembled)
                    ]
                )
        except openai.APIError as exc:
            error = _translate_error(exc)
            # request_id 可以用在智谱开放平台后台排查问题
            logger.warning(
                "模型服务调用失败（模型 %s）：%s（request_id=%s）",
                self._model,
                error.message,
                getattr(exc, "request_id", None),
            )
            raise error from exc
