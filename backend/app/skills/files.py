"""读取 skill 目录下的文件，带路径检查。

agent 只能通过这里读取 skill 引用的文件，所以路径必须严格限制在 skill 目录之内。
"""

import re
from pathlib import Path

from app.skills.models import Skill

# Windows 的盘符，例如 C:\
_DRIVE_LETTER = re.compile(r"^[A-Za-z]:")


class SkillFileError(ValueError):
    """文件读不了。message 是给模型看的说明，模型可以据此改用别的路径。"""


def read_skill_file(skill: Skill, path: str, *, max_bytes: int) -> str:
    """读取 skill 目录下的一个文本文件，返回它的内容。

    依次做这些检查，任何一步不通过都抛 SkillFileError：
      1. path 是非空字符串，不含空字符
      2. 不是绝对路径（/ 或 \\ 开头，或者带盘符）
      3. 按 / 和 \\ 切开后，没有 .. 段、没有空段、没有以 . 开头的段（隐藏文件和目录）
      4. 解析软链接之后仍在 skill 目录内
      5. 是已存在的普通文件，大小不超过上限，内容是不含空字符的 UTF-8 文本
    """
    if not path or not path.strip():
        raise SkillFileError("path 不能为空")
    if "\0" in path:
        raise SkillFileError("path 不能包含空字符")
    if path.startswith(("/", "\\")) or _DRIVE_LETTER.match(path):
        raise SkillFileError("path 必须是相对 skill 目录的路径，不能是绝对路径")

    segments = re.split(r"[\\/]", path)
    if ".." in segments:
        raise SkillFileError("path 不能包含 ..")
    if "" in segments:
        raise SkillFileError("path 的格式不对，不能有空的路径段或以分隔符结尾")
    if any(segment.startswith(".") for segment in segments):
        raise SkillFileError("不能读取隐藏的文件或目录")

    # resolve() 会展开路径里所有的软链接，所以软链接指向目录外的情况在这里被拦下
    base = Path(skill.source_dir).resolve()
    target = (base / path).resolve()
    if not target.is_relative_to(base):
        raise SkillFileError("path 越过了 skill 目录")

    if not target.exists():
        available = "、".join(skill.files) or "（这个 skill 没有其它文件）"
        raise SkillFileError(f"文件不存在：{path}。这个 skill 里可以读取的文件有：{available}")
    if not target.is_file():
        raise SkillFileError(f"{path} 不是文件")

    size = target.stat().st_size
    if size > max_bytes:
        raise SkillFileError(f"{path} 有 {size} 字节，超过了 {max_bytes} 字节的上限")

    try:
        data = target.read_bytes()
    except OSError as exc:
        raise SkillFileError(f"无法读取 {path}：{exc.strerror or exc}") from exc
    if b"\0" in data:
        raise SkillFileError(f"{path} 不是文本文件")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SkillFileError(f"{path} 不是 UTF-8 编码的文本文件") from exc
