import asyncio
from pathlib import Path

from app.config import PROJECT_ROOT, SkillSource
from app.skills.index import IndexOptions
from app.skills.models import IndexMode, Skill, SkillLevel, SkillStatus
from app.skills.registry import SkillRegistry, load_snapshot
from app.skills.tokens import estimate_tokens
from tests.skill_fixtures import BODY, sources, write_level_skill, write_skill


def load(root: Path, skill_sources: list[SkillSource] | None = None):
    return load_snapshot(skill_sources or sources(root), root)


def only(snapshot, attribute: str) -> Skill:
    """取出某个列表里唯一的元素。"""
    [skill] = getattr(snapshot, attribute)
    return skill


def error_named(snapshot, name: str) -> Skill:
    return next(skill for skill in snapshot.errors if skill.name == name)


def test_higher_level_wins_over_lower(tmp_path: Path):
    for level in SkillLevel:
        write_level_skill(tmp_path, level, "review", body=f"{level.value} 的正文\n")

    snapshot = load(tmp_path)

    winner = only(snapshot, "skills")
    assert winner.level is SkillLevel.COMPANY
    assert winner.body == "company 的正文"
    assert winner.overrides == [SkillLevel.TEAM, SkillLevel.PERSONAL]
    assert {loser.level for loser in snapshot.shadowed} == {SkillLevel.TEAM, SkillLevel.PERSONAL}
    assert all(loser.status is SkillStatus.SHADOWED for loser in snapshot.shadowed)
    assert all(loser.overridden_by is SkillLevel.COMPANY for loser in snapshot.shadowed)
    assert snapshot.errors == []
    assert snapshot.warnings == []
    assert snapshot.total == 3


def test_team_wins_when_company_has_no_skill_of_that_name(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.TEAM, "outline")
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "outline")

    snapshot = load(tmp_path)

    winner = only(snapshot, "skills")
    assert winner.level is SkillLevel.TEAM
    assert winner.overrides == [SkillLevel.PERSONAL]
    assert only(snapshot, "shadowed").overridden_by is SkillLevel.TEAM


def test_same_level_keeps_the_first_configured_source_and_warns(tmp_path: Path):
    write_skill(tmp_path / "team-a", "review")
    write_skill(tmp_path / "team-b", "review")
    skill_sources = [
        SkillSource(level=SkillLevel.TEAM, path=str(tmp_path / "team-b")),
        SkillSource(level=SkillLevel.TEAM, path=str(tmp_path / "team-a")),
    ]

    snapshot = load(tmp_path, skill_sources)

    assert only(snapshot, "skills").source_dir == str((tmp_path / "team-b" / "review").resolve())
    assert only(snapshot, "shadowed").source_dir == str((tmp_path / "team-a" / "review").resolve())
    [warning] = snapshot.warnings
    assert "同一级别" in warning
    assert "team-b" in warning and "team-a" in warning


def test_invalid_skill_is_reported_without_blocking_others(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "good")
    write_level_skill(tmp_path, SkillLevel.COMPANY, "bad", frontmatter="---\nname: bad\n---\n正文\n")

    snapshot = load(tmp_path)

    assert [skill.name for skill in snapshot.skills] == ["good"]
    error = error_named(snapshot, "bad")
    assert error.status is SkillStatus.ERROR
    assert error.path.endswith("bad/SKILL.md")
    assert "缺少必填字段 `description`" in error.error


def test_wrong_case_file_name_is_reported(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "lower", filename="skill.md")

    error = error_named(load(tmp_path), "lower")

    assert "文件名必须是 `SKILL.md`" in error.error


def test_non_utf8_file_is_reported(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "binary", encoding="utf-16")

    error = error_named(load(tmp_path), "binary")

    assert error.error == "文件不是 UTF-8 编码"


def test_missing_source_directories_are_reported_without_stopping(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.TEAM, "only-team")

    snapshot = load(tmp_path)

    assert [skill.name for skill in snapshot.skills] == ["only-team"]
    assert sorted(error.name for error in snapshot.errors) == ["company", "personal"]
    assert all("来源目录不存在" in error.error for error in snapshot.errors)


