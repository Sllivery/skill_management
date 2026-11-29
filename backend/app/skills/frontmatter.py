"""解析并校验 SKILL.md 的 frontmatter。

SKILL.md 的结构：

    ---
    name: short-drama-script
    description: 写短剧剧本时使用。……
    ---
    # 正文……

规则与 Agent Skills 规范一致：name 和 description 必填，其余字段忽略。
"""

import re
from dataclasses import dataclass

import yaml

MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024

# 小写字母、数字、连字符；连字符不能出现在开头、结尾，也不能连续出现
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

_OPENING_LINE = re.compile(r"\A---[ \t]*\n")
_CLOSING_LINE = re.compile(r"^---[ \t]*(?:\n|\Z)", re.MULTILINE)

# YAML 文本从文件的第二行开始（第一行是开头的 ---）
FIRST_FRONTMATTER_LINE = 2

# PyYAML 的报错原文是英文，常见的几种补充一句中文说明
_YAML_HINTS = {
    "mapping values are not allowed here": (
        "可能是上一行的字段名后面缺少冒号，或者值里出现了「冒号加空格」；"
        "值里有冒号时请把整个值用引号括起来"
    ),
    "could not find expected ':'": "这一行缺少冒号，或冒号后面没有空格",
    "found character that cannot start any token": "出现了无法识别的字符，例如用 Tab 缩进",
    "found undefined alias": "引用了未定义的锚点（&… / *…）",
    "expected <block end>, but found '-' indicator": "列表项的缩进不一致",
}


class FrontmatterError(ValueError):
    """frontmatter 格式不对。message 是给用户看的说明。"""


@dataclass(frozen=True)
class Frontmatter:
    name: str
    description: str


def split_frontmatter(content: str) -> tuple[str, str]:
    """把文件内容拆成 YAML 部分和正文，两者之间的分隔线不包含在内。"""
    # 统一成 LF，这样正文里不会残留 \r，报错里的行号也好算
    text = content.removeprefix("\ufeff").replace("\r\n", "\n")
    opening = _OPENING_LINE.match(text)
    if not opening:
        raise FrontmatterError("文件开头缺少 `---`：SKILL.md 必须以 YAML frontmatter 起始")
    rest = text[opening.end() :]
    closing = _CLOSING_LINE.search(rest)
    if not closing:
        raise FrontmatterError("frontmatter 没有闭合：缺少结束标记 `---`")
    return rest[: closing.start()], rest[closing.end() :]


def parse_frontmatter(content: str, *, directory_name: str) -> tuple[Frontmatter, str]:
    """解析并校验 frontmatter，返回 (Frontmatter, 正文)。

    按顺序检查，遇到第一条不合格就抛 FrontmatterError。
    """
    yaml_text, body = split_frontmatter(content)

    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise FrontmatterError(f"YAML 解析失败：{_describe_yaml_error(exc)}") from exc
    if data is None:
        raise FrontmatterError("frontmatter 是空的，至少需要 `name` 和 `description` 两个字段")
    if not isinstance(data, dict):
        raise FrontmatterError("frontmatter 必须是键值对形式，例如 `name: my-skill`")

    name = _required_string(data, "name")
    if not NAME_PATTERN.match(name) or len(name) > MAX_NAME_LENGTH:
        raise FrontmatterError(
            f"`name` 不合法：只能使用小写字母、数字和连字符，长度不超过 {MAX_NAME_LENGTH}，"
            "连字符不能出现在开头、结尾或连续出现"
        )
    if name != directory_name:
        raise FrontmatterError(f"`name`（{name}）与所在目录名（{directory_name}）不一致")

    description = _required_string(data, "description")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise FrontmatterError(
            f"`description` 超过 {MAX_DESCRIPTION_LENGTH} 个字符（现在有 {len(description)} 个）"
        )

    return Frontmatter(name=name, description=description.strip()), body.strip("\n")


def _required_string(data: dict, field: str) -> str:
    """取出必填的字符串字段。没有这个字段、字段为空、类型不对分别给出不同的提示。"""
    if field not in data:
        raise FrontmatterError(f"缺少必填字段 `{field}`")
    value = data[field]
    if value is None:
        raise FrontmatterError(f"`{field}` 不能为空")
    if not isinstance(value, str):
        raise FrontmatterError(f"`{field}` 必须是字符串，现在是 {type(value).__name__} 类型的 `{value}`")
    if not value.strip():
        raise FrontmatterError(f"`{field}` 不能为空")
    return value


def _describe_yaml_error(exc: yaml.YAMLError) -> str:
    """把 PyYAML 的报错转成用户能看懂的说明，行号换算成文件里的行号。"""
    mark = getattr(exc, "problem_mark", None)
    problem = (getattr(exc, "problem", None) or str(exc)).strip()
    hint = _YAML_HINTS.get(problem)
    location = f"第 {mark.line + FIRST_FRONTMATTER_LINE} 行第 {mark.column + 1} 列，" if mark is not None else ""
    return f"{location}{problem}" + (f"。{hint}" if hint else "")
