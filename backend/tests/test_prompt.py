from app.agent.prompt import BASE_SYSTEM_PROMPT, build_messages, build_system_prompt
from app.skills.models import IndexMode, SkillIndex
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


def index_of(mode=IndexMode.FULL, text="<skills>\n- a-skill: 描述\n</skills>", skill_count=1):
    return SkillIndex(mode=mode, text=text, tokens=20, budget=8000, skill_count=skill_count)


def test_without_skills_the_system_prompt_is_just_the_base_prompt():
    assert build_system_prompt(SkillIndex()) == BASE_SYSTEM_PROMPT


def test_full_index_is_appended_after_the_rules():
    prompt = build_system_prompt(index_of())

    assert prompt.startswith(BASE_SYSTEM_PROMPT + "\n\n## 技能使用规则\n")
    assert prompt.endswith("<skills>\n- a-skill: 描述\n</skills>")
    # 索引里只有名字和描述，所以要求模型先读正文再执行
    assert "先调用 load_skill(name) 读取它的正文，再按正文执行" in prompt
    assert "read_skill_file(name, path)" in prompt
    # 全量模式下描述都在，不需要再搜索
    assert "search_skills" not in prompt


def test_compact_index_uses_its_own_rules():
    prompt = build_system_prompt(index_of(IndexMode.COMPACT, "<skills>\n- 团队级: a-skill\n</skills>"))

    assert "只列出了名字" in prompt
    # 只有名字时，先搜索了解描述，再加载正文
    assert prompt.index("search_skills(query)") < prompt.index("load_skill(name)")
    assert prompt.endswith("<skills>\n- 团队级: a-skill\n</skills>")


def test_retrieval_index_has_no_list_and_states_the_count():
    prompt = build_system_prompt(index_of(IndexMode.RETRIEVAL, text="", skill_count=120))

    assert "<skills>" not in prompt
    assert "当前加载了 120 个 skill，数量太多，下方没有列出" in prompt
    assert prompt.index("search_skills(query)") < prompt.index("load_skill(name)")
