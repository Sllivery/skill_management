"""Skill 的数据模型。"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class SkillLevel(StrEnum):
    COMPANY = "company"
    TEAM = "team"
    PERSONAL = "personal"


# 数值越小优先级越高。同名 skill 之间用它决定加载哪一个
LEVEL_PRIORITY: dict[SkillLevel, int] = {
    SkillLevel.COMPANY: 0,
    SkillLevel.TEAM: 1,
    SkillLevel.PERSONAL: 2,
}

LEVEL_LABELS: dict[SkillLevel, str] = {
    SkillLevel.COMPANY: "公司级",
    SkillLevel.TEAM: "团队级",
    SkillLevel.PERSONAL: "个人级",
}


class SkillStatus(StrEnum):
    READY = "ready"  # 校验通过，已加载
    SHADOWED = "shadowed"  # 被优先级更高的同名 skill 覆盖
    ERROR = "error"  # 校验失败，未加载


class Skill(BaseModel):
    name: str
    description: str = ""
    level: SkillLevel
    # skill 目录和 SKILL.md 的绝对路径
    source_dir: str
    path: str
    # SKILL.md 里 frontmatter 之后的正文，只在后端使用，不下发前端
    body: str = ""
    # skill 目录下其它文件的相对路径
    files: list[str] = Field(default_factory=list)
    status: SkillStatus = SkillStatus.READY
    overridden_by: SkillLevel | None = None
    overrides: list[SkillLevel] = Field(default_factory=list)
    error: str | None = None
    mtime: float | None = None


class SkillSnapshot(BaseModel):
    """一次扫描得到的全部结果。读取方拿到的是一个不可变的整体，不受后续重新扫描影响。"""

    skills: list[Skill] = Field(default_factory=list)  # status 为 ready
    shadowed: list[Skill] = Field(default_factory=list)
    errors: list[Skill] = Field(default_factory=list)
    # 需要提醒但不影响加载的情况，例如同级目录下有同名 skill
    warnings: list[str] = Field(default_factory=list)
    loaded_at: datetime = Field(default_factory=datetime.now)

    @property
    def total(self) -> int:
        return len(self.skills) + len(self.shadowed) + len(self.errors)
