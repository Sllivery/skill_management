"""system prompt 和发给模型的消息列表。"""

from app.schemas import ChatMessage, Role

BASE_SYSTEM_PROMPT = (
    "你是一个友好、可靠的 AI 助手。"
    "回答要准确、直接，先给结论，再给必要的解释；"
    "不确定的内容要如实说明，不要编造。"
    "默认使用与用户相同的语言回答。"
)


def build_system_prompt() -> str:
    # skill 索引接入后在这里拼接
    return BASE_SYSTEM_PROMPT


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
