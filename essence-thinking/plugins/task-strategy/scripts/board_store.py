"""Logical boards share workspace inputs. Only state and derived views move."""
import os
import re
from contextlib import contextmanager


def board_base(root, name="default"):
    if (not isinstance(name, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,39}", name)
            or re.fullmatch("con|prn|aux|nul|com[0-9]|lpt[0-9]", name)):
        raise ValueError("无效看板 ID，使用 1 至 40 位小写英文、数字、连字符或下划线，首位为字母或数字")
    base = root / ".essence"
    if name != "default":
        base = base / "boards" / name
    if base.resolve() != base or (base / "project.json").resolve() != base / "project.json":
        raise ValueError("看板路径越界")
    return base


def list_boards(root):
    default = board_base(root)
    names = ["default"] if (default / "project.json").is_file() else []
    parent = default / "boards"
    if parent.resolve() == parent and parent.is_dir():
        for path in sorted(parent.iterdir()):
            try:
                if path.name != "default" and (board_base(root, path.name) / "project.json").is_file():
                    names.append(path.name)
            except (ValueError, OSError):
                continue
    return names


@contextmanager
def writer(base):
    base.mkdir(parents=True, exist_ok=True)
    file = base / "state.lock"
    if file.resolve() != file:
        raise ValueError("看板锁路径越界")
    with file.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield
