"""Which player screens are open right now, and which character each one is playing.

Each player screen has a seat (a random token kept in its URL, so a refresh keeps it).
While a character's page is open it touches campaigns/<id>/.presence/<character id> every
few seconds with its name and seat. A character touched by another seat in the last
FRESH_SECONDS is taken: the picker doesn't offer it. The folder is ignored by git.
"""
from __future__ import annotations

import json
import re
import secrets
import time

from .data import Repo

FRESH_SECONDS = 30


def _dir(repo: Repo, cid: str):
    return repo.paths.campaign(cid) / ".presence"


def _file(repo: Repo, cid: str, char_id: str):
    return _dir(repo, cid) / re.sub(r"[^a-z0-9-]+", "-", char_id.lower())


def new_seat() -> str:
    return secrets.token_hex(6)


def touch(repo: Repo, cid: str, char_id: str, name: str | None = None, seat: str = "") -> None:
    d = _dir(repo, cid)
    d.mkdir(exist_ok=True)
    _file(repo, cid, char_id).write_text(json.dumps({"name": name or char_id, "seat": seat}), encoding="utf-8")


def release(repo: Repo, cid: str, char_id: str, seat: str) -> None:
    """Let go of a character (Switch character), if this seat holds it."""
    p = _file(repo, cid, char_id)
    if p.exists() and _read(p).get("seat") == seat:
        p.unlink()


def _read(p) -> dict:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"name": str(data), "seat": ""}
    except (ValueError, OSError):
        return {"name": p.read_text(encoding="utf-8", errors="ignore"), "seat": ""}  # older plain-text files


def _fresh(repo: Repo, cid: str) -> dict[str, dict]:
    d = _dir(repo, cid)
    if not d.exists():
        return {}
    now = time.time()
    return {p.name: _read(p) for p in d.iterdir() if now - p.stat().st_mtime < FRESH_SECONDS}


def who_is_here(repo: Repo, cid: str) -> list[str]:
    """Names of characters with a player screen open."""
    return sorted(v.get("name", k) for k, v in _fresh(repo, cid).items())


def taken_by_others(repo: Repo, cid: str, seat: str) -> set[str]:
    """Character ids open on some other screen right now."""
    return {k for k, v in _fresh(repo, cid).items() if v.get("seat") != seat}
