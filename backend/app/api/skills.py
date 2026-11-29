"""Skill 接口。"""

from fastapi import APIRouter, Depends, HTTPException, Request

from app.schemas import SkillIndexOut, SkillOut, SkillsResponse, SkillsSummary
from app.skills.models import Skill, SkillSnapshot
from app.skills.registry import SkillRegistry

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


def to_response(snapshot: SkillSnapshot) -> SkillsResponse:
    index = snapshot.index
    return SkillsResponse(
        loaded_at=snapshot.loaded_at,
        summary=SkillsSummary(
            ready=len(snapshot.skills),
            shadowed=len(snapshot.shadowed),
            error=len(snapshot.errors),
        ),
        warnings=snapshot.warnings,
        index=SkillIndexOut(
            mode=index.mode,
            tokens=index.tokens,
            budget=index.budget,
            skill_count=index.skill_count,
        ),
        # 已加载的排在前面，方便前端直接取用
        skills=[to_skill_out(skill) for skill in (*snapshot.skills, *snapshot.shadowed, *snapshot.errors)],
    )


@router.get("/skills")
async def list_skills(registry: SkillRegistry = Depends(get_registry)) -> SkillsResponse:
    return to_response(registry.current)
