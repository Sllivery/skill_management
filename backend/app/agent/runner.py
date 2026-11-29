"""一轮对话的执行：调用模型，按需执行工具，并把全过程整理成推送给前端的事件。"""

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from app.agent.client import Finish, LlmClient, LlmError, ReasoningDelta, TextDelta, ToolCall, ToolCalls, Usage
from app.agent.prompt import build_messages, build_system_prompt
from app.agent.tools import ToolKit, ToolError
from app.config import Settings
from app.schemas import ChatMessage
from app.skills.models import MODE_LABELS, SkillSnapshot

logger = logging.getLogger(__name__)

# 模型服务用这些 finish_reason 表示异常结束，要转成用户能看懂的错误
SPECIAL_FINISH_REASONS = {
    "sensitive": ("content_filtered", "内容触发安全审核，已被拦截"),
    "network_error": ("upstream_error", "模型推理异常，请稍后重试"),
    "model_context_window_exceeded": ("context_exceeded", "对话过长，超出模型的上下文窗口，请开启新对话"),
}

# 工具调用轮数达到上限
TOO_MANY_TOOL_ROUNDS = ("too_many_tool_calls", "本轮调用工具的次数过多，已停止")


@dataclass(frozen=True)
class TurnEvent:
    """type 是 SSE 的 event 名，data 会被序列化成 JSON。"""

    type: str
    data: dict


