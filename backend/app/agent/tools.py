"""Agent 可以调用的工具：读取 skill 正文、读取 skill 引用的文件、搜索 skill。"""

import inspect
import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from app.skills.files import SkillFileError, read_skill_file
from app.skills.models import Skill, SkillSnapshot

# search_skills 最多返回多少个结果
SEARCH_LIMIT = 10
# 报错里最多列出多少个 skill 名字
NAME_LIST_LIMIT = 20

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": (
                "加载一个 skill 的完整正文。用户任务与某个 skill 的描述匹配时，"
                "先调用它拿到正文，再按正文执行。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "skill 的名字，例如 short-drama-outline"}
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_skill_file",
            "description": (
                "读取 skill 正文引用到的其它文件，例如 references/ 或 templates/ 下的文件。"
                "path 是相对于 skill 目录的路径，load_skill 的返回结果里有可读取的文件列表。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "skill 的名字"},
                    "path": {
                        "type": "string",
                        "description": "相对于 skill 目录的路径，例如 references/style.md",
                    },
                },
                "required": ["name", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_skills",
            "description": (
                "按关键词查找 skill，返回最相关的若干个 skill 的名字和描述。"
                "prompt 里只列了 skill 的名字、需要了解用途时，先调用它。"
            ),
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "关键词，例如 大纲"}},
                "required": ["query"],
            },
        },
    },
]


class ToolError(ValueError):
    """工具执行失败。message 会作为结果返回给模型，模型可以据此重试或换一种做法。"""


@dataclass(frozen=True)
class ToolResult:
    # 返回给模型的内容，会序列化成 JSON
    data: dict[str, Any]
    # 这次调用涉及到的 skill，以及是通过哪个工具、哪个文件。search_skills 不针对单个 skill，后三项为 None
    skill: str | None = None
    via: str | None = None
    path: str | None = None


