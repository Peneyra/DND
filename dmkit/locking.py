"""A small cross-platform file lock.

The DM view, the player view and the command line can all write to one campaign at
the same moment. Rolls take the next roll number and append to the session log;
without a lock, two rolls could grab the same number.
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path


class LockTimeout(RuntimeError):
    pass


@contextmanager
def file_lock(path: Path, timeout: float = 5.0, stale_after: float = 30.0):
    """Hold `path` as a lock file. A lock older than `stale_after` seconds is treated as
    left behind by a crashed process and taken over."""
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - path.stat().st_mtime > stale_after:
                    path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise LockTimeout(f"campaign is busy (lock {path.name}); try again")
            time.sleep(0.02)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
