from app.agent.prompt import BASE_SYSTEM_PROMPT, build_messages
from app.schemas import ChatMessage, Role
from tests.fakes import make_settings


def message(role: Role, content: str) -> ChatMessage:
    return ChatMessage(role=role, content=content)


def contents(messages: list[dict[str, str]]) -> list[str]:
    return [item["content"] for item in messages]


def test_system_prompt_comes_first():
    messages = build_messages([message(Role.USER, "hi")], BASE_SYSTEM_PROMPT, 10)
    assert contents(messages) == [BASE_SYSTEM_PROMPT, "hi"]
    assert messages[0]["role"] == "system"


def test_history_is_limited_to_the_most_recent_messages():
    conversation = [message(Role.USER if i % 2 == 0 else Role.ASSISTANT, f"m{i}") for i in range(7)]
    messages = build_messages(conversation, BASE_SYSTEM_PROMPT, 2)
    assert contents(messages) == [BASE_SYSTEM_PROMPT, "m4", "m5", "m6"]


def test_history_starts_with_a_user_message_after_trimming():
    conversation = [message(Role.USER if i % 2 == 0 else Role.ASSISTANT, f"m{i}") for i in range(7)]
    # 只保留 1 条历史时落在 assistant 上，它会被丢弃
    messages = build_messages(conversation, BASE_SYSTEM_PROMPT, 1)
    assert contents(messages) == [BASE_SYSTEM_PROMPT, "m6"]


def test_zero_history_sends_only_the_current_input():
    conversation = [message(Role.USER, "m0"), message(Role.ASSISTANT, "m1"), message(Role.USER, "m2")]
    messages = build_messages(conversation, BASE_SYSTEM_PROMPT, 0)
    assert contents(messages) == [BASE_SYSTEM_PROMPT, "m2"]


def test_history_limit_can_be_configured():
    conversation = [message(Role.USER, f"m{i}") for i in range(6)]
    messages = build_messages(conversation, BASE_SYSTEM_PROMPT, make_settings(max_history_messages=3).max_history_messages)
    # system + 3 条历史 + 本轮输入
    assert contents(messages) == [BASE_SYSTEM_PROMPT, "m2", "m3", "m4", "m5"]
