"""Player moves: what each player wants to do next, chosen on their console.

The newest story post is the open prompt. It can carry suggested options and roll requests:
  {"type": "story", "id": 4, "text": "...", "options": ["Order the stew", ...],
   "rolls": [{"char": "dalsam", "check": "perception"}]}
Players answer it with moves, kept as session events like everything else:
  {"type": "move", "prompt": 4, "char": "icarum", "name": "Icarum", "text": "Follow the fiddler", "commit": false}
  {"type": "move_undo", "prompt": 4, "char": "dalsam", "name": "Dalsam"}   # cancels the pending commit
  {"type": "dm_wake", "prompt": 4}                                          # restarts the clock after standby
A player's latest move counts. A commit decides for the whole party once its undo window passes.

The clock (decisions 72 to 74), counted from the post or the last wake:
  0 to 4 min      reading time: the DM acts only on a commit
  4 to 10 min     checks every 30 seconds: acts once everyone in play has a move in, or on a commit
  10 to 20 min    the same, every minute
  after 20 min    standby, until someone wakes the DM in the chat (then it acts on whatever is in)
The endpoint runs this clock, so the DM only has to do what `status()["decision"]` says.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .characters import Characters
from .combat import Encounter
from .data import Repo
from .presence import who_is_here
from .session import Session, SessionError
from .story import Story

READING = 4 * 60
FAST_UNTIL = 10 * 60
STANDBY = 20 * 60
UNDO_SECONDS = 3


def _t(e: dict) -> datetime:
    return datetime.fromisoformat(e["t"])


def now() -> datetime:
    return datetime.now(timezone.utc)


def prompt(repo: Repo, cid: str) -> dict | None:
    posts = Story(repo, cid).entries()
    return posts[-1] if posts else None


def in_play(repo: Repo, cid: str) -> list[str]:
    """Character ids whose answer the DM waits for: whoever's turn it is in a fight, else everyone on screen."""
    camp = repo.campaign(cid)
    chars = Characters(repo, cid)
    party = [p for p in camp.get("party") or [] if p in chars.ids()]
    enc = Encounter(repo, cid)
    if enc.active():
        st = enc.state()
        if st["round"] > 0 and st["combatants"]:
            cur = st["combatants"][st["turn"]]
            if cur["kind"] == "pc" and cur.get("ref") in party:
                return [cur["ref"]]
            return []  # a monster's turn: the DM acts without waiting on players
    here = set(who_is_here(repo, cid))
    on_screen = [p for p in party if chars.get(p)["name"] in here]
    return on_screen or party


def suggest(repo: Repo, cid: str, char_id: str, text: str, commit: bool = False) -> dict:
    p = prompt(repo, cid)
    if p is None:
        raise ValueError("Nothing to answer yet. Wait for the DM's first post.")
    text = (text or "").strip()
    if not text:
        raise ValueError("Pick an option or type what you do")
    name = Characters(repo, cid).get(char_id)["name"]
    return Session(repo, cid).log({"type": "move", "prompt": p["id"], "char": char_id, "name": name,
                                   "text": text, "commit": bool(commit)})


def undo(repo: Repo, cid: str, char_id: str) -> dict:
    st = status(repo, cid)
    if not st.get("pending_commit"):
        raise ValueError("There's no commit to undo")
    name = Characters(repo, cid).get(char_id)["name"]
    return Session(repo, cid).log({"type": "move_undo", "prompt": st["prompt"]["id"], "char": char_id, "name": name})


def wake(repo: Repo, cid: str) -> dict:
    p = prompt(repo, cid)
    if p is None:
        raise ValueError("No post to wake on")
    return Session(repo, cid).log({"type": "dm_wake", "prompt": p["id"]})


def status(repo: Repo, cid: str, at: datetime | None = None) -> dict:
    """Where the current prompt stands, and what the DM should do now: wait, act or standby."""
    at = at or now()
    try:
        events = Session(repo, cid).events()
    except SessionError:
        return {"decision": "standby", "reason": "no session open", "prompt": None}
    p = prompt(repo, cid)
    if p is None:
        return {"decision": "act", "reason": "nothing posted yet: open the scene", "prompt": None}
    mine = [e for e in events if e.get("prompt") == p["id"]]
    woke = [_t(e) for e in mine if e["type"] == "dm_wake"]
    start = max([_t(p)] + woke)
    elapsed = (at - start).total_seconds()

    # each player's latest move; an undo turns the commit it hit back into a suggestion
    latest: dict[str, dict] = {}
    commit = None
    for e in mine:
        if e["type"] == "move":
            latest[e["char"]] = dict(e)
            if e["commit"]:
                commit = latest[e["char"]]
            elif commit is not None and commit["char"] == e["char"]:
                commit = None  # they changed their mind
        elif e["type"] == "move_undo" and commit is not None:
            commit["commit"] = False
            commit["undone_by"] = e["name"]
            commit = None
    wanted = p.get("rolls") or []
    rolled = {}
    names = {c: Characters(repo, cid).get(c)["name"] for c in {r["char"] for r in wanted}}
    for r in wanted:
        who = names.get(r["char"])
        hit = [e for e in events if e["type"] == "roll" and e.get("who") == who and _t(e) >= _t(p)]
        if hit:
            rolled[r["char"]] = {"total": hit[-1]["total"], "reason": hit[-1].get("reason")}

    players = in_play(repo, cid)
    answered = {c for c in players if c in latest or (c in rolled and not p.get("options"))}
    waiting_on = [c for c in players if c not in answered]
    out = {
        "prompt": {"id": p["id"], "options": p.get("options") or [], "rolls": wanted},
        "moves": [{"char": m["char"], "name": m["name"], "text": m["text"], "commit": m["commit"],
                   **({"undone_by": m["undone_by"]} if m.get("undone_by") else {})} for m in latest.values()],
        "rolled": rolled, "in_play": players, "waiting_on": waiting_on,
        "elapsed": int(elapsed),
        "stage": "reading" if elapsed < READING else "every 30s" if elapsed < FAST_UNTIL
        else "every minute" if elapsed < STANDBY else "standby",
    }
    if commit is not None:
        left = UNDO_SECONDS - (at - _t(next(e for e in reversed(mine) if e["type"] == "move"
                                           and e["char"] == commit["char"]))).total_seconds()
        if left > 0:
            out["pending_commit"] = {"name": commit["name"], "text": commit["text"], "seconds_left": round(left, 1)}
            return out | {"decision": "wait", "reason": f"{commit['name']} committed; undo window open"}
        return out | {"decision": "act", "reason": f"{commit['name']} committed: {commit['text']}",
                      "committed": {"name": commit["name"], "text": commit["text"]}}
    if elapsed >= READING and players and not waiting_on:
        return out | {"decision": "act", "reason": "everyone in play has a move in"}
    if not players and elapsed >= 0 and Encounter(repo, cid).active():
        return out | {"decision": "act", "reason": "a monster's turn"}
    if elapsed >= STANDBY:
        return out | {"decision": "standby", "reason": "20 minutes with no decision; wake me in the chat"}
    why = "reading time" if elapsed < READING else "waiting on " + ", ".join(
        Characters(repo, cid).get(c)["name"] for c in waiting_on)
    return out | {"decision": "wait", "reason": why}


def next_check(st: dict) -> int:
    """How long the DM should wait before checking again, in seconds (decision 72)."""
    if st["decision"] != "wait":
        return 0
    if st.get("pending_commit"):
        return max(1, int(st["pending_commit"]["seconds_left"]) + 1)
    return {"reading": READING - st["elapsed"], "every 30s": 30, "every minute": 60}.get(st["stage"], 30)
