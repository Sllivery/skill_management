import json
from pathlib import Path

import pytest

from app.agent.client import Finish, LlmError, ReasoningDelta, TextDelta, ToolCall, ToolCalls, Usage
from app.agent.prompt import BASE_SYSTEM_PROMPT
from app.agent.tools import TOOL_DEFINITIONS
from app.agent.runner import AgentRunner
from app.config import Settings
from app.schemas import ChatMessage, Role
from app.skills.models import IndexMode, SkillIndex, SkillLevel, SkillSnapshot
from app.skills.registry import load_snapshot
from tests.fakes import FakeClient, collect, make_settings
from tests.skill_fixtures import sources, write_level_skill

HI = [ChatMessage(role=Role.USER, content="hi")]
CALL_SKILL = ToolCall("call_1", "load_skill", '{"name": "outline"}')
FINAL_ANSWER = [TextDelta("这是最终回答"), Usage(150, 20, 170), Finish("stop")]


def run(script, snapshot: SkillSnapshot | None = None, settings: Settings | None = None, conversation=None):
    """执行一轮对话，返回 (事件列表, 假客户端)。"""
    fake = FakeClient(script)
    events = collect(AgentRunner(fake, settings or make_settings()).run(conversation or HI, snapshot or SkillSnapshot()))
    return events, fake


def types(events: list) -> list[str]:
    return [event.type for event in events]


def data(events: list, event_type: str) -> list[dict]:
    return [event.data for event in events if event.type == event_type]


def snapshot_with(tmp_path: Path, **kwargs) -> SkillSnapshot:
    """在临时目录里放一个名为 outline 的 skill，扫描后返回快照。"""
    write_level_skill(tmp_path, SkillLevel.TEAM, "outline", **kwargs)
    return load_snapshot(sources(tmp_path), tmp_path)


# ---------- 不涉及工具的情况 ----------


def test_events_are_emitted_in_order():
    events, _ = run([ReasoningDelta("想一想"), TextDelta("你"), TextDelta("好"), Usage(10, 2, 12), Finish("stop")])
    assert types(events) == ["turn_start", "reasoning", "delta", "delta", "usage", "turn_end"]
    assert set(events[0].data) == {"turn_id", "skill_count", "index_mode", "index_tokens"}
    assert events[1].data == {"content": "想一想"}
    assert events[2].data == {"content": "你"}
    assert events[4].data == {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
    assert events[5].data == {"finish_reason": "stop", "skills": [], "tool_rounds": 0}


def test_without_skills_no_tools_are_offered_to_the_model():
    _, fake = run([TextDelta("ok"), Finish("stop")])

    assert fake.tools == [None]


def test_conversation_is_sent_to_the_model_with_system_prompt():
    conversation = [
        ChatMessage(role=Role.USER, content="第一问"),
        ChatMessage(role=Role.ASSISTANT, content="第一答"),
        ChatMessage(role=Role.USER, content="第二问"),
    ]
    _, fake = run([TextDelta("ok"), Finish("stop")], conversation=conversation)

    assert [m["content"] for m in fake.requests[0]] == [BASE_SYSTEM_PROMPT, "第一问", "第一答", "第二问"]
    assert [m["role"] for m in fake.requests[0]] == ["system", "user", "assistant", "user"]


def test_truncated_answer_still_ends_the_turn():
    events, _ = run([TextDelta("回答被截"), Finish("length")])

    assert types(events) == ["turn_start", "delta", "turn_end"]
    assert events[-1].data["finish_reason"] == "length"


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("sensitive", "content_filtered"),
        ("network_error", "upstream_error"),
        ("model_context_window_exceeded", "context_exceeded"),
    ],
)
def test_abnormal_finish_reasons_become_errors(reason: str, code: str):
    events, _ = run([TextDelta("部分"), Finish(reason)])

    assert types(events) == ["turn_start", "delta", "error"]
    assert events[-1].data["code"] == code


def test_upstream_error_is_reported_and_stops_the_turn():
    events, _ = run([TextDelta("部分"), LlmError("unauthorized", "API Key 无效或已失效"), TextDelta("不该出现")])

    assert types(events) == ["turn_start", "delta", "error"]
    assert events[-1].data == {"code": "unauthorized", "message": "API Key 无效或已失效"}