class ToolKit:
    """基于一份快照执行工具。快照整体替换，所以一轮对话里看到的 skill 集合是固定的。"""

    def __init__(
        self,
        snapshot: SkillSnapshot,
        *,
        max_result_chars: int = 20000,
        max_file_bytes: int = 204800,
    ) -> None:
        # 只有已加载（ready）的 skill 能被读取，被覆盖的和校验失败的不在其中
        self._skills = {skill.name: skill for skill in snapshot.skills}
        self._by_lower_name = {skill.name.lower(): skill for skill in snapshot.skills}
        self._max_result_chars = max_result_chars
        self._max_file_bytes = max_file_bytes

    @staticmethod
    def definitions() -> list[dict[str, Any]]:
        """工具定义，格式与 OpenAI 的 function calling 一致。"""
        return TOOL_DEFINITIONS

    def execute(self, name: str, arguments: str) -> ToolResult:
        handlers: dict[str, Callable[..., ToolResult]] = {
            "load_skill": self._load_skill,
            "read_skill_file": self._read_skill_file,
            "search_skills": self._search_skills,
        }
        handler = handlers.get(name)
        if handler is None:
            raise ToolError(f"没有名为 {name} 的工具，可用的工具有：{'、'.join(sorted(handlers))}")
        params = _parse_arguments(arguments)
        # 按工具函数的签名检查参数，缺了或多了都明确告诉模型是哪一个
        signature = inspect.signature(handler)
        missing = [key for key, item in signature.parameters.items() if key not in params and item.default is inspect.Parameter.empty]
        if missing:
            raise ToolError(f"{name} 缺少必要的参数：{'、'.join(missing)}")
        unknown = [key for key in params if key not in signature.parameters]
        if unknown:
            raise ToolError(f"{name} 不认识这些参数：{'、'.join(unknown)}")
        return handler(**params)

    def _load_skill(self, name: str) -> ToolResult:
        skill = self._find(_text_param("name", name))
        content, note = _truncate(skill.body, self._max_result_chars)
        data: dict[str, Any] = {
            "name": skill.name,
            "description": skill.description,
            "level": skill.level.value,
            "content": content,
            "files": skill.files,
        }
        if note:
            data["note"] = note
        return ToolResult(data, skill=skill.name, via="load_skill")

    def _read_skill_file(self, name: str, path: str) -> ToolResult:
        skill = self._find(_text_param("name", name))
        relative = _text_param("path", path)
        try:
            content = read_skill_file(skill, relative, max_bytes=self._max_file_bytes)
        except SkillFileError as exc:
            raise ToolError(str(exc)) from exc
        content, note = _truncate(content, self._max_result_chars)
        data: dict[str, Any] = {"name": skill.name, "path": relative, "content": content}
        if note:
            data["note"] = note
        return ToolResult(data, skill=skill.name, via="read_skill_file", path=relative)

    def _search_skills(self, query: str) -> ToolResult:
        terms = _terms(_text_param("query", query))
        if not terms:
            raise ToolError("query 里没有可以检索的内容")
        ranked = sorted(self._skills.values(), key=lambda skill: (-_score(skill, terms), skill.name))
        matches = [skill for skill in ranked if _score(skill, terms) > 0][:SEARCH_LIMIT]
        data: dict[str, Any] = {
            "matches": [
                {"name": skill.name, "description": skill.description, "level": skill.level.value}
                for skill in matches
            ]
        }
        if not matches:
            data["note"] = "没有找到相关的 skill"
        return ToolResult(data)

    def _find(self, name: str) -> Skill:
        skill = self._skills.get(name) or self._by_lower_name.get(name.lower())
        if skill is not None:
            return skill
        # 按名字的字符串相似度推荐。同一批 skill 的名字常有相同的前缀，会把所有名字的相似度都抬高，
        # 所以只保留和最像的那个差距很小的候选
        ratios = {candidate: _similarity(candidate, name) for candidate in self._skills}
        best = max(ratios.values(), default=0.0)
        close = sorted(candidate for candidate, ratio in ratios.items() if ratio >= best - 0.05 and ratio >= 0.6)
        if close:
            raise ToolError(
                f"没有名为「{name}」的已加载 skill，名字相近的有：{'、'.join(close[:NAME_LIST_LIMIT])}"
            )
        known = "、".join(sorted(self._skills)[:NAME_LIST_LIMIT])
        more = "" if len(self._skills) <= NAME_LIST_LIMIT else f" 等 {len(self._skills)} 个"
        raise ToolError(f"没有名为「{name}」的已加载 skill。可以加载的有：{known}{more}")


def _similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left.lower(), right.lower()).ratio()


def _parse_arguments(arguments: str) -> dict[str, Any]:
    try:
        params = json.loads(arguments or "{}")
    except json.JSONDecodeError as exc:
        raise ToolError(f"arguments 不是合法的 JSON：{exc.msg}") from exc
    if not isinstance(params, dict):
        raise ToolError("arguments 必须是一个 JSON 对象")
    return params


def _text_param(key: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"参数 {key} 必须是非空的字符串")
    return value.strip()


def _truncate(content: str, limit: int) -> tuple[str, str | None]:
    if len(content) <= limit:
        return content, None
    return content[:limit], f"内容过长，已截断，只返回了前 {limit} 个字符（全文共 {len(content)} 个字符）"


_ASCII_WORD = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
_HAN_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def _terms(text: str) -> list[str]:
    """把文本切成检索项：英文和数字按词（带连字符的词再拆一层），中文按相邻两个字一组。"""
    terms: list[str] = []
    for word in _ASCII_WORD.findall(text.lower()):
        terms.append(word)
        terms.extend(part for part in re.split(r"[-_]", word) if part != word)
    for run in _HAN_RUN.findall(text):
        if len(run) == 1:
            terms.append(run)
        terms.extend(run[index : index + 2] for index in range(len(run) - 1))
    return terms


def _score(skill: Skill, query_terms: list[str]) -> int:
    """查询里的检索项在名字和描述里命中得越多越相关，名字命中的权重更高。"""
    name_terms = Counter(_terms(skill.name))
    description_terms = Counter(_terms(skill.description))
    return sum(3 * name_terms[term] + description_terms[term] for term in query_terms)
