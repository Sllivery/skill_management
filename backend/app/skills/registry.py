"""Skill 注册表：扫描来源目录、解析校验、处理同名冲突，产出一份快照。"""

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from app.config import SkillSource
from app.schemas import SkillChanges
from app.skills.frontmatter import FrontmatterError, parse_frontmatter
from app.skills.index import IndexOptions, build_index
from app.skills.models import (
    LEVEL_PRIORITY,
    MODE_LABELS,
    Skill,
    SkillLevel,
    SkillSnapshot,
    SkillStatus,
)
from app.skills.scanner import SKILL_FILE, find_skill_files, list_skill_files
from app.skills.tokens import estimate_tokens

logger = logging.getLogger(__name__)


def load_snapshot(
    sources: Sequence[SkillSource],
    project_root: Path,
    index_options: IndexOptions = IndexOptions(),
) -> SkillSnapshot:
    """扫描所有来源目录并处理冲突。这是同步函数，在事件循环里请用 SkillRegistry.load。"""
    started = time.perf_counter()
    candidates: list[Skill] = []
    errors: list[Skill] = []

    for source in sources:
        root = _resolve(source.path, project_root)
        if not root.is_dir():
            logger.warning("Skill 来源目录不存在：%s（%s）", source.path, source.level.value)
            errors.append(
                Skill(
                    name=root.name,
                    level=source.level,
                    source_dir=str(root),
                    path=str(root),
                    status=SkillStatus.ERROR,
                    error=f"来源目录不存在：{source.path}",
                )
            )
            continue
        for skill_file in find_skill_files(root):
            skill = _load_skill(skill_file.path, skill_file.wrong_case, source.level)
            (errors if skill.status is SkillStatus.ERROR else candidates).append(skill)

    skills, shadowed, warnings = _resolve_conflicts(candidates)

    # 正文占用对所有解析成功的 skill 都统计；索引占用只属于被注入的那部分
    for skill in (*skills, *shadowed):
        skill.body_tokens = estimate_tokens(skill.body)
    index = build_index(skills, index_options)
    for skill in skills:
        skill.index_tokens = index.per_skill.get(skill.name, 0)

    snapshot = SkillSnapshot(
        skills=skills,
        shadowed=shadowed,
        errors=sorted(errors, key=lambda skill: skill.path),
        warnings=warnings,
        index=index,
        loaded_at=datetime.now(),
    )
    logger.info(
        "Skill 扫描完成：已加载 %d 个，被覆盖 %d 个，加载失败 %d 个，耗时 %.0f 毫秒",
        len(snapshot.skills),
        len(snapshot.shadowed),
        len(snapshot.errors),
        (time.perf_counter() - started) * 1000,
    )
    logger.info(
        "Skill 索引：%s模式，共 %d 个 skill，约 %d tokens（预算 %d）",
        MODE_LABELS[index.mode],
        index.skill_count,
        index.tokens,
        index.budget,
    )
    return snapshot


def _resolve(path: str, project_root: Path) -> Path:
    return Path(path).resolve() if Path(path).is_absolute() else (project_root / path).resolve()


def _load_skill(path: Path, wrong_case: bool, level: SkillLevel) -> Skill:
    """读取并校验一个 SKILL.md。不合格时返回一条 status 为 error 的记录，不抛异常。"""
    skill_dir = path.parent
    location = {"level": level, "source_dir": str(skill_dir), "path": str(path)}
    try:
        if wrong_case:
            raise FrontmatterError(f"文件名必须是 `{SKILL_FILE}`（区分大小写），现在是 `{path.name}`")
        frontmatter, body = parse_frontmatter(path.read_text(encoding="utf-8"), directory_name=skill_dir.name)
    except FrontmatterError as exc:
        logger.warning("Skill 加载失败：%s，%s", path, exc)
        return Skill(name=skill_dir.name, status=SkillStatus.ERROR, error=str(exc), **location)
    except UnicodeDecodeError:
        logger.warning("Skill 加载失败：%s，文件不是 UTF-8 编码", path)
        return Skill(name=skill_dir.name, status=SkillStatus.ERROR, error="文件不是 UTF-8 编码", **location)
    except OSError as exc:
        logger.warning("Skill 加载失败：%s，%s", path, exc)
        return Skill(name=skill_dir.name, status=SkillStatus.ERROR, error=f"无法读取文件：{exc}", **location)

    return Skill(
        name=frontmatter.name,
        description=frontmatter.description,
        body=body,
        files=list_skill_files(skill_dir),
        mtime=path.stat().st_mtime,
        **location,
    )