def test_turn_id_is_unique_per_turn():
    first, _ = run([TextDelta("a"), Finish("stop")])
    second, _ = run([TextDelta("a"), Finish("stop")])

    assert first[0].data["turn_id"] != second[0].data["turn_id"]


def test_turn_start_reports_the_skill_index(tmp_path: Path):
    snapshot = snapshot_with(tmp_path)

    events, fake = run([TextDelta("ok"), Finish("stop")], snapshot)

    assert events[0].data["skill_count"] == 1
    assert events[0].data["index_mode"] == "full"
    assert events[0].data["index_tokens"] > 0
    # 索引文本跟在基础指令后面，一起作为 system 消息发给模型
    assert fake.requests[0][0]["content"].endswith("<skills>\n- outline: 示例描述，说明什么时候使用 outline。\n</skills>")


def test_tools_are_offered_when_skills_exist(tmp_path: Path):
    _, fake = run([TextDelta("ok"), Finish("stop")], snapshot_with(tmp_path))

    assert [tool["function"]["name"] for tool in fake.tools[0]] == ["load_skill", "read_skill_file", "search_skills"]


# ---------- 工具循环 ----------


def test_tool_call_is_executed_and_its_result_is_sent_back(tmp_path: Path):
    snapshot = snapshot_with(tmp_path, body="# 大纲的正文\n\n先定一句话故事。\n")

    events, fake = run([[ToolCalls([CALL_SKILL]), Usage(100, 5, 105), Finish("tool_calls")], FINAL_ANSWER], snapshot)

    assert types(events) == ["turn_start", "tool_call", "skill_loaded", "delta", "usage", "turn_end"]
    assert data(events, "tool_call") == [{"call_id": "call_1", "tool": "load_skill", "arguments": {"name": "outline"}}]
    assert data(events, "skill_loaded") == [{"name": "outline", "via": "load_skill", "path": None, "ok": True}]
    # 两次调用模型的用量加在一起
    assert data(events, "usage") == [{"prompt_tokens": 250, "completion_tokens": 25, "total_tokens": 275}]
    assert events[-1].data == {
        "finish_reason": "stop",
        "skills": [{"name": "outline", "via": "load_skill", "path": None, "ok": True}],
        "tool_rounds": 1,
    }

    # 第二次请求里带着工具调用和它的结果
    second = fake.requests[1]
    assistant, tool_message = second[-2], second[-1]
    assert assistant["role"] == "assistant"
    assert assistant["tool_calls"] == [
        {"id": "call_1", "type": "function", "function": {"name": "load_skill", "arguments": '{"name": "outline"}'}}
    ]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "call_1"
    result = json.loads(tool_message["content"])
    assert result["content"] == "# 大纲的正文\n\n先定一句话故事。"
    assert result["name"] == "outline"


def test_referenced_file_is_read_with_its_path(tmp_path: Path):
    snapshot = snapshot_with(tmp_path, files={"references/style.md": "风格指南\n"})
    call = ToolCall("call_2", "read_skill_file", '{"name": "outline", "path": "references/style.md"}')

    events, fake = run([[ToolCalls([call]), Finish("tool_calls")], FINAL_ANSWER], snapshot)

    assert data(events, "skill_loaded") == [
        {"name": "outline", "via": "read_skill_file", "path": "references/style.md", "ok": True}
    ]
    assert json.loads(fake.requests[1][-1]["content"])["content"] == "风格指南\n"


def test_search_does_not_count_as_loading_a_skill(tmp_path: Path):
    snapshot = snapshot_with(tmp_path)
    call = ToolCall("call_3", "search_skills", '{"query": "示例"}')

    events, fake = run([[ToolCalls([call]), Finish("tool_calls")], FINAL_ANSWER], snapshot)

    assert data(events, "tool_call")[0]["tool"] == "search_skills"
    assert data(events, "skill_loaded") == []
    assert events[-1].data["skills"] == []
    assert json.loads(fake.requests[1][-1]["content"])["matches"][0]["name"] == "outline"


