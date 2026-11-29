"""system prompt 和发给模型的消息列表。"""

from app.schemas import ChatMessage, Role
from app.skills.models import IndexMode, SkillIndex

BASE_SYSTEM_PROMPT = (
    "你是一个友好、可靠的 AI 助手。"
    "回答要准确、直接，先给结论，再给必要的解释；"
    "不确定的内容要如实说明，不要编造。"
    "默认使用与用户相同的语言回答。"
)

# 还没有接入 load_skill 等工具，所以明确告诉模型不能声称自己读过某个 skill 的正文。
# 接入工具（B5）后，这段说明会改成让模型先调用工具读取正文。
_NO_TOOL_NOTE = "本次对话还不能加载 skill 的正文：不要声称已经读取或执行了某个 skill。"

# 索引前面的使用说明，按索引模式区分
SKILL_RULES: dict[IndexMode, str] = {
    IndexMode.FULL: (
        "## 可用的 skill\n"
        "下面列出了当前已加载的 skill，每个只有名字和描述。"
        "用户的问题与某个 skill 相关时，可以告诉用户有这个 skill，并按它的描述给出建议。"
        + _NO_TOOL_NOTE
    ),
    IndexMode.COMPACT: "## 可用的 skill\n当前加载的 skill 较多，下面只列出了名字，按级别分组。" + _NO_TOOL_NOTE,
    IndexMode.RETRIEVAL: "## 可用的 skill\n当前加载了 {skill_count} 个 skill，数量太多，这里没有列出。" + _NO_TOOL_NOTE,
}


def build_system_prompt(index: SkillIndex) -> str:
    """基础指令，加上 skill 索引和它的使用说明。没有任何已加载的 skill 时只有基础指令。"""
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
) -> list[dict[str, str]]:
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