def _resolve_conflicts(candidates: list[Skill]) -> tuple[list[Skill], list[Skill], list[str]]:
    """同名的 skill 只保留优先级最高的那个，其余标记为被覆盖。

    优先级：公司级 > 团队级 > 个人级。同一级别内按来源目录的配置顺序，靠前的胜出并给出告警。
    """
    by_name: dict[str, list[Skill]] = defaultdict(list)
    for skill in candidates:
        by_name[skill.name].append(skill)

    ready: list[Skill] = []
    shadowed: list[Skill] = []
    warnings: list[str] = []
    for name, group in by_name.items():
        # sorted 是稳定的，同一级别内保持候选列表原有的先后顺序
        ranked = sorted(group, key=lambda skill: LEVEL_PRIORITY[skill.level])
        winner, losers = ranked[0], ranked[1:]
        winner.overrides = sorted({loser.level for loser in losers}, key=LEVEL_PRIORITY.__getitem__)
        ready.append(winner)
        for loser in losers:
            loser.status = SkillStatus.SHADOWED
            loser.overridden_by = winner.level
            shadowed.append(loser)
            if loser.level == winner.level:
                warnings.append(
                    f"同一级别下存在同名的 skill `{name}`：已加载 {winner.source_dir}，"
                    f"{loser.source_dir} 被覆盖"
                )
    return sorted(ready, key=lambda skill: skill.name), sorted(shadowed, key=lambda skill: skill.name), warnings


def diff_snapshots(previous: SkillSnapshot, current: SkillSnapshot) -> SkillChanges:
    """比较两次扫描的结果，按 skill 目录找出新增、移除和有变化的 skill。"""
    def keyed(snapshot: SkillSnapshot) -> dict[str, Skill]:
        # 校验失败的记录可能来自同一个目录（例如文件名大小写不对时），以最后一次为准
        return {skill.source_dir: skill for skill in (*snapshot.skills, *snapshot.shadowed, *snapshot.errors)}

    before, after = keyed(previous), keyed(current)
    changes = SkillChanges(added=[], removed=[], updated=[])
    for path, skill in after.items():
        if path not in before:
            changes.added.append(skill.name)
        elif _signature(before[path]) != _signature(skill):
            changes.updated.append(skill.name)
    for path, skill in before.items():
        if path not in after:
            changes.removed.append(skill.name)
    return changes


def _signature(skill: Skill) -> tuple:
    """用来判断一个 skill 有没有变化的特征。"""
    return (skill.status, skill.description, skill.body, skill.error, tuple(skill.files), skill.overrides)


class SkillRegistry:
    """持有当前快照。每次 load 整体替换快照，读取方不会看到扫描到一半的状态。"""

    def __init__(
        self,
        sources: Sequence[SkillSource],
        project_root: Path,
        index_options: IndexOptions = IndexOptions(),
    ) -> None:
        self._sources = tuple(sources)
        self._project_root = project_root
        self._index_options = index_options
        self._snapshot = SkillSnapshot()

    @property
    def current(self) -> SkillSnapshot:
        return self._snapshot

    async def load(self) -> SkillSnapshot:
        """重新扫描并替换当前快照。目录读取在线程池里执行，不阻塞事件循环。"""
        snapshot = await asyncio.to_thread(load_snapshot, self._sources, self._project_root, self._index_options)
        self._snapshot = snapshot
        return snapshot
