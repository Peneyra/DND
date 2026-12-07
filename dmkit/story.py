"""The story feed: what the DM has told the table this session.

Posts are session events, so they sit in the same append-only log as rolls and
rulings and end up in the session summary:
  {"type": "story", "id": 0, "text": "...", "source": {"scenario": 0, "task": 1, "part": "events", "line": 2}}
  {"type": "story_retract", "id": 0}
A retract hides a post from players without rewriting the log.
"""
from __future__ import annotations

from .data import Repo
from .locking import file_lock
from .session import Session, SessionError

PARTS = ("read_aloud", "events", "results")


def _flatten(value) -> list[str]:
    """Scenario text as plain paragraphs, in order, with nothing reworded."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            if isinstance(item, dict) and all(isinstance(v, str) for v in item.values()):
                out.append(": ".join(item.values()))  # e.g. {group, discussion} -> "By the door: ..."
            else:
                out.extend(_flatten(item))
        return out
    if isinstance(value, dict):
        out = []
        for v in value.values():  # keys are structure names, not story
            out.extend(_flatten(v))
        return out
    return [str(value)]


def task_paragraphs(task: dict, part: str) -> list[str]:
    """The paragraphs of a task's events or results, exactly as written in the scenario."""
    if part not in PARTS:
        raise ValueError(f"part must be one of {PARTS}")
    if part == "read_aloud":  # text written for players; push this instead of DM notes when a task has it
        return _flatten(task.get("read_aloud"))
    if part == "events":
        return _flatten(task.get("events"))
    return _flatten((task.get("completionInstructions") or {}).get("results"))


class Story:
    def __init__(self, repo: Repo, cid: str):
        self.repo = repo
        self.cid = cid
        self.session = Session(repo, cid)

    def post(self, text: str, source: dict | None = None, options: list[str] | None = None,
             rolls: list[dict] | None = None) -> dict:
        """Post to the table. options are suggested actions players can pick; rolls ask a
        character for a roll, like {"char": "dalsam", "check": "perception"} (see dmkit.moves)."""
        text = (text or "").strip()
        if not text:
            raise ValueError("Nothing to tell the table")
        options = [o.strip() for o in options or [] if o and o.strip()]
        if rolls:
            from .characters import Characters
            ids = Characters(self.repo, self.cid).ids()
            for r in rolls:
                if r.get("char") not in ids or not r.get("check"):
                    raise ValueError(f"roll request needs a character in this campaign and a check: {r}")
        n = self.session._require_open()
        with file_lock(self.session.lock):  # taking the next id and appending must be one step
            sid = sum(1 for e in self.session.events(n) if e["type"] == "story")
            event = {"type": "story", "id": sid, "text": text}
            if source:
                event["source"] = source
            if options:
                event["options"] = options
            if rolls:
                event["rolls"] = [{"char": r["char"], "check": r["check"], **({"mode": r["mode"]} if r.get("mode") else {})}
                                  for r in rolls]
            return self.session._append(n, event, locked=True)

    def post_task(self, scenario_id: int, task_id: int, part: str = "events",
                  line: int | None = None) -> list[dict]:
        """Post a task's events or results verbatim: one post per paragraph, or just one line."""
        sc = self.repo.scenarios().get(scenario_id)
        if sc is None:
            raise ValueError(f"no scenario {scenario_id}")
        task = next((t for t in sc["tasks"] if t["taskId"] == task_id), None)
        if task is None:
            raise ValueError(f"scenario {scenario_id} has no task {task_id}")
        paras = task_paragraphs(task, part)
        if not paras:
            raise ValueError(f"task {task_id} has no {part} text")
        picks = range(len(paras)) if line is None else [line]
        if line is not None and not 0 <= line < len(paras):
            raise ValueError(f"task {task_id} {part} has lines 0 to {len(paras) - 1}")
        return [self.post(paras[i], {"scenario": scenario_id, "task": task_id, "part": part, "line": i})
                for i in picks]

    def retract(self, story_id: int) -> dict:
        if story_id not in {e["id"] for e in self.entries()}:
            raise ValueError(f"no visible post {story_id}")
        return self.session.log({"type": "story_retract", "id": story_id})

    def entries(self, n: int | None = None) -> list[dict]:
        """Visible posts, oldest first. Empty when no session is open."""
        try:
            events = self.session.events(n)
        except SessionError:
            return []
        gone = {e["id"] for e in events if e["type"] == "story_retract"}
        return [e for e in events if e["type"] == "story" and e["id"] not in gone]
