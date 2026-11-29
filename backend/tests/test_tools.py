import json
from pathlib import Path

import pytest

from app.agent.tools import SEARCH_LIMIT, TOOL_DEFINITIONS, ToolError, ToolKit
from app.skills.index import IndexOptions, build_index
from app.skills.models import Skill, SkillLevel, SkillSnapshot, SkillStatus
from tests.skill_fixtures import write_level_skill


def make_skill(root: Path, name: str, description: str = "描述", body: str = "正文\n", files=None, status=SkillStatus.READY) -> Skill:
    write_level_skill(root, SkillLevel.TEAM, name, description=description, body=body, files=files)
    skill_dir = root / SkillLevel.TEAM.value / name
    return Skill(
        name=name,
        description=description,
        level=SkillLevel.TEAM,
        source_dir=str(skill_dir),
        path=str(skill_dir / "SKILL.md"),
        body=body,
        files=sorted((files or {}).keys()),
        status=status,
    )


def kit_of(*skills: Skill) -> ToolKit:
    ready = [skill for skill in skills if skill.status is SkillStatus.READY]
    return ToolKit(SkillSnapshot(skills=ready, index=build_index(ready, IndexOptions())))


# ---------- 工具定义 ----------


def test_definitions_follow_the_function_calling_format():
    for definition in TOOL_DEFINITIONS:
        assert definition["type"] == "function"
        function = definition["function"]
        assert function["name"].replace("_", "").isalnum()
        assert function["description"]
        assert function["parameters"]["type"] == "object"
        for required in function["parameters"]["required"]:
            assert required in function["parameters"]["properties"]


# ---------- load_skill ----------


def test_load_skill_returns_the_body_and_its_files(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "outline", "规划分集大纲时使用", body="# 大纲\n\n步骤……\n", files={"references/style.md": ""}))

    result = kit.execute("load_skill", '{"name": "outline"}')

    assert result.data == {
        "name": "outline",
        "description": "规划分集大纲时使用",
        "level": "team",
        "content": "# 大纲\n\n步骤……\n",
        "files": ["references/style.md"],
    }
    assert (result.skill, result.via, result.path) == ("outline", "load_skill", None)


def test_load_skill_ignores_case_and_surrounding_spaces(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "outline"))

    assert kit.execute("load_skill", '{"name": "  Outline "}').data["name"] == "outline"


def test_only_loaded_skills_can_be_loaded(tmp_path: Path):
    # 被覆盖的和校验失败的 skill 都不在快照的已加载列表里
    ready = make_skill(tmp_path, "review")
    shadowed = make_skill(tmp_path, "old-review", status=SkillStatus.SHADOWED)
    broken = make_skill(tmp_path, "broken", status=SkillStatus.ERROR)

    for name in ("old-review", "broken"):
        with pytest.raises(ToolError, match=f"没有名为「{name}」"):
            kit_of(ready, shadowed, broken).execute("load_skill", json.dumps({"name": name}))


def test_unknown_name_suggests_the_closest_one(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "short-drama-character"), make_skill(tmp_path, "short-drama-script"))

    with pytest.raises(ToolError) as info:
        kit.execute("load_skill", '{"name": "short-drama-charactor"}')

    assert "名字相近的有：short-drama-character" in str(info.value)
    assert "short-drama-script" not in str(info.value)


def test_unknown_name_lists_available_skills_when_nothing_is_close(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "alpha"), make_skill(tmp_path, "beta"))

    with pytest.raises(ToolError, match="可以加载的有：alpha、beta"):
        kit.execute("load_skill", '{"name": "cooking"}')


def snapshot_of(*skills: Skill) -> SkillSnapshot:
    return SkillSnapshot(skills=list(skills), index=build_index(list(skills), IndexOptions()))


def run(kit: ToolKit, name: str, arguments) -> dict:
    return kit.execute(name, json.dumps(arguments, ensure_ascii=False)).data


def test_long_bodies_are_truncated_with_a_note(tmp_path: Path):
    kit = ToolKit(snapshot_of(make_skill(tmp_path, "long", body="长" * 300)), max_result_chars=100)

    data = kit.execute("load_skill", '{"name": "long"}').data

    assert data["content"] == "长" * 100
    assert data["note"] == "内容过长，已截断，只返回了前 100 个字符（全文共 300 个字符）"


# ---------- read_skill_file ----------


