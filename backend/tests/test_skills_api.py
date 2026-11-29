from pathlib import Path

from starlette.testclient import TestClient

from app.config import DEFAULT_SKILL_SOURCES, SkillSource
from app.skills.models import SkillLevel
from tests.app_helpers import make_test_client
from tests.fakes import make_settings
from tests.skill_fixtures import sources, write_level_skill, write_skill

SKILL_FIELDS = {
    "name",
    "description",
    "level",
    "source_dir",
    "status",
    "overridden_by",
    "overrides",
    "files",
    "error",
    "index_tokens",
    "body_tokens",
}


def client_for(root: Path, skill_sources: list[SkillSource] | None = None) -> TestClient:
    return make_test_client(make_settings(skill_sources=skill_sources or sources(root)))


def test_lists_skills_grouped_by_status(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "review")
    write_level_skill(tmp_path, SkillLevel.TEAM, "review")
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "broken", frontmatter="---\nname: broken\n---\n")

    with client_for(tmp_path) as client:
        response = client.get("/api/skills")

    assert response.status_code == 200
    body = response.json()
    assert body["summary"] == {"ready": 1, "shadowed": 1, "error": 1}
    assert body["warnings"] == []
    assert [(skill["name"], skill["status"]) for skill in body["skills"]] == [
        ("review", "ready"),
        ("review", "shadowed"),
        ("broken", "error"),
    ]


def test_skill_records_match_the_contract(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "review")
    write_level_skill(tmp_path, SkillLevel.TEAM, "review")
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "broken", frontmatter="---\nname: broken\n---\n")

    with client_for(tmp_path) as client:
        body = client.get("/api/skills").json()

    assert set(body) == {"loaded_at", "summary", "warnings", "index", "skills"}
    assert body["index"] == {"mode": "full", "tokens": body["index"]["tokens"], "budget": 8000, "skill_count": 1}
    assert body["index"]["tokens"] > 0
    winner, loser, broken = body["skills"]
    assert set(winner) == SKILL_FIELDS
    assert winner["overridden_by"] is None
    assert winner["overrides"] == ["team"]
    assert winner["error"] is None
    assert loser["level"] == "team"
    assert loser["overridden_by"] == "company"
    assert loser["overrides"] == []
    assert broken["description"] is None
    assert "缺少必填字段 `description`" in broken["error"]


def test_token_counts_are_reported_per_skill(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "review", description="审查代码时使用")
    write_level_skill(tmp_path, SkillLevel.TEAM, "review")
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "broken", frontmatter="---\nname: broken\n---\n")

    with client_for(tmp_path) as client:
        body = client.get("/api/skills").json()

    winner, loser, broken = body["skills"]
    # 只有被注入索引的 skill 才有索引占用；解析成功的 skill 都有正文占用
    assert winner["index_tokens"] > 0
    assert winner["body_tokens"] > 0
    assert loser["index_tokens"] == 0
    assert loser["body_tokens"] > 0
    assert broken["index_tokens"] == 0
    assert broken["body_tokens"] == 0


def test_index_reports_how_many_skills_were_injected(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "review")
    write_level_skill(tmp_path, SkillLevel.TEAM, "outline")

    with client_for(tmp_path) as client:
        body = client.get("/api/skills").json()

    # 被覆盖的和失败的都不计入
    assert body["index"]["skill_count"] == 2
    assert body["index"]["mode"] == "full"


def test_same_level_conflict_is_surfaced_as_a_warning(tmp_path: Path):
    write_skill(tmp_path / "team-a", "review")
    write_skill(tmp_path / "team-b", "review")
    skill_sources = [
        SkillSource(level="team", path=str(tmp_path / "team-a")),
        SkillSource(level="team", path=str(tmp_path / "team-b")),
    ]

    with client_for(tmp_path, skill_sources) as client:
        body = client.get("/api/skills").json()

    assert body["summary"] == {"ready": 1, "shadowed": 1, "error": 0}
    assert len(body["warnings"]) == 1


def test_registry_is_created_at_startup(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "review")

    with client_for(tmp_path) as client:
        registry = client.app.state.skill_registry
        again = client.app.state.skill_registry

    assert registry is again
    assert [skill.name for skill in registry.current.skills] == ["review"]


def test_request_before_startup_returns_500(tmp_path: Path):
    # 不进入 with 块就不会执行启动流程
    client = client_for(tmp_path)

    response = client.get("/api/skills")

    assert response.status_code == 500
    assert "重启后端" in response.json()["detail"]


def test_real_project_skills_load_at_startup():
    # 显式使用默认的来源配置，扫描仓库里真实的 skills/ 目录。
    # 其它测试不指定来源时不会扫描它，见 tests/app_helpers.py
    settings = make_settings(skill_sources=[SkillSource(**source) for source in DEFAULT_SKILL_SOURCES])
    with make_test_client(settings) as client:
        body = client.get("/api/skills").json()

    skills = {(skill["name"], skill["status"]): skill for skill in body["skills"]}
    assert skills[("short-drama-compliance", "ready")]["level"] == "company"
    assert skills[("short-drama-compliance", "shadowed")]["overridden_by"] == "company"
    assert body["summary"]["ready"] >= 1
