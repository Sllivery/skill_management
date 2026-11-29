"""Skill 接口。"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from app.schemas import ReloadSkillsResponse, SkillChanges, SkillIndexOut, SkillOut, SkillsResponse, SkillsSummary
from app.skills.models import Skill, SkillSnapshot
from app.skills.registry import SkillRegistry, diff_snapshots

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def get_registry(request: Request) -> SkillRegistry:
    """注册表在应用启动时创建并挂在 app.state 上。"""
    registry: SkillRegistry | None = getattr(request.app.state, "skill_registry", None)
    if registry is None:
        raise HTTPException(status_code=500, detail="Skill 注册表尚未初始化，请重启后端")
    return registry


def to_skill_out(skill: Skill) -> SkillOut:
    return SkillOut(
        name=skill.name,
        description=skill.description or None,
        level=skill.level,
        source_dir=skill.source_dir,
        status=skill.status,
        overridden_by=skill.overridden_by,
        overrides=skill.overrides,
        files=skill.files,
        error=skill.error,
        index_tokens=skill.index_tokens,
        body_tokens=skill.body_tokens,
    )


def to_response(snapshot: SkillSnapshot, changes: SkillChanges | None = None) -> SkillsResponse:
    index = snapshot.index
    fields = {
        "loaded_at": snapshot.loaded_at,
        "summary": SkillsSummary(
            ready=len(snapshot.skills),
            shadowed=len(snapshot.shadowed),
            error=len(snapshot.errors),
        ),
        "warnings": snapshot.warnings,
        "index": SkillIndexOut(
            mode=index.mode,
            tokens=index.tokens,
            budget=index.budget,
            skill_count=index.skill_count,
        ),
        # 已加载的排在前面，方便前端直接取用
        "skills": [to_skill_out(skill) for skill in (*snapshot.skills, *snapshot.shadowed, *snapshot.errors)],
    }
    return ReloadSkillsResponse(changes=changes, **fields) if changes is not None else SkillsResponse(**fields)


@router.get("/skills")
async def list_skills(registry: SkillRegistry = Depends(get_registry)) -> SkillsResponse:
    return to_response(registry.current)


@router.post("/skills/reload")
async def reload_skills(registry: SkillRegistry = Depends(get_registry)) -> ReloadSkillsResponse:
    """重新扫描所有来源目录。

    正在进行的那一轮对话不受影响，它们用的是开始时取到的快照；之后的对话使用新的快照。
    """
    previous = registry.current
    snapshot = await registry.load()
    changes = diff_snapshots(previous, snapshot)
    logger.info(
        "Skill 重新加载：新增 %d 个，移除 %d 个，修改 %d 个",
        len(changes.added),
        len(changes.removed),
        len(changes.updated),
    )
    return to_response(snapshot, changes)