def test_failed_tool_call_is_reported_and_the_model_can_continue(tmp_path: Path):
    snapshot = snapshot_with(tmp_path)
    call = ToolCall("call_4", "load_skill", '{"name": "no-such-skill"}')

    events, fake = run([[ToolCalls([call]), Finish("tool_calls")], FINAL_ANSWER], snapshot)

    assert data(events, "skill_loaded") == [{"name": "no-such-skill", "via": "load_skill", "path": None, "ok": False}]
    # 失败的原因交给模型，这一轮对话照常进行
    assert "没有名为「no-such-skill」" in json.loads(fake.requests[1][-1]["content"])["error"]
    assert types(events) == ["turn_start", "tool_call", "skill_loaded", "delta", "usage", "turn_end"]


def test_unknown_tool_is_reported_to_the_model(tmp_path: Path):
    snapshot = snapshot_with(tmp_path)

    events, fake = run([[ToolCalls([ToolCall("c", "run_shell", "{}")]), Finish("tool_calls")], FINAL_ANSWER], snapshot)

    assert "没有名为 run_shell 的工具" in json.loads(fake.requests[1][-1]["content"])["error"]
    assert events[-1].data["tool_rounds"] == 1


def test_several_tool_calls_in_one_round_are_executed_in_order(tmp_path: Path):
    snapshot = snapshot_with(tmp_path, files={"references/style.md": "风格指南\n"})
    calls = ToolCalls(
        [
            CALL_SKILL,
            ToolCall("call_2", "read_skill_file", '{"name": "outline", "path": "references/style.md"}'),
        ]
    )

    events, fake = run([[calls, Finish("tool_calls")], FINAL_ANSWER], snapshot)

    assert data(events, "tool_call") == [
        {"call_id": "call_1", "tool": "load_skill", "arguments": {"name": "outline"}},
        {"call_id": "call_2", "tool": "read_skill_file", "arguments": {"name": "outline", "path": "references/style.md"}},
    ]
    assert events[-1].data["tool_rounds"] == 1
    assert [message["tool_call_id"] for message in fake.requests[1][-2:]] == ["call_1", "call_2"]


def test_tool_rounds_are_limited(tmp_path: Path):
    snapshot = snapshot_with(tmp_path)
    wants_tool = [ToolCalls([ToolCall("call_x", "search_skills", '{"query": "x"}')]), Finish("tool_calls")]

    events, fake = run([wants_tool, wants_tool, wants_tool, wants_tool], snapshot, make_settings(max_tool_rounds=2))

    assert types(events)[-1] == "error"
    assert events[-1].data["code"] == "too_many_tool_calls"
    # 只执行了 2 轮工具，模型被调用了 3 次
    assert len(data(events, "tool_call")) == 2
    assert len(fake.requests) == 3


def test_abnormal_finish_stops_the_turn_before_running_tools(tmp_path: Path):
    events, fake = run([[ToolCalls([CALL_SKILL]), Finish("sensitive")], FINAL_ANSWER], snapshot_with(tmp_path))

    # 被安全拦截的那一次调用里虽然带了工具调用，但工具不会被执行
    assert types(events) == ["turn_start", "error"]
    assert events[-1].data["code"] == "content_filtered"
    assert len(fake.requests) == 1


def test_text_before_a_tool_call_is_streamed(tmp_path: Path):
    events, fake = run(
        [[TextDelta("我先加载"), ToolCalls([CALL_SKILL]), Finish("tool_calls")], FINAL_ANSWER],
        snapshot_with(tmp_path),
    )

    assert data(events, "delta")[0] == {"content": "我先加载"}
    assert fake.requests[1][-2]["content"] == "我先加载"


def test_upstream_error_in_a_later_round_is_reported(tmp_path: Path):
    events, _ = run(
        [[ToolCalls([CALL_SKILL]), Finish("tool_calls")], [LlmError("timeout", "模型服务响应超时")]],
        snapshot_with(tmp_path),
    )

    assert types(events) == ["turn_start", "tool_call", "skill_loaded", "error"]
    assert events[-1].data["code"] == "timeout"


def test_tool_definitions_match_the_toolkit():
    from app.agent.tools import ToolKit

    assert ToolKit.definitions() is TOOL_DEFINITIONS
    assert [tool["function"]["name"] for tool in TOOL_DEFINITIONS] == ["load_skill", "read_skill_file", "search_skills"]


def test_index_mode_is_passed_through(tmp_path: Path):
    snapshot = snapshot_with(tmp_path)
    snapshot.index.mode = IndexMode.COMPACT

    events, _ = run([TextDelta("ok"), Finish("stop")], snapshot)

    assert events[0].data["index_mode"] == "compact"