def test_relative_source_paths_are_resolved_against_the_project_root(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.TEAM, "relative")

    snapshot = load_snapshot([SkillSource(level=SkillLevel.TEAM, path="team")], tmp_path)

    assert snapshot.skills[0].source_dir == str((tmp_path / "team" / "relative").resolve())


def test_body_and_referenced_files_are_loaded(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.TEAM, "script", files={"references/format.md": "", "templates/t.md": ""})

    [skill] = load(tmp_path).skills

    # 正文首尾的空行会被去掉
    assert skill.body == BODY.strip()
    assert skill.files == ["references/format.md", "templates/t.md"]
    assert skill.mtime is not None


def test_lists_are_sorted_by_name(tmp_path: Path):
    for name in ("c", "a", "b"):
        write_level_skill(tmp_path, SkillLevel.TEAM, name)
    for name in ("z", "x"):
        write_level_skill(tmp_path, SkillLevel.TEAM, name)
        write_level_skill(tmp_path, SkillLevel.PERSONAL, name)

    snapshot = load(tmp_path)

    assert [skill.name for skill in snapshot.skills] == ["a", "b", "c", "x", "z"]
    assert [skill.name for skill in snapshot.shadowed] == ["x", "z"]


def test_registry_load_replaces_the_snapshot(tmp_path: Path):
    registry = SkillRegistry(sources(tmp_path), PROJECT_ROOT)
    assert registry.current.total == 0

    asyncio.run(registry.load())
    assert registry.current.skills == []

    write_level_skill(tmp_path, SkillLevel.PERSONAL, "later")
    asyncio.run(registry.load())
    assert [skill.name for skill in registry.current.skills] == ["later"]


def test_index_and_token_counts_are_built_from_loaded_skills(tmp_path: Path):
    write_level_skill(tmp_path, SkillLevel.COMPANY, "review")
    write_level_skill(tmp_path, SkillLevel.TEAM, "review")
    write_level_skill(tmp_path, SkillLevel.PERSONAL, "broken", frontmatter="---\nname: broken\n---\n")

    snapshot = load(tmp_path)

    assert snapshot.index.mode is IndexMode.FULL
    assert snapshot.index.skill_count == 1
    assert snapshot.index.text == "<skills>\n- review: 示例描述，说明什么时候使用 review。\n</skills>"
    assert snapshot.index.tokens == estimate_tokens(snapshot.index.text)
    winner = only(snapshot, "skills")
    assert winner.index_tokens == snapshot.index.per_skill["review"]
    assert winner.body_tokens == estimate_tokens(winner.body) > 0
    loser = only(snapshot, "shadowed")
    assert loser.index_tokens == 0
    assert loser.body_tokens > 0
    assert error_named(snapshot, "broken").body_tokens == 0


def test_index_budget_is_configurable(tmp_path: Path):
    for name in ("a", "b", "c"):
        write_level_skill(tmp_path, SkillLevel.TEAM, name, description="这是一个为了把全量索引撑大一些而写的比较长的描述。")
    full = load(tmp_path).index
    # 预算刚好等于精简索引的长度：全量放不下，精简刚好放得下
    compact_tokens = load_snapshot(sources(tmp_path), tmp_path, IndexOptions(token_budget=full.tokens - 1)).index.tokens

    roomy = full
    tight = load_snapshot(sources(tmp_path), tmp_path, IndexOptions(token_budget=compact_tokens)).index
    cramped = load_snapshot(sources(tmp_path), tmp_path, IndexOptions(token_budget=compact_tokens - 1)).index

    assert roomy.mode is IndexMode.FULL
    assert tight.mode is IndexMode.COMPACT
    assert tight.budget == compact_tokens
    assert tight.tokens == compact_tokens
    assert cramped.mode is IndexMode.RETRIEVAL
