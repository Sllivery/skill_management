from pathlib import Path

from app.skills.scanner import find_skill_files, list_skill_files
from tests.skill_fixtures import write_skill


def paths(root: Path) -> list[str]:
    return [item.path.relative_to(root).as_posix() for item in find_skill_files(root)]


def test_finds_skill_files_recursively_in_path_order(tmp_path: Path):
    write_skill(tmp_path, "beta")
    write_skill(tmp_path, "alpha", directory="category/alpha")
    write_skill(tmp_path, "gamma", directory="category/sub/gamma")

    # 按完整路径的字典序排序，保证同一来源下的先后顺序是确定的
    assert paths(tmp_path) == [
        "beta/SKILL.md",
        "category/alpha/SKILL.md",
        "category/sub/gamma/SKILL.md",
    ]


def test_skips_hidden_and_dependency_directories(tmp_path: Path):
    write_skill(tmp_path, "kept")
    for ignored in (".git", ".hidden", "node_modules", "__pycache__", "dist"):
        write_skill(tmp_path, "ignored", directory=f"{ignored}/ignored")

    assert paths(tmp_path) == ["kept/SKILL.md"]


def test_does_not_follow_symlinked_directories(tmp_path: Path):
    outside = tmp_path / "outside"
    root = tmp_path / "root"
    write_skill(outside, "linked")
    write_skill(root, "local")
    (root / "link").symlink_to(outside, target_is_directory=True)

    assert paths(root) == ["local/SKILL.md"]


def test_reports_file_names_with_the_wrong_case(tmp_path: Path):
    write_skill(tmp_path, "lower", filename="skill.md")

    found = find_skill_files(tmp_path)

    assert [item.wrong_case for item in found] == [True]


def test_missing_directory_yields_nothing(tmp_path: Path):
    assert find_skill_files(tmp_path / "missing") == []


def test_list_skill_files_returns_relative_paths_without_skill_md(tmp_path: Path):
    skill_dir = write_skill(
        tmp_path,
        "with-files",
        files={"references/style.md": "", "templates/b.md": "", ".hidden/notes.md": "", "node_modules/x.js": ""},
    )

    assert list_skill_files(skill_dir) == ["references/style.md", "templates/b.md"]


def test_list_skill_files_ignores_symlinked_directories(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("")
    skill_dir = write_skill(tmp_path, "linked")
    (skill_dir / "link").symlink_to(outside, target_is_directory=True)

    assert list_skill_files(skill_dir) == []
