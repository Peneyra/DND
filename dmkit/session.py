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

    def end(self, story: str | None = None, threads: list[str] | None = None,
            lore: list[dict] | None = None) -> Path:
        """Close the session and write its summary and lore delta.

        story and threads fill in the summary; lore is a list of proposed canon changes
        ({kind, target, summary}) for the DM to approve later."""
        n = self._require_open()
        self._append(n, {"type": "session_end"})
        camp = self.repo.campaign(self.cid)
        camp["current_session"] = None
        self.repo.save_campaign(camp)
        summary = self.dir / f"{n:04d}.md"
        if not summary.exists():
            text = self._summary_template(n)
            if story:
                text = text.replace("_Write the story here._", story.strip())
            if threads:
                text = text.replace("## Open threads\n\n- \n", "## Open threads\n\n" + "".join(f"- {t}\n" for t in threads))
            summary.write_text(text, encoding="utf-8")
        delta = self.repo.paths.campaign(self.cid) / "lore-deltas" / f"{n:04d}.yaml"
        if not delta.exists():
            changes = [{"kind": x["kind"], "target": x["target"], "summary": x["summary"]}
                       for x in lore or [] if x.get("summary", "").strip()]
            save_yaml({"source": f"campaigns/{self.cid}/sessions/{n:04d}.md", "status": "proposed",
                       "changes": changes}, delta, "Lore delta: check the changes, then set status to approved")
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
        try:  # keep the plain-text table snapshot current; never let it break the game
            from .status import write
            write(self.repo, self.cid)
        except Exception:
            pass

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


def _flag(f: str) -> str:
    return str(f).replace("_", " ").capitalize()


def describe(e: dict) -> str:
    """One plain sentence for a log event, for people rather than files."""
    t = e.get("type")
    who = e.get("character") or e.get("combatant") or e.get("key") or ""
    if t == "roll":
        return f"🎲 {e.get('who') or 'DM'} rolled {e['expr']} = **{e['total']}**" + (f" ({e['reason']})" if e.get("reason") else "")
    if t in ("ruling", "note"):
        return f"📝 {t.capitalize()}: {e['text']}"
    if t == "story":
        return f"📣 Told the table: {e['text']}"
    if t == "move":
        return f"🗳 {e['name']} {'commits' if e.get('commit') else 'suggests'}: {e['text']}"
    if t == "move_undo":
        return f"↩ {e['name']} undid the commit"
    if t == "dm_wake":
        return "⏰ The DM was woken up"
    if t == "story_retract":
        return f"↩ Took story post {e['id']} off the players' screens"
    if t == "session_start":
        return "Session started"
    if t == "session_end":
        return "Session ended"
    if t == "scenario_start":
        return f"Started scenario {e['scenario']}" + (f" (from {e['via']})" if e.get("via") else "")
    if t == "task_complete":
        sets = ", ".join(_flag(f) for f in e.get("flags_set") or [])
        return f"Completed scenario {e['scenario']} task {e['task']}" + (f". Set: {sets}" if sets else "")
    if t == "flag":
        return f"{'Set' if e.get('value', True) else 'Cleared'} flag: {_flag(e['flag'])}"
    if t == "npc_status":
        return f"{e['npc']} is now {e['status']}" + (f" ({e['notes']})" if e.get("notes") else "")
    if t == "encounter_start":
        return f"⚔️ Started encounter: {e.get('name') or e.get('encounter')}"
    if t == "encounter_end":
        return f"Encounter ended after {e.get('rounds', '?')} rounds"
    if t == "combatant_add":
        return f"{e['key']} joined the fight (initiative {e['init']})"
    if t == "turn":
        return f"Round {e['round']}: {e['key']}'s turn" + (f" ({', '.join(e['expired'])} ended)" if e.get("expired") else "")
    if t == "attack":
        if not e.get("hit"):
            return f"{e['attacker']} attacked {e['target']} and missed ({e['total']} vs AC {e['ac']})"
        return f"{e['attacker']} {'critically ' if e.get('crit') else ''}hit {e['target']} for {e['damage']}"
    if t == "hp":
        d = e["delta"]
        return f"{who} {'took ' + str(-d) + ' damage' if d < 0 else 'healed ' + str(d)} (now {e.get('current')})"
    if t == "condition":
        return f"{e['key']}: {e['condition']} {'cleared' if e.get('clear') else 'added'}" + (
            f" for {e['rounds']} rounds" if e.get("rounds") and not e.get("clear") else "")
    if t == "combatant_status":
        return f"{e['key']} is {e['status']}"
    if t == "reveal":
        return f"Players {'now see' if e.get('revealed') else 'no longer see'} {e['key']}'s name"
    if t == "item":
        d = e["delta"]
        return f"{who} {'got' if d > 0 else 'lost'} {e['item']} x{abs(d)}"
    if t == "money":
        if "spent_cp" in e:
            from .equipment import show_cp
            return f"{who} paid {show_cp(e['spent_cp'])}" + (f" ({e['reason']})" if e.get("reason") else "")
        return f"{who} received " + ", ".join(f"{n} {c}" for c, n in (e.get("delta") or {}).items())
    if t == "cast":
        return f"✨ {who} cast {e['spell']}" + (f" (level {e['slot']} slot)" if e.get("slot") else "")
    if t == "slot":
        return f"{who} {'used' if e['delta'] > 0 else 'got back'} a level {e['level']} slot"
    if t == "death_save":
        return f"{who} death save: rolled {e['roll']} ({e['success']} saved, {e['fail']} failed)"
    if t == "feature":
        return f"{who} {'used' if e['delta'] > 0 else 'got back'} {e['feature']}"
    if t == "rest":
        return f"{who} took a {e['kind']} rest" + (f", healing {e['healed']}" if e.get("healed") else "")
    if t == "level_up":
        return f"⬆️ {who} reached level {e['level']} (+{e['hp']} HP)"
    if t == "award":
        return f"🏆 Award: {e.get('xp_each', 0)} XP each" + (
            ", " + ", ".join(f"{n} {c}" for c, n in (e.get("coins_each") or {}).items()) + " each" if e.get("coins_each") else "")
    if t == "equip":
        return f"{who} {'put on' if e.get('on') else 'took off'} {e['item']}"
    if t == "temp_hp":
        return f"{who} has {e['temp']} temporary HP"
    if t == "ac":
        return f"{who}'s AC is now {e['ac']}"
    detail = ", ".join(f"{k} {v}" for k, v in e.items() if k not in ("t", "type"))
    return f"{str(t).replace('_', ' ').capitalize()}" + (f": {detail}" if detail else "")
