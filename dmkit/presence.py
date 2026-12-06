"""Which player screens are open right now.

Each player view touches campaigns/<id>/.presence/<character> every few seconds. The DM
view lists characters seen in the last 20 seconds. The folder is ignored by git.
"""
from __future__ import annotations

import re
import time

from .data import Repo

FRESH_SECONDS = 20


def _dir(repo: Repo, cid: str):
    return repo.paths.campaign(cid) / ".presence"


def touch(repo: Repo, cid: str, who: str) -> None:
    d = _dir(repo, cid)
    d.mkdir(exist_ok=True)
    (d / re.sub(r"[^a-z0-9-]+", "-", who.lower())).write_text(who, encoding="utf-8")


def who_is_here(repo: Repo, cid: str) -> list[str]:
    d = _dir(repo, cid)
    if not d.exists():
        return []
    now = time.time()
    return sorted(p.read_text(encoding="utf-8") for p in d.iterdir() if now - p.stat().st_mtime < FRESH_SECONDS)
