"""构建注入 system prompt 的 skill 索引，并控制它的长度。

skill 很多时，把所有名字和描述都放进 prompt 既贵又会分散模型的注意力。这里按 token 预算分三级：

    全量 full       名字 + 描述，全部注入
    精简 compact    超出预算：只注入名字，按级别分组
    检索 retrieval  只算名字仍超出预算：不注入清单
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from app.skills.models import LEVEL_LABELS, LEVEL_PRIORITY, IndexMode, Skill, SkillIndex, SkillLevel
from app.skills.tokens import estimate_tokens


@dataclass(frozen=True)
class IndexOptions:
    token_budget: int = 8000
    # 索引里单条 description 最多保留多少个字符，超出截断。完整描述仍在 SKILL.md 里
    description_max_chars: int = 200


def build_index(skills: Sequence[Skill], options: IndexOptions) -> SkillIndex:
    """为一组已加载的 skill 生成索引。skills 里不应包含被覆盖或校验失败的 skill。"""
    candidates = (
        (IndexMode.FULL, _full_text(skills, options.description_max_chars)),
        (IndexMode.COMPACT, _compact_text(skills)),
    )
    for mode, text in candidates:
        tokens = estimate_tokens(text)
        if tokens <= options.token_budget:
            per_skill = {skill.name: _entry_tokens(skill, mode, options.description_max_chars) for skill in skills}
            return SkillIndex(
                mode=mode,
                text=text,
                tokens=tokens,
                budget=options.token_budget,
                skill_count=len(skills),
                per_skill=per_skill,
            )

    return SkillIndex(
        mode=IndexMode.RETRIEVAL,
        text="",
        tokens=0,
        budget=options.token_budget,
        skill_count=len(skills),
        per_skill={skill.name: 0 for skill in skills},
    )


def _wrap(body: str) -> str:
    return f"<skills>\n{body}\n</skills>" if body else ""


def _full_text(skills: Sequence[Skill], description_max_chars: int) -> str:
    return _wrap("\n".join(_entry(skill, description_max_chars) for skill in skills))


def _compact_text(skills: Sequence[Skill]) -> str:
    by_level: dict[SkillLevel, list[str]] = defaultdict(list)
    for skill in skills:
        by_level[skill.level].append(skill.name)
    # 级别按优先级排列，和加载时的取舍顺序一致
    lines = [
        f"- {LEVEL_LABELS[level]}: " + ", ".join(by_level[level])
        for level in sorted(by_level, key=LEVEL_PRIORITY.__getitem__)
    ]
    return _wrap("\n".join(lines))


def _entry(skill: Skill, description_max_chars: int) -> str:
    description = skill.description
    if len(description) > description_max_chars:
        description = description[:description_max_chars].rstrip() + "…"
    return f"- {skill.name}: {description}"


def _entry_tokens(skill: Skill, mode: IndexMode, description_max_chars: int) -> int:
    """这个 skill 在索引里自己那一行占用的 token。"""
    if mode is IndexMode.FULL:
        return estimate_tokens(_entry(skill, description_max_chars) + "\n")
    return estimate_tokens(skill.name + ", ")
