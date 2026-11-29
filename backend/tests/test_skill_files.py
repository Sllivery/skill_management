"""路径检查是 agent 读取文件的唯一入口，这里专门验证它。"""

import pytest

from app.skills.files import SkillFileError, read_skill_file
from app.skills.models import Skill, SkillLevel

LIMIT = 1024


def skill_at(root, name="demo", files=None) -> Skill:
    """在 root/name 下写一个 skill 目录，返回对应的 Skill。"""
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    for relative, content in {"SKILL.md": "---\nname: demo\n---\n正文\n", **(files or {})}.items():
        target = skill_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return Skill(
        name=name,
        description="描述",
        level=SkillLevel.TEAM,
        source_dir=str(skill_dir),
        path=str(skill_dir / "SKILL.md"),
        body="正文\n",
        files=sorted(files or {}),
    )


def test_reads_a_referenced_file(tmp_path):
    skill = skill_at(tmp_path, files={"references/style.md": "风格指南\n", "templates/a/b.md": "模板"})

    assert read_skill_file(skill, "references/style.md", max_bytes=LIMIT) == "风格指南\n"
    assert read_skill_file(skill, "templates/a/b.md", max_bytes=LIMIT) == "模板"


def test_reads_skill_md_itself(tmp_path):
    skill = skill_at(tmp_path)

    assert read_skill_file(skill, "SKILL.md", max_bytes=LIMIT).startswith("---\nname: demo")


def test_accepts_a_symlink_that_stays_inside_the_skill(tmp_path):
    skill = skill_at(tmp_path, files={"references/style.md": "风格指南\n"})
    (tmp_path / "demo" / "latest.md").symlink_to(tmp_path / "demo" / "references" / "style.md")

    assert read_skill_file(skill, "latest.md", max_bytes=LIMIT) == "风格指南\n"


@pytest.mark.parametrize(
    ("path", "fragment"),
    [
        ("", "path 不能为空"),
        ("   ", "path 不能为空"),
        ("a\0b", "空字符"),
        ("/etc/hosts", "绝对路径"),
        ("\\etc\\hosts", "绝对路径"),
        ("C:\\Windows\\win.ini", "绝对路径"),
        ("../other/SKILL.md", "不能包含 .."),
        ("references/../../other/SKILL.md", "不能包含 .."),
        ("..\\..\\README.md", "不能包含 .."),
        ("references\\..\\..\\README.md", "不能包含 .."),
        (".git/config", "隐藏"),
        ("references/.hidden.md", "隐藏"),
        ("references//style.md", "格式不对"),
        ("references/style.md/", "格式不对"),
        ("references", "不是文件"),
        ("missing.md", "文件不存在：missing.md"),
        ("references/missing.md", "文件不存在"),
    ],
)
def test_unsafe_or_wrong_paths_are_rejected(tmp_path, path: str, fragment: str):
    skill = skill_at(tmp_path, files={"references/style.md": "风格指南\n", ".hidden.md": "秘密"})

    with pytest.raises(SkillFileError) as info:
        read_skill_file(skill, path, max_bytes=LIMIT)

    assert fragment in str(info.value)


def test_missing_file_message_lists_what_can_be_read(tmp_path):
    skill = skill_at(tmp_path, files={"references/style.md": "风格指南\n", "templates/bio.md": "模板"})

    with pytest.raises(SkillFileError) as info:
        read_skill_file(skill, "references/nope.md", max_bytes=LIMIT)

    assert "references/style.md、templates/bio.md" in str(info.value)


@pytest.mark.parametrize("make_link", ["file", "directory"])
def test_symlinks_pointing_outside_are_rejected(tmp_path, make_link: str):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("密码", encoding="utf-8")
    skill = skill_at(tmp_path)
    link = tmp_path / "demo" / ("leak.md" if make_link == "file" else "leaked")
    target = outside / "secret.md" if make_link == "file" else outside
    link.symlink_to(target, target_is_directory=make_link == "directory")

    with pytest.raises(SkillFileError) as info:
        read_skill_file(skill, "leak.md" if make_link == "file" else "leaked/secret.md", max_bytes=LIMIT)

    assert "越过了 skill 目录" in str(info.value)


def test_a_symlink_chain_outside_is_rejected(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("密码", encoding="utf-8")
    skill = skill_at(tmp_path, files={"references/notes.md": "笔记\n"})
    # 先指向 skill 内部的文件，再由它指向外部
    (tmp_path / "demo" / "references" / "notes.md").unlink()
    (tmp_path / "demo" / "references" / "notes.md").symlink_to(outside / "secret.md")

    with pytest.raises(SkillFileError) as info:
        read_skill_file(skill, "references/notes.md", max_bytes=LIMIT)

    assert "越过了 skill 目录" in str(info.value)


def test_binary_and_non_utf8_files_are_rejected(tmp_path):
    skill_dir = tmp_path / "demo"
    skill_dir.mkdir()
    (skill_dir / "image.bin").write_bytes(b"\x89PNG\x00\x00")
    (skill_dir / "utf16.txt").write_bytes("你好".encode("utf-16"))
    skill = Skill(name="demo", level=SkillLevel.TEAM, source_dir=str(skill_dir), path=str(skill_dir / "SKILL.md"))

    with pytest.raises(SkillFileError, match="不是文本文件"):
        read_skill_file(skill, "image.bin", max_bytes=LIMIT)
    with pytest.raises(SkillFileError, match="不是 UTF-8"):
        read_skill_file(skill, "utf16.txt", max_bytes=LIMIT)


def test_oversized_files_are_rejected(tmp_path):
    skill = skill_at(tmp_path, files={"big.md": "长" * 2000})

    with pytest.raises(SkillFileError, match="超过了 1000 字节的上限"):
        read_skill_file(skill, "big.md", max_bytes=1000)
    assert read_skill_file(skill, "big.md", max_bytes=10000) == "长" * 2000
