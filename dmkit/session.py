"""Session lifecycle and the append-only event log.

Files per session, in campaigns/<id>/sessions/:
  NNNN.events.jsonl   every roll, ruling, task change, flag and note, in order
  NNNN.md             human summary, started from a template at session end
The campaign's current_session field points at the open session.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from . import dice
from .data import Repo, save_yaml
from .locking import file_lock


class SessionError(RuntimeError):
    pass


class Session:
    def __init__(self, repo: Repo, cid: str):
        self.repo = repo
        self.cid = cid
        self.dir = repo.paths.campaign(cid) / "sessions"
        self.lock = repo.paths.campaign(cid) / ".lock"

    # --- lifecycle ---
    def current(self) -> int | None:
        return self.repo.campaign(self.cid).get("current_session")

    def _require_open(self) -> int:
        n = self.current()
        if n is None:
            raise SessionError(f"no open session in campaign '{self.cid}'. Run: dm session start {self.cid}")
        return n

    def log_path(self, n: int) -> Path:
        return self.dir / f"{n:04d}.events.jsonl"

    def start(self, seed: str | None = None) -> int:
        camp = self.repo.campaign(self.cid)
        if camp.get("current_session") is not None:
            raise SessionError(f"session {camp['current_session']} is still open")
        existing = [int(p.name[:4]) for p in self.dir.glob("*.events.jsonl")]
        n = max(existing, default=0) + 1
        seed = seed or secrets.token_hex(8)
        self.dir.mkdir(parents=True, exist_ok=True)
        camp["current_session"] = n
        self.repo.save_campaign(camp)
        self._append(n, {"type": "session_start", "seed": seed})
        return n

    def end(self) -> Path:
        n = self._require_open()
        self._append(n, {"type": "session_end"})
        camp = self.repo.campaign(self.cid)
        camp["current_session"] = None
        self.repo.save_campaign(camp)
        summary = self.dir / f"{n:04d}.md"
        if not summary.exists():
            summary.write_text(self._summary_template(n), encoding="utf-8")
        delta = self.repo.paths.campaign(self.cid) / "lore-deltas" / f"{n:04d}.yaml"
        if not delta.exists():
            save_yaml({"source": f"campaigns/{self.cid}/sessions/{n:04d}.md", "status": "proposed",
                       "changes": []}, delta, "Lore delta: fill in changes, then set status to approved")
        return summary

    # --- events ---
    def events(self, n: int | None = None) -> list[dict]:
        n = n or self._require_open()
        p = self.log_path(n)
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

    def seed(self, n: int | None = None) -> str:
        return self.events(n)[0]["seed"]

    def _append(self, n: int, event: dict, locked: bool = False) -> dict:
        event = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
        if locked:
            self._write(n, event)
        else:
            with file_lock(self.lock):
                self._write(n, event)
        return event

    def _write(self, n: int, event: dict) -> None:
        with self.log_path(n).open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def log(self, event: dict) -> dict:
        return self._append(self._require_open(), event)

    def roll(self, expr: str, who: str | None = None, reason: str | None = None) -> dice.Roll:
        n = self._require_open()
        with file_lock(self.lock):  # taking the next index and appending must be one step
            index = sum(1 for e in self.events(n) if e["type"] == "roll")
            r = dice.roll(expr, self.seed(n), index)
            self._append(n, {"type": "roll", "index": index, "expr": expr, "total": r.total,
                             "dice": r.dice, "kept": r.kept, "who": who, "reason": reason}, locked=True)
        return r

    def replay(self, n: int) -> list[tuple[dict, int]]:
        """Re-derive every roll in session n. Returns (logged event, recomputed total) pairs."""
        seed = self.seed(n)
        return [(e, dice.roll(e["expr"], seed, e["index"]).total)
                for e in self.events(n) if e["type"] == "roll"]

    def _summary_template(self, n: int) -> str:
        ev = self.events(n)
        tasks = [e for e in ev if e["type"] == "task_complete"]
        rulings = [e for e in ev if e["type"] == "ruling"]
        notes = [e for e in ev if e["type"] == "note"]
        gone = {e["id"] for e in ev if e["type"] == "story_retract"}
        told = [e for e in ev if e["type"] == "story" and e["id"] not in gone]
        lines = [f"# Session {n} ({self.cid})", "", "## What happened", "", "_Write the story here._", "",
                 "## Tasks completed"]
        lines += [f"- Scenario {e['scenario']} task {e['task']}" for e in tasks] or ["- none"]
        lines += ["", "## Told to the table"] + ([f"- {e['text']}" for e in told] or ["- none"])
        lines += ["", "## Rulings"] + ([f"- {e['text']}" for e in rulings] or ["- none"])
        lines += ["", "## Notes"] + ([f"- {e['text']}" for e in notes] or ["- none"])
        lines += ["", "## Open threads", "", "- ", ""]
        return "\n".join(lines)
