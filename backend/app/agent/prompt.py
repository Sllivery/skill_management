"""system prompt 和发给模型的消息列表。"""

from typing import Any

from app.schemas import ChatMessage, Role
from app.skills.models import IndexMode, SkillIndex

BASE_SYSTEM_PROMPT = (
    "你是一个友好、可靠的 AI 助手。"
    "回答要准确、直接，先给结论，再给必要的解释；"
    "不确定的内容要如实说明，不要编造。"
    "默认使用与用户相同的语言回答。"
)

_READ_FILES = "skill 的正文可能引用同目录下的其它文件，load_skill 的返回结果里有可读取的文件列表，用 read_skill_file(name, path) 读取。"

# 索引前面的使用说明，按索引模式区分
SKILL_RULES: dict[IndexMode, str] = {
    IndexMode.FULL: (
        "## 技能使用规则\n"
        "下方列出了当前已加载的 skill，每个只有名字和描述。\n"
        "1. 用户任务与某个 skill 的描述匹配时，先调用 load_skill(name) 读取它的正文，再按正文执行。\n"
        f"2. {_READ_FILES}\n"
        "3. 与任务无关的 skill 不要加载。"
    ),
    IndexMode.COMPACT: (
        "## 技能使用规则\n"
        "当前加载的 skill 较多，下方只列出了名字。\n"
        "1. 需要了解某个 skill 的用途时，先调用 search_skills(query)，它会返回最相关的 skill 的描述。\n"
        "2. 确定要用某个 skill 后，先调用 load_skill(name) 读取正文，再按正文执行。\n"
        f"3. {_READ_FILES}\n"
        "4. 与任务无关的 skill 不要加载。"
    ),
    IndexMode.RETRIEVAL: (
        "## 技能使用规则\n"
        "当前加载了 {skill_count} 个 skill，数量太多，下方没有列出。\n"
        "1. 先调用 search_skills(query) 查找与任务相关的 skill，它会返回最相关的 skill 的描述。\n"
        "2. 确定要用某个 skill 后，先调用 load_skill(name) 读取正文，再按正文执行。\n"
        f"3. {_READ_FILES}\n"
        "4. 与任务无关的 skill 不要加载。"
    ),
}


def build_system_prompt(index: SkillIndex) -> str:
    """基础指令，加上 skill 的使用规则和索引。没有任何已加载的 skill 时只有基础指令。"""
    if index.skill_count == 0:
        return BASE_SYSTEM_PROMPT
    parts = [BASE_SYSTEM_PROMPT, SKILL_RULES[index.mode].format(skill_count=index.skill_count)]
    if index.text:
        parts.append(index.text)
    return "\n\n".join(parts)


def build_messages(
    conversation: list[ChatMessage],
    system_prompt: str,
    max_history_messages: int,
) -> list[dict[str, Any]]:
    """把一轮对话转成模型接口需要的消息列表：system + 最近的历史 + 本轮输入。

    历史最多保留 max_history_messages 条。截断后如果开头是 assistant，会继续丢弃，
    保证历史从一条 user 消息开始。本轮输入（最后一条）始终保留。
    """
    current = conversation[-1]
    history = conversation[:-1][-max_history_messages:] if max_history_messages > 0 else []
    while history and history[0].role is not Role.USER:
        history = history[1:]
    return [
        {"role": "system", "content": system_prompt},
        *({"role": message.role.value, "content": message.content} for message in history),
        {"role": current.role.value, "content": current.content},
    ]
