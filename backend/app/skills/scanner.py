"""扫描来源目录，找出其中的 SKILL.md。"""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

SKILL_FILE = "SKILL.md"
# 扫描时跳过的目录：隐藏目录，以及依赖和构建产物的目录
IGNORED_DIR_NAMES = {"node_modules", "__pycache__", ".git", ".venv", "venv", "dist", "build"}


@dataclass(frozen=True)
class SkillFile:
    path: Path
    # 文件名大小写不对（例如 skill.md）。macOS 不区分大小写，不单独处理会被静默忽略
    wrong_case: bool = False


def find_skill_files(root: Path) -> list[SkillFile]:
    """递归查找 root 下的 SKILL.md，按路径排序。

    不跟随目录软链接（避免循环），跳过隐藏目录和 IGNORED_DIR_NAMES。
    """
    found: list[SkillFile] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not _is_ignored(Path(dirpath) / name))
        for filename in sorted(filenames):
            if filename == SKILL_FILE:
                found.append(SkillFile(Path(dirpath) / filename))
            elif filename.lower() == SKILL_FILE.lower():
                found.append(SkillFile(Path(dirpath) / filename, wrong_case=True))
    return sorted(found, key=lambda item: item.path.as_posix())


def list_skill_files(skill_dir: Path) -> list[str]:
    """列出 skill 目录下除 SKILL.md 以外的文件，返回相对路径（POSIX 风格）。"""
    names = [path.relative_to(skill_dir).as_posix() for path in _walk_files(skill_dir)]
    return sorted(name for name in names if name != SKILL_FILE)


def _walk_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if not _is_ignored(Path(dirpath) / name)]
        for filename in filenames:
            yield Path(dirpath) / filename


def _is_ignored(path: Path) -> bool:
    return path.name.startswith(".") or path.name in IGNORED_DIR_NAMES or path.is_symlink()
