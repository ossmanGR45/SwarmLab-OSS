"""Exclusive kernel lock shared by the local server and offline tools."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


@contextmanager
def own_data_directory(root: Path) -> Iterator[None]:
    """Keep a kernel-managed exclusive lock until supervision has stopped."""
    root.mkdir(parents=True, exist_ok=True)
    path = root / "runner.lock"
    if path.is_symlink():
        raise RuntimeError("The local supervisor lock must be a regular file.")
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            if sys.platform == "win32":
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("The data directory already has a supervisor.") from exc
        yield
