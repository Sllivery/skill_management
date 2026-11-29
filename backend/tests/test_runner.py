import pytest

from app.agent.client import Finish, LlmError, ReasoningDelta, TextDelta, Usage
from app.agent.prompt import BASE_SYSTEM_PROMPT
from app.skills.models import IndexMode, SkillIndex
from app.agent.runner import AgentRunner
from app.schemas import ChatMessage, Role
from tests.fakes import FakeClient, collect, make_settings


def run(script: list, conversation: list[ChatMessage] | None = None, index: SkillIndex | None = None) -> list:
    fake = FakeClient(script)
    conversation = conversation or [ChatMessage(role=Role.USER, content="hi")]
    events = collect(AgentRunner(fake, make_settings()).run(conversation, index or SkillIndex()))
    return events


def types(events: list) -> list[str]:
    return [event.type for event in events]


def test_events_are_emitted_in_order():
    events = run([ReasoningDelta("想一想"), TextDelta("你"), TextDelta("好"), Usage(10, 2, 12), Finish("stop")])
    assert types(events) == ["turn_start", "reasoning", "delta", "delta", "usage", "turn_end"]
    assert set(events[0].data) == {"turn_id", "skill_count", "index_mode", "index_tokens"}
    assert events[1].data == {"content": "想一想"}
    assert events[2].data == {"content": "你"}
    assert events[4].data == {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
    assert events[5].data == {"finish_reason": "stop"}


def test_conversation_is_sent_to_the_model_with_system_prompt():
    fake = FakeClient([TextDelta("ok"), Finish("stop")])
    conversation = [
        ChatMessage(role=Role.USER, content="第一问"),
        ChatMessage(role=Role.ASSISTANT, content="第一答"),
        ChatMessage(role=Role.USER, content="第二问"),
    ]
    collect(AgentRunner(fake, make_settings()).run(conversation, SkillIndex()))
    sent = fake.requests[0]
    assert [m["content"] for m in sent] == [BASE_SYSTEM_PROMPT, "第一问", "第一答", "第二问"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]


def test_truncated_answer_still_ends_the_turn():
    events = run([TextDelta("回答被截"), Finish("length")])
    assert types(events) == ["turn_start", "delta", "turn_end"]
    assert events[-1].data == {"finish_reason": "length"}


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("sensitive", "content_filtered"),
        ("network_error", "upstream_error"),
        ("model_context_window_exceeded", "context_exceeded"),
    ],
)
def test_abnormal_finish_reasons_become_errors(reason: str, code: str):
    events = run([TextDelta("部分"), Finish(reason)])
    assert types(events) == ["turn_start", "delta", "error"]
    assert events[-1].data["code"] == code
    assert events[-1].data["message"]


def test_upstream_error_is_reported_and_stops_the_turn():
    events = run([TextDelta("部分"), LlmError("unauthorized", "API Key 无效或已失效"), TextDelta("不该出现")])
    assert types(events) == ["turn_start", "delta", "error"]
    assert events[-1].data == {"code": "unauthorized", "message": "API Key 无效或已失效"}


def test_turn_id_is_unique_per_turn():
    first = run([TextDelta("a"), Finish("stop")])[0].data["turn_id"]
    second = run([TextDelta("a"), Finish("stop")])[0].data["turn_id"]
    assert first != second


def test_turn_start_reports_the_skill_index():
    index = SkillIndex(
        mode=IndexMode.COMPACT,
        text="<skills>\n- 团队级: a-skill\n</skills>",
        tokens=12,
        budget=8000,
        skill_count=3,
    )
    fake = FakeClient([TextDelta("ok"), Finish("stop")])

    events = collect(AgentRunner(fake, make_settings()).run([ChatMessage(role=Role.USER, content="hi")], index))

    assert events[0].type == "turn_start"
    assert events[0].data["skill_count"] == 3
    assert events[0].data["index_mode"] == "compact"
    assert events[0].data["index_tokens"] == 12
    # 索引文本跟在基础指令后面，一起作为 system 消息发给模型
    assert fake.requests[0][0]["content"].endswith("<skills>\n- 团队级: a-skill\n</skills>")