class AgentRunner:
    def __init__(self, client: LlmClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    async def run(self, conversation: list[ChatMessage], snapshot: SkillSnapshot) -> AsyncIterator[TurnEvent]:
        """执行一轮对话。conversation 是完整对话，最后一条是本轮的用户输入。

        snapshot 是本轮开始时取到的 skill 快照，整轮对话都用这一份：
        模型看到的索引和能加载的 skill 保持一致，不受中途重新加载的影响。
        """
        turn_id = uuid.uuid4().hex
        started = time.perf_counter()
        index = snapshot.index
        yield TurnEvent(
            "turn_start",
            {
                "turn_id": turn_id,
                "skill_count": index.skill_count,
                "index_mode": index.mode.value,
                "index_tokens": index.tokens,
            },
        )

        # 没有任何已加载的 skill 时，不注册工具，prompt 里也没有 skill 这一段
        toolkit = (
            ToolKit(
                snapshot,
                max_result_chars=self._settings.tool_result_max_chars,
                max_file_bytes=self._settings.skill_file_max_bytes,
            )
            if index.skill_count
            else None
        )
        tools = toolkit.definitions() if toolkit else None

        messages = build_messages(conversation, build_system_prompt(index), self._settings.max_history_messages)
        logger.info(
            "对话轮次 %s 开始：索引 %s模式，%d 个 skill，约 %d tokens",
            turn_id,
            MODE_LABELS[index.mode],
            index.skill_count,
            index.tokens,
        )

        skills_used: list[dict] = []
        prompt_tokens = completion_tokens = 0
        tool_rounds = 0
        finish_reason = None
        try:
            # 最多执行 max_tool_rounds 轮工具，之后模型必须给出回答
            for _ in range(self._settings.max_tool_rounds + 1):
                text, calls = "", []
                async for event in self._client.stream(messages, tools):
                    match event:
                        case ReasoningDelta(content):
                            yield TurnEvent("reasoning", {"content": content})
                        case TextDelta(content):
                            text += content
                            yield TurnEvent("delta", {"content": content})
                        case Usage(prompt_tokens=p, completion_tokens=c):
                            # 多次调用模型的用量累加，最后一起推给前端
                            prompt_tokens += p
                            completion_tokens += c
                        case ToolCalls(items):
                            calls = items
                        case Finish(reason):
                            finish_reason = reason

                if finish_reason in SPECIAL_FINISH_REASONS:
                    code, message = SPECIAL_FINISH_REASONS[finish_reason]
                    logger.warning("对话轮次 %s 异常结束：finish_reason=%s", turn_id, finish_reason)
                    yield TurnEvent("error", {"code": code, "message": message})
                    return
                if not calls:
                    # 模型没有再调用工具，这一轮的回复就是最终回答
                    break
                if tool_rounds >= self._settings.max_tool_rounds:
                    logger.warning("对话轮次 %s：工具调用轮数达到上限 %d", turn_id, self._settings.max_tool_rounds)
                    yield TurnEvent("error", {"code": TOO_MANY_TOOL_ROUNDS[0], "message": TOO_MANY_TOOL_ROUNDS[1]})
                    return

                tool_rounds += 1
                messages.append(_assistant_message(text, calls))
                for call in calls:
                    yield TurnEvent(
                        "tool_call",
                        {"call_id": call.id, "tool": call.name, "arguments": _parse_json(call.arguments)},
                    )
                    payload, used = self._execute_tool(toolkit, call, turn_id)
                    if used:
                        skills_used.append(used)
                        yield TurnEvent("skill_loaded", used)
                    messages.append(
                        {"role": "tool", "tool_call_id": call.id, "content": json.dumps(payload, ensure_ascii=False)}
                    )
        except LlmError as exc:
            # 上游失败的细节（状态码、错误码、request_id）由客户端记录，这里只记轮次和结论
            logger.warning("对话轮次 %s 失败：%s", turn_id, exc.message)
            yield TurnEvent("error", {"code": exc.code, "message": exc.message})
            return

        if prompt_tokens or completion_tokens:
            yield TurnEvent(
                "usage",
                {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                },
            )
        logger.info(
            "对话轮次 %s 结束：耗时 %.1f 秒，工具调用 %d 轮，加载了 %s，输入 %s tokens，输出 %s tokens，finish_reason=%s",
            turn_id,
            time.perf_counter() - started,
            tool_rounds,
            "、".join(item["name"] for item in skills_used) or "没有 skill",
            prompt_tokens,
            completion_tokens,
            finish_reason,
        )
        yield TurnEvent(
            "turn_end",
            {"finish_reason": finish_reason, "skills": skills_used, "tool_rounds": tool_rounds},
        )

    def _execute_tool(self, toolkit: ToolKit | None, call: ToolCall, turn_id: str) -> tuple[dict, dict | None]:
        """执行一次工具调用。返回给模型的内容，以及这一轮加载了哪个 skill（没有则为 None）。"""
        if toolkit is None:
            return {"error": f"没有名为 {call.name} 的工具"}, None
        arguments = _parse_json(call.arguments)
        used: dict | None = None
        if call.name in ("load_skill", "read_skill_file") and isinstance(arguments.get("name"), str):
            used = {"name": arguments["name"], "via": call.name, "path": arguments.get("path"), "ok": True}
        try:
            result = toolkit.execute(call.name, call.arguments)
        except ToolError as exc:
            # 失败的原因也交给模型，它可以换一个名字或路径重试
            logger.info("对话轮次 %s：%s 失败，%s", turn_id, call.name, exc)
            if used:
                used["ok"] = False
            return {"error": str(exc)}, used
        logger.info("对话轮次 %s：%s 执行成功", turn_id, call.name)
        if result.skill:
            return result.data, {"name": result.skill, "via": result.via, "path": result.path, "ok": True}
        return result.data, None


def _assistant_message(text: str, calls: list[ToolCall]) -> dict[str, Any]:
    """带上工具调用的 assistant 消息，回传给模型时必须和 tool 消息成对出现。"""
    return {
        "role": "assistant",
        "content": text,
        "tool_calls": [
            {"id": call.id, "type": "function", "function": {"name": call.name, "arguments": call.arguments}}
            for call in calls
        ],
    }


def _parse_json(text: str) -> Any:
    """尽量把工具参数解析成对象，方便前端展示；解析不了就原样返回。"""
    try:
        return json.loads(text or "{}")
    except json.JSONDecodeError:
        return text
