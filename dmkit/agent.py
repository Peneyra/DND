"""Agent endpoint: lets an AI DM run a campaign in a few calls instead of clicking the DM view.

    dm agent                      serve on http://localhost:8503 (this computer only)
    dm app --players --agent      the same, alongside both views

Reads:
    GET  /state?campaign=<id>&since=<n>   everything the DM needs, as JSON (events after index n)
    GET  /wait?campaign=<id>&timeout=35   blocks until the DM should act (or the timeout), then
                                          returns the player moves and what to do: wait, act or standby
    GET  /help                            the command list and examples
Writes:
    POST /do   {"campaign": "<id>", "do": [...], "state": true}

Each item in "do" is one of:
    "roll {c} d20+3 --who Guard --why perception"   any `dm` command line ({c} = the campaign)
    {"tell": "Narration, word for word.\\n\\nNew paragraphs are kept.",
     "options": ["Order the stew", "Follow the fiddler"],          # buttons on the players' consoles
     "rolls": [{"char": "dalsam", "check": "perception"}]}       # a roll button for that character
    {"wake": true}        # after standby: restart the clock, then act on the moves that are in
    {"roll": "d20+3", "who": "Guard", "why": "perception"}

Writes are refused for a campaign in human mode (`dm campaign mode <id> ai` switches it).
Only localhost may call it, and only with a JSON body, so web pages can't reach it.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import shlex
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .combat import Encounter
from .characters import Characters, passive
from .data import Repo
from .presence import who_is_here
from .moves import next_check, status as moves_status, wake
from .scenario import task_views
from .session import Session, describe
from .story import Story

PORT = 8503
BLOCKED = {"app", "agent", "lore"}  # starting servers, and canon changes that need Aevix's approval
_lock = threading.Lock()            # the CLI prints to stdout; run one command at a time


def dm_mode(repo: Repo, cid: str) -> str:
    return repo.campaign(cid).get("dm_mode", "human")


def default_campaign(repo: Repo) -> str | None:
    live = [c for c in repo.live_campaign_ids() if repo.campaign(c).get("mode") != "chat"]
    return live[0] if len(live) == 1 else None


def state(repo: Repo, cid: str, since: int = 0) -> dict:
    camp = repo.campaign(cid)
    chars = Characters(repo, cid)
    here = set(who_is_here(repo, cid))
    party = []
    for pid in camp.get("party") or []:
        if pid not in chars.ids():
            continue
        c = chars.get(pid)
        party.append({"id": pid, "name": c["name"], "player": c.get("player"), "race": c.get("race"),
                      "class": c.get("class"), "level": c.get("level"), "hp": c["hp"], "ac": c.get("ac"),
                      "conditions": c.get("conditions") or [], "death_saves": c.get("death_saves"),
                      "passive_perception": passive(c, "perception"), "on_screen": c["name"] in here,
                      "concentrating": c.get("concentrating")})
    scenarios = []
    for sid, prog in (camp.get("scenarios") or {}).items():
        if prog.get("status") != "active":
            continue
        sc = repo.scenario(int(sid))
        scenarios.append({"id": int(sid), "title": sc.get("title"),
                          "tasks": [{"task": t.task, "status": t.status, "missing": t.missing}
                                    for t in task_views(repo, cid, int(sid))]})
    enc = Encounter(repo, cid)
    encounter = None
    if enc.active():
        st = enc.state()
        rows = st["combatants"]
        encounter = {"name": st["name"], "round": st["round"],
                     "turn": rows[st["turn"]]["key"] if st["round"] > 0 and rows else None,
                     "combatants": [{"key": c["key"], "name": c["name"], "kind": c["kind"], "init": c["init"],
                                     "hp": enc.hp_of(c), "ac": c.get("ac"), "status": c.get("status", "up"),
                                     "conditions": [x["name"] for x in c["conditions"]],
                                     "revealed": c.get("revealed", c["kind"] != "npc")} for c in rows]}
    session = Session(repo, cid)
    n = session.current()
    events = session.events() if n is not None else []
    return {
        "campaign": cid, "dm_mode": dm_mode(repo, cid), "session": n,
        "location": camp.get("location"), "flags": camp.get("flags") or [],
        "party": party, "scenarios": scenarios, "encounter": encounter,
        "story": [{"id": e["id"], "text": e["text"]} for e in Story(repo, cid).entries()[-3:]] if n is not None else [],
        "events": [{"i": i, "type": e["type"], "text": describe(e)} for i, e in enumerate(events) if i >= since],
        "next": len(events),
        "moves": moves_status(repo, cid) if n is not None else None,
    }


WAIT_CAP = 40  # one browser call can last about 45 seconds


def wait(repo: Repo, cid: str, timeout: float = 35, tick: float = 1.0) -> dict:
    """Hold until the DM should act or stand by, or until the timeout; then say which.

    The clock lives here, not in the chat: the chat just calls /wait again on "wait"."""
    import time
    deadline = time.monotonic() + max(0.0, min(timeout, WAIT_CAP))
    while True:
        st = moves_status(repo, cid)
        if st["decision"] != "wait" or time.monotonic() >= deadline:
            return st | {"check_again_in": next_check(st)}
        time.sleep(tick)


def run_cli(line: str) -> dict:
    from . import cli
    argv = shlex.split(line)
    if argv and argv[0] == "dm":
        argv = argv[1:]
    if not argv or argv[0] in BLOCKED:
        return {"cmd": line, "ok": False, "out": f"'{argv[0] if argv else ''}' isn't available here"}
    out, err = io.StringIO(), io.StringIO()
    with _lock, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as e:  # argparse errors
            code = e.code or 1
        except Exception as e:  # a readable error back to the caller, never a dead server
            print(f"error: {e}", file=err)
            code = 1
    text = (out.getvalue() + err.getvalue()).strip()
    return {"cmd": line, "ok": code == 0, "out": text}


def run_item(repo: Repo, cid: str | None, item) -> dict:
    if isinstance(item, str):
        return run_cli(item.replace("{c}", cid or ""))
    if not isinstance(item, dict) or not cid:
        return {"cmd": item, "ok": False, "out": "need a command line, or tell/roll with a campaign"}
    try:
        if "tell" in item:
            e = Story(repo, cid).post(item["tell"], options=item.get("options"), rolls=item.get("rolls"))
            return {"cmd": "tell", "ok": True, "out": f"posted story {e['id']}", "text": e["text"]}
        if item.get("wake"):
            wake(repo, cid)
            return {"cmd": "wake", "ok": True, "out": "clock restarted"}
        if "roll" in item:
            r = Session(repo, cid).roll(item["roll"], who=item.get("who"), reason=item.get("why"))
            return {"cmd": f"roll {item['roll']}", "ok": True, "out": str(r), "total": r.total}
    except Exception as e:
        return {"cmd": item, "ok": False, "out": f"error: {e}"}
    return {"cmd": item, "ok": False, "out": "unknown item: use a command line, tell or roll"}


def do(repo: Repo, body: dict) -> dict:
    cid = body.get("campaign") or default_campaign(repo)
    if cid is None:
        return {"error": "say which campaign: more than one (or no) session is open"}
    if cid not in repo.campaign_ids(archived=True):
        return {"error": f"no campaign '{cid}'"}
    if dm_mode(repo, cid) != "ai":
        return {"error": f"'{cid}' is in human mode, so the agent can't change it. "
                         f"Switch it in the DM view, or run: dm campaign mode {cid} ai"}
    results = [run_item(repo, cid, item) for item in body.get("do") or []]
    out = {"campaign": cid, "results": results}
    if body.get("state", True):
        out["state"] = state(repo, cid, int(body.get("since", 0)))
    return out


def help_text() -> dict:
    from . import cli
    return {"usage": __doc__, "commands": cli.build().format_help(), "examples": [
        {"campaign": "dunwyd-1", "do": [{"tell": "The barkeep sets down two bowls of stew."}]},
        {"campaign": "dunwyd-1", "do": ["roll {c} d20+4 --who Barkeep --why insight"], "since": 40},
        {"campaign": "dunwyd-1", "do": ["encounter start {c} --name Docks", "encounter add {c} party",
                                        "encounter add {c} creature bandit --count 2", "encounter next {c}"]},
    ]}


PAGE = """<!doctype html><title>DND agent endpoint</title>
<body style="font-family:sans-serif;max-width:40em;margin:2em auto">
<h1>DND agent endpoint</h1>
<p>For an AI DM. Call it from this page with <code>fetch</code>:</p>
<pre>await fetch('/state?campaign=dunwyd-1').then(r =&gt; r.json())
await fetch('/do', {method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({campaign: 'dunwyd-1', do: [{tell: 'The door opens.'}]})}).then(r =&gt; r.json())</pre>
<p>See <a href="/help">/help</a> for every command.</p></body>"""


def make_handler(repo: Repo, port: int):
    hosts = {f"localhost:{port}", f"127.0.0.1:{port}", f"[::1]:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, body, kind="application/json"):
            data = body.encode() if isinstance(body, str) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _local(self) -> bool:
            if self.headers.get("Host") not in hosts:  # stops DNS-rebinding tricks
                self._send(403, {"error": "localhost only"})
                return False
            return True

        def do_GET(self):
            if not self._local():
                return
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/":
                    return self._send(200, PAGE, "text/html")
                if u.path == "/help":
                    return self._send(200, help_text())
                if u.path == "/wait":
                    cid = q.get("campaign") or default_campaign(repo)
                    if not cid:
                        return self._send(400, {"error": "say which campaign: ?campaign=<id>"})
                    return self._send(200, wait(repo, cid, float(q.get("timeout", 35))))
                if u.path == "/state":
                    cid = q.get("campaign") or default_campaign(repo)
                    if not cid:
                        return self._send(400, {"error": "say which campaign: ?campaign=<id>"})
                    return self._send(200, state(repo, cid, int(q.get("since", 0))))
                self._send(404, {"error": "try /state, /help or POST /do"})
            except Exception as e:
                self._send(400, {"error": str(e)})

        def do_POST(self):
            if not self._local():
                return
            if urlparse(self.path).path != "/do":
                return self._send(404, {"error": "POST to /do"})
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self._send(415, {"error": "send JSON (Content-Type: application/json)"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                self._send(200, do(repo, body))
            except Exception as e:
                self._send(400, {"error": str(e)})

    return Handler


def serve(port: int = PORT, repo: Repo | None = None) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(repo or Repo(), port))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dm agent")
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args(argv)
    srv = serve(args.port)
    print(f"Agent endpoint: http://localhost:{args.port}  (this computer only)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
