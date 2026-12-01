"""Scenario state machine.

A task is available when its scenario is active, it isn't complete, and either
  - it declares `requires` flags and all are set, or
  - it declares no `requires` and its prose initialConditions need a DM call.
Prose-only tasks are reported as "needs DM check" so the tool never guesses.
Completing a task records it, sets its `sets` flags, activates any `starts`
scenarios, and logs the event. A blocked task can't be completed.
"""
from __future__ import annotations

from dataclasses import dataclass

from .data import Repo
from .session import Session


@dataclass
class TaskView:
    scenario: int
    task: int
    status: str  # complete | ready | blocked | needs_dm_check
    conditions: str | None
    missing: list[str]


def _progress(camp: dict, sid: int) -> dict:
    return camp.setdefault("scenarios", {}).setdefault(str(sid), {"status": "not_started", "completed_tasks": []})


def task_views(repo: Repo, cid: str, sid: int) -> list[TaskView]:
    camp = repo.campaign(cid)
    sc = repo.scenario(sid)
    prog = (camp.get("scenarios") or {}).get(str(sid), {})
    done = set(prog.get("completed_tasks", []))
    flags = set(camp.get("flags") or [])
    out = []
    for t in sc["tasks"]:
        tid = t["taskId"]
        if tid in done:
            status, missing = "complete", []
        elif "requires" in t:
            missing = [f for f in t["requires"] if f not in flags]
            status = "blocked" if missing else "ready"
        else:
            status, missing = ("ready" if t.get("initialConditions") is None else "needs_dm_check"), []
        out.append(TaskView(sid, tid, status, t.get("initialConditions"), missing))
    return out


def start_scenario(repo: Repo, cid: str, sid: int) -> None:
    repo.scenario(sid)  # raises KeyError if missing
    camp = repo.campaign(cid)
    prog = _progress(camp, sid)
    prog["status"] = "active"
    repo.save_campaign(camp)
    Session(repo, cid).log({"type": "scenario_start", "scenario": sid})


def complete_task(repo: Repo, cid: str, sid: int, tid: int) -> list[str]:
    sc = repo.scenario(sid)
    task = next((t for t in sc["tasks"] if t["taskId"] == tid), None)
    if task is None:
        raise KeyError(f"scenario {sid} has no task {tid}")
    camp = repo.campaign(cid)
    prog = _progress(camp, sid)
    if prog["status"] != "active":
        raise RuntimeError(f"scenario {sid} is not active (status: {prog['status']})")
    if tid in prog["completed_tasks"]:
        raise RuntimeError(f"task {tid} already complete")
    prog["completed_tasks"].append(tid)
    missing = [f for f in task.get("requires", []) if f not in (camp.get("flags") or [])]
    if missing:
        raise RuntimeError(f"task {tid} is blocked; missing flags {missing}")
    new_flags = [f for f in task.get("sets", []) if f not in (camp.get("flags") or [])]
    camp["flags"] = list(camp.get("flags") or []) + new_flags
    if all(t["taskId"] in prog["completed_tasks"] for t in sc["tasks"]):
        prog["status"] = "complete"
    started = []
    for nxt in task.get("starts", []):
        repo.scenario(nxt)
        p2 = _progress(camp, nxt)
        if p2["status"] == "not_started":
            p2["status"] = "active"
            started.append(nxt)
    repo.save_campaign(camp)
    session = Session(repo, cid)
    session.log({"type": "task_complete", "scenario": sid, "task": tid, "flags_set": new_flags})
    for nxt in started:
        session.log({"type": "scenario_start", "scenario": nxt, "via": f"scenario {sid} task {tid}"})
    return new_flags


def set_flag(repo: Repo, cid: str, flag: str, value: bool = True) -> None:
    camp = repo.campaign(cid)
    flags = list(camp.get("flags") or [])
    if value and flag not in flags:
        flags.append(flag)
    if not value and flag in flags:
        flags.remove(flag)
    camp["flags"] = flags
    repo.save_campaign(camp)
    Session(repo, cid).log({"type": "flag", "flag": flag, "value": value})


def set_npc_status(repo: Repo, cid: str, nid: str, status: str, notes: str | None = None) -> None:
    repo.npc(nid)  # must exist in canon
    camp = repo.campaign(cid)
    entry = (camp.setdefault("npc_status", {}) or {}).setdefault(nid, {})
    entry["status"] = status
    if notes:
        entry["notes"] = notes
    camp["npc_status"][nid] = entry
    repo.save_campaign(camp)
    Session(repo, cid).log({"type": "npc_status", "npc": nid, "status": status, "notes": notes})
