"""在临时目录里构造 skill 文件，供测试使用。"""

from pathlib import Path

from app.config import SkillSource
from app.skills.models import SkillLevel

BODY = "# 标题\n\n正文\n"


def write_skill(
    root: Path,
    name: str,
    *,
    directory: str | None = None,
    description: str = "",
    frontmatter: str | None = None,
    body: str = BODY,
    files: dict[str, str] | None = None,
    filename: str = "SKILL.md",
    encoding: str = "utf-8",
) -> Path:
    """在 root 下写一个名为 <name> 的 skill 目录，返回这个目录。

    directory 用于把 skill 放到更深的分类目录里，最后一级目录默认就是 name
    （规则要求 `name` 与所在目录名一致）。frontmatter 优先于 description。
    """
    skill_dir = root / (directory or name)
    skill_dir.mkdir(parents=True, exist_ok=True)
    if frontmatter is None:
        frontmatter = f"---\nname: {name}\ndescription: {description or f'示例描述，说明什么时候使用 {name}。'}\n---\n"
    (skill_dir / filename).write_text(frontmatter + body, encoding=encoding)
    for relative, content in (files or {}).items():
        target = skill_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return skill_dir


def write_level_skill(root: Path, level: SkillLevel, name: str, **kwargs) -> Path:
    """按默认布局写一个 skill：root/<级别>/<name>/SKILL.md。"""
    return write_skill(root / level.value, name, **kwargs)


def sources(root: Path) -> list[SkillSource]:
    """按默认布局把 root 下的三个级别目录声明为来源，顺序与默认配置一致。"""
    return [SkillSource(level=level, path=str(root / level.value)) for level in SkillLevel]
