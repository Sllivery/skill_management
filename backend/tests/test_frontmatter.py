import pytest

from app.skills.frontmatter import (
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    Frontmatter,
    FrontmatterError,
    parse_frontmatter,
    split_frontmatter,
)

VALID = "---\nname: my-skill\ndescription: 做某件事时使用。\n---\n\n# 正文\n\n内容\n"


def parse(content: str, directory_name: str = "my-skill") -> tuple[Frontmatter, str]:
    return parse_frontmatter(content, directory_name=directory_name)


def test_valid_frontmatter():
    assert parse(VALID) == (Frontmatter(name="my-skill", description="做某件事时使用。"), "# 正文\n\n内容")


def test_extra_fields_are_ignored():
    content = "---\nname: my-skill\ndescription: 描述\nmetadata:\n  author: 团队\n  version: \"1.0\"\n---\n正文\n"
    assert parse(content)[0] == Frontmatter(name="my-skill", description="描述")


def test_horizontal_rules_in_the_body_are_kept():
    content = "---\nname: my-skill\ndescription: 描述\n---\n\n第一段\n\n---\n\n第二段\n"
    assert parse(content)[1] == "第一段\n\n---\n\n第二段"


def test_crlf_line_endings():
    content = "---\r\nname: my-skill\r\ndescription: 描述\r\n---\r\n\r\n正文\r\n"
    assert parse(content) == (Frontmatter(name="my-skill", description="描述"), "正文")


def test_utf8_bom_is_tolerated():
    assert parse("\ufeff" + VALID)[0].name == "my-skill"


def test_description_is_stripped():
    assert parse("---\nname: my-skill\ndescription:   描述   \n---\n")[0].description == "描述"


def test_limits_are_inclusive():
    name = "a" * MAX_NAME_LENGTH
    description = "长" * MAX_DESCRIPTION_LENGTH
    frontmatter, _ = parse(f"---\nname: {name}\ndescription: {description}\n---\n", directory_name=name)
    assert frontmatter.description == description


@pytest.mark.parametrize(
    ("content", "fragment"),
    [
        ("", "文件开头缺少 `---`"),
        ("# 没有 frontmatter\n", "文件开头缺少 `---`"),
        ("---\nname: my-skill\n", "frontmatter 没有闭合"),
        ("---\n---\n", "frontmatter 是空的"),
        ("---\n- name: my-skill\n---\n", "必须是键值对形式"),
        ("---\nname: my-skill\ndescription: 值: 里有冒号加空格\n---\n", "冒号加空格"),
        # 字段名后面漏了冒号时，PyYAML 把两行当成一个值，在第二行的冒号处报错
        ("---\nname my-skill\ndescription: 描述\n---\n", "字段名后面缺少冒号"),
        ("---\ndescription: 只有描述\n---\n", "缺少必填字段 `name`"),
        ("---\nname:\ndescription: 描述\n---\n", "`name` 不能为空"),
        ("---\nname: 123\ndescription: 描述\n---\n", "`name` 必须是字符串"),
        ("---\nname: My_Skill\ndescription: 描述\n---\n", "`name` 不合法"),
        ("---\nname: -bad\ndescription: 描述\n---\n", "`name` 不合法"),
        ("---\nname: bad-\ndescription: 描述\n---\n", "`name` 不合法"),
        ("---\nname: a--b\ndescription: 描述\n---\n", "`name` 不合法"),
        ("---\nname: " + "a" * (MAX_NAME_LENGTH + 1) + "\ndescription: 描述\n---\n", "`name` 不合法"),
        ("---\nname: other-name\ndescription: 描述\n---\n", "`name`（other-name）与所在目录名（my-skill）不一致"),
        ("---\nname: my-skill\n---\n", "缺少必填字段 `description`"),
        ("---\nname: my-skill\ndescription:    \n---\n", "`description` 不能为空"),
        ("---\nname: my-skill\ndescription: 42\n---\n", "`description` 必须是字符串"),
        ("---\nname: my-skill\ndescription: " + "长" * (MAX_DESCRIPTION_LENGTH + 1) + "\n---\n", "`description` 超过"),
    ],
)
def test_invalid_frontmatter_reports_the_reason(content: str, fragment: str):
    with pytest.raises(FrontmatterError) as info:
        parse(content)
    assert fragment in str(info.value)


def test_yaml_error_includes_line_and_column():
    content = "---\nname: my-skill\ndescription: 值: 里有冒号加空格\n---\n"
    with pytest.raises(FrontmatterError) as info:
        parse(content)
    # 行号是文件里的行号：第一行是 ---，description 在第三行
    assert "第 3 行" in str(info.value)
    assert "YAML 解析失败" in str(info.value)


def test_split_frontmatter_returns_raw_parts():
    yaml_text, body = split_frontmatter("---\nname: x\n---\n\n正文")
    assert yaml_text == "name: x\n"
    assert body == "\n正文"
