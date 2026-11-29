"""一轮对话的执行：调用模型，并把全过程整理成推送给前端的事件。"""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.agent.client import Finish, LlmClient, LlmError, ReasoningDelta, TextDelta, Usage
from app.agent.prompt import build_messages, build_system_prompt
from app.config import Settings
from app.schemas import ChatMessage
from app.skills.models import MODE_LABELS, SkillIndex

logger = logging.getLogger(__name__)

# 模型服务用这些 finish_reason 表示异常结束，要转成用户能看懂的错误
SPECIAL_FINISH_REASONS = {
    "sensitive": ("content_filtered", "内容触发安全审核，已被拦截"),
    "network_error": ("upstream_error", "模型推理异常，请稍后重试"),
    "model_context_window_exceeded": ("context_exceeded", "对话过长，超出模型的上下文窗口，请开启新对话"),
}


@dataclass(frozen=True)
class TurnEvent:
    """type 是 SSE 的 event 名，data 会被序列化成 JSON。"""

    type: str
    data: dict


class AgentRunner:
    def __init__(self, client: LlmClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    async def run(self, conversation: list[ChatMessage], index: SkillIndex) -> AsyncIterator[TurnEvent]:
        """执行一轮对话。conversation 是完整对话，最后一条是本轮的用户输入。

        index 是本轮开始时取到的 skill 索引，整轮对话都用这一份。
        """
        turn_id = uuid.uuid4().hex
        started = time.perf_counter()
        yield TurnEvent(
            "turn_start",
            {
                "turn_id": turn_id,
                "skill_count": index.skill_count,
                "index_mode": index.mode.value,
                "index_tokens": index.tokens,
            },
        )

        system_prompt = build_system_prompt(index)
        messages = build_messages(conversation, system_prompt, self._settings.max_history_messages)
        logger.info(
            "对话轮次 %s 开始：索引 %s模式，%d 个 skill，约 %d tokens",
            turn_id,
            MODE_LABELS[index.mode],
            index.skill_count,
            index.tokens,
        )
        finish_reason = None
        tokens = None
        try:
            async for event in self._client.stream(messages):
                match event:
                    case ReasoningDelta(content):
                        yield TurnEvent("reasoning", {"content": content})
                    case TextDelta(content):
                        yield TurnEvent("delta", {"content": content})
                    case Usage(prompt_tokens=p, completion_tokens=c, total_tokens=t):
                        tokens = (p, c)
                        yield TurnEvent(
                            "usage",
                            {"prompt_tokens": p, "completion_tokens": c, "total_tokens": t},
                        )
                    case Finish(reason):
                        finish_reason = reason
        except LlmError as exc:
            # 上游失败的细节（状态码、错误码、request_id）由客户端记录，这里只记轮次和结论
            logger.warning("对话轮次 %s 失败：%s", turn_id, exc.message)
            yield TurnEvent("error", {"code": exc.code, "message": exc.message})
            return

        elapsed = time.perf_counter() - started
        if finish_reason in SPECIAL_FINISH_REASONS:
            code, message = SPECIAL_FINISH_REASONS[finish_reason]
            logger.warning(
                "对话轮次 %s 异常结束：finish_reason=%s，耗时 %.1f 秒",
                turn_id,
                finish_reason,
                elapsed,
            )
            yield TurnEvent("error", {"code": code, "message": message})
            return

        logger.info(
            "对话轮次 %s 结束：耗时 %.1f 秒，输入 %s tokens，输出 %s tokens，finish_reason=%s",
            turn_id,
            elapsed,
            tokens[0] if tokens else "-",
            tokens[1] if tokens else "-",
            finish_reason,
        )
        yield TurnEvent("turn_end", {"finish_reason": finish_reason})
