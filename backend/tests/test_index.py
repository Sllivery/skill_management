from app.skills.index import IndexOptions, build_index
from app.skills.models import IndexMode, Skill, SkillIndex, SkillLevel
from app.skills.tokens import estimate_tokens


def skill(name: str, description: str = "描述", level: SkillLevel = SkillLevel.TEAM) -> Skill:
    return Skill(
        name=name,
        description=description,
        level=level,
        source_dir=f"/skills/{level.value}/{name}",
        path=f"/skills/{level.value}/{name}/SKILL.md",
    )


def test_full_mode_lists_every_name_and_description():
    skills = [skill("b-skill", "做 B 时使用"), skill("a-skill", "做 A 时使用")]

    index = build_index(skills, IndexOptions())

    assert index.mode is IndexMode.FULL
    assert index.text == "<skills>\n- b-skill: 做 B 时使用\n- a-skill: 做 A 时使用\n</skills>"
    assert index.tokens == estimate_tokens(index.text)
    assert index.budget == 8000
    assert index.skill_count == 2
    assert set(index.per_skill) == {"a-skill", "b-skill"}
    assert all(tokens > 0 for tokens in index.per_skill.values())


def test_per_skill_tokens_add_up_to_the_total():
    skills = [skill(f"skill-{i}", "描述") for i in range(5)]

    index = build_index(skills, IndexOptions())

    # 总量只比各行之和多出 <skills> 标签和它占用的换行
    assert sum(index.per_skill.values()) <= index.tokens <= sum(index.per_skill.values()) + 12


def test_long_descriptions_are_truncated():
    index = build_index([skill("long", "长" * 250)], IndexOptions(description_max_chars=100))

    line = index.text.splitlines()[1]
    assert line.startswith("- long: ")
    assert line.endswith("…")
    assert line.count("长") == 100


def test_short_descriptions_are_kept_intact():
    index = build_index([skill("short", "短描述")], IndexOptions(description_max_chars=100))

    assert "- short: 短描述" in index.text


def test_compact_mode_lists_only_names_grouped_by_level():
    skills = [
        skill("c", level=SkillLevel.COMPANY),
        skill("t2", level=SkillLevel.TEAM),
        skill("p", level=SkillLevel.PERSONAL),
        skill("t1", level=SkillLevel.TEAM),
    ]
    full = build_index(skills, IndexOptions())

    index = build_index(skills, IndexOptions(token_budget=full.tokens - 1))

    assert index.mode is IndexMode.COMPACT
    # 级别按优先级排列
    assert index.text == "<skills>\n- 公司级: c\n- 团队级: t2, t1\n- 个人级: p\n</skills>"
    assert index.tokens <= full.tokens - 1
    assert index.tokens == estimate_tokens(index.text)
    assert index.skill_count == 4
    assert index.per_skill == {name: estimate_tokens(name + ", ") for name in ("c", "t2", "p", "t1")}


def test_retrieval_mode_when_even_names_do_not_fit():
    skills = [skill("a"), skill("b")]

    index = build_index(skills, IndexOptions(token_budget=0))

    assert index.mode is IndexMode.RETRIEVAL
    assert index.text == ""
    assert index.tokens == 0
    assert index.skill_count == 2
    assert index.per_skill == {"a": 0, "b": 0}


def test_no_skills_gives_an_empty_full_index():
    index = build_index([], IndexOptions())

    assert index == SkillIndex(budget=8000)


def test_budget_is_inclusive():
    skills = [skill(f"skill-{i}", f"第 {i} 个 skill 的描述，写长一些让精简模式明显更短。") for i in range(4)]
    full = build_index(skills, IndexOptions(token_budget=10**6))
    compact = build_index(skills, IndexOptions(token_budget=full.tokens - 1))

    assert full.mode is IndexMode.FULL
    assert compact.mode is IndexMode.COMPACT
    assert compact.tokens < full.tokens
    assert build_index(skills, IndexOptions(token_budget=full.tokens)).mode is IndexMode.FULL
    assert build_index(skills, IndexOptions(token_budget=compact.tokens)).mode is IndexMode.COMPACT
    assert build_index(skills, IndexOptions(token_budget=compact.tokens - 1)).mode is IndexMode.RETRIEVAL


def test_compact_is_not_assumed_to_be_shorter():
    # 只有一两个 skill 时，精简模式带着级别标签，反而比全量更长，会直接落到检索模式
    skills = [skill("x", "短")]

    index = build_index(skills, IndexOptions(token_budget=8))

    assert index.mode is IndexMode.RETRIEVAL


def test_many_skills_fall_back_to_compact_under_the_default_budget():
    description = "这是一个用来把索引撑到预算之外的较长描述，包含人物、场景、冲突和节奏等方面的要求，需要在回答里逐条对照。"
    skills = [skill(f"skill-{i:03d}", f"第 {i} 个 skill。{description}") for i in range(200)]

    index = build_index(skills, IndexOptions())

    assert index.mode is IndexMode.COMPACT
    assert index.tokens <= 8000
    assert len(index.per_skill) == 200