def test_read_skill_file_returns_the_file_content(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "outline", files={"references/style.md": "风格指南\n"}))

    result = kit.execute("read_skill_file", '{"name": "outline", "path": "references/style.md"}')

    assert result.data == {"name": "outline", "path": "references/style.md", "content": "风格指南\n"}
    assert (result.skill, result.via, result.path) == ("outline", "read_skill_file", "references/style.md")


@pytest.mark.parametrize(
    ("path", "fragment"),
    [
        ("../other/SKILL.md", "不能包含 .."),
        ("/etc/hosts", "绝对路径"),
        ("..\\..\\README.md", "不能包含 .."),
        (".git/config", "隐藏"),
        ("missing.md", "文件不存在"),
    ],
)
def test_read_skill_file_rejects_unsafe_paths(tmp_path: Path, path: str, fragment: str):
    kit = kit_of(make_skill(tmp_path, "outline"))

    with pytest.raises(ToolError, match=fragment):
        kit.execute("read_skill_file", json.dumps({"name": "outline", "path": path}))


def test_read_skill_file_respects_the_size_limit(tmp_path: Path):
    skill = make_skill(tmp_path, "outline", files={"big.md": "长" * 500})
    kit = ToolKit(snapshot_of(skill), max_file_bytes=100)

    with pytest.raises(ToolError, match="超过了 100 字节的上限"):
        kit.execute("read_skill_file", '{"name": "outline", "path": "big.md"}')


# ---------- search_skills ----------


def test_search_matches_chinese_descriptions(tmp_path: Path):
    kit = kit_of(
        make_skill(tmp_path, "hook", "设计短剧的开场钩子和集尾留钩"),
        make_skill(tmp_path, "outline", "规划短剧的分集大纲"),
    )

    assert [m["name"] for m in run(kit, "search_skills", {"query": "钩子"})["matches"]] == ["hook"]
    assert [m["name"] for m in run(kit, "search_skills", {"query": "大纲"})["matches"]] == ["outline"]


def test_search_matches_english_names_and_prefers_them(tmp_path: Path):
    kit = kit_of(
        make_skill(tmp_path, "code-review", "检查代码里的问题"),
        make_skill(tmp_path, "deploy", "发布流程里也会检查代码"),
    )

    assert [m["name"] for m in run(kit, "search_skills", {"query": "review"})["matches"]] == ["code-review"]
    assert run(kit, "search_skills", {"query": "code review"})["matches"][0]["name"] == "code-review"


def test_search_returns_descriptions_and_levels(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "outline", "规划分集大纲"))

    assert run(kit, "search_skills", {"query": "大纲"})["matches"] == [
        {"name": "outline", "description": "规划分集大纲", "level": "team"}
    ]


def test_search_is_limited_and_reports_when_nothing_matches(tmp_path: Path):
    kit = kit_of(*(make_skill(tmp_path, f"skill-{i:02d}", f"第 {i} 个短剧 skill") for i in range(15)))

    assert len(run(kit, "search_skills", {"query": "短剧"})["matches"]) == SEARCH_LIMIT
    assert run(kit, "search_skills", {"query": "食谱"}) == {"matches": [], "note": "没有找到相关的 skill"}


def test_search_rejects_empty_queries(tmp_path: Path):
    kit = kit_of(make_skill(tmp_path, "outline"))

    with pytest.raises(ToolError, match="query 里没有可以检索的内容"):
        kit.execute("search_skills", '{"query": "，。"}')


# ---------- 参数检查 ----------


@pytest.mark.parametrize(
    ("name", "arguments", "fragment"),
    [
        ("load_skill", "{name: ", "不是合法的 JSON"),
        ("load_skill", "[1, 2]", "必须是一个 JSON 对象"),
        ("load_skill", "{}", "缺少必要的参数：name"),
        ("load_skill", '{"name": "a", "file": "x"}', "不认识这些参数：file"),
        ("read_skill_file", '{"name": "a"}', "缺少必要的参数：path"),
        ("load_skill", '{"name": 123}', "参数 name 必须是非空的字符串"),
        ("load_skill", '{"name": "  "}', "参数 name 必须是非空的字符串"),
        ("run_shell", "{}", "没有名为 run_shell 的工具"),
    ],
)
def test_bad_calls_are_reported_as_tool_errors(tmp_path: Path, name: str, arguments: str, fragment: str):
    kit = kit_of(make_skill(tmp_path, "a"))

    with pytest.raises(ToolError, match=fragment):
        kit.execute(name, arguments)
