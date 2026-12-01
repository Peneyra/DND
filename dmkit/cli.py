"""dm: command-line DM tool.

Examples
  dm validate
  dm campaign new thursday-group
  dm session start chat [--seed abc123]
  dm roll chat "d20+5 adv" --who Brandon --why "Stealth past the guards"
  dm scenario start chat 1
  dm scenario status chat 1
  dm task complete chat 1 0
  dm flag chat warehouse_located
  dm npc chat kaelthorn dead --notes "Fell in the duel"
  dm ruling chat "Ruled the crates count as half cover"
  dm note chat "Party owes Corbin 5 gp"
  dm session end chat
  dm session replay chat 1
  dm lore apply chat 0001
"""
from __future__ import annotations

import argparse
import shutil
import sys

from . import lore, scenario, validate
from .data import Repo
from .session import Session, SessionError


def _repo(_args) -> Repo:
    return Repo()


def cmd_validate(args) -> int:
    return validate.main()


def cmd_campaign_new(args) -> int:
    repo = _repo(args)
    src, dst = repo.paths.campaigns / "_template", repo.paths.campaign(args.id)
    if dst.exists():
        print(f"campaign '{args.id}' already exists")
        return 1
    shutil.copytree(src, dst)
    camp = repo.campaign(args.id)
    camp["id"] = args.id
    camp["mode"] = args.mode
    if args.dm:
        camp["dm"] = args.dm
    repo.save_campaign(camp)
    print(f"created campaigns/{args.id}/")
    return 0


def cmd_session(args) -> int:
    s = Session(_repo(args), args.campaign)
    if args.action == "start":
        n = s.start(args.seed)
        print(f"session {n} started (seed {s.seed(n)})")
    elif args.action == "end":
        path = s.end()
        print(f"session closed. Summary: {path.relative_to(s.repo.paths.root)}")
    elif args.action == "replay":
        bad = 0
        for e, total in s.replay(args.number):
            ok = total == e["total"]
            bad += not ok
            print(f"#{e['index']:>3} {e['expr']:<14} logged {e['total']:>4}  replay {total:>4}  {'ok' if ok else 'MISMATCH'}")
        print("replay matches" if not bad else f"{bad} mismatch(es)")
        return 1 if bad else 0
    return 0


def cmd_roll(args) -> int:
    r = Session(_repo(args), args.campaign).roll(args.expr, who=args.who, reason=args.why)
    print(r)
    return 0


def cmd_scenario(args) -> int:
    repo = _repo(args)
    if args.action == "start":
        scenario.start_scenario(repo, args.campaign, args.id)
        print(f"scenario {args.id} active")
    elif args.action == "status":
        sc = repo.scenario(args.id)
        print(f"Scenario {args.id}: {sc['title']}")
        for v in scenario.task_views(repo, args.campaign, args.id):
            extra = f" missing {v.missing}" if v.missing else ""
            cond = f"  (trigger: {v.conditions})" if v.conditions and v.status in ("ready", "needs_dm_check") else ""
            print(f"  task {v.task}: {v.status}{extra}{cond}")
    return 0


def cmd_task(args) -> int:
    flags = scenario.complete_task(_repo(args), args.campaign, args.scenario, args.task)
    print(f"task {args.task} complete" + (f", set {flags}" if flags else ""))
    camp = _repo(args).campaign(args.campaign)
    active = [k for k, v in (camp.get("scenarios") or {}).items() if v.get("status") == "active"]
    print(f"active scenarios: {', '.join(active) or 'none'}")
    return 0


def cmd_flag(args) -> int:
    scenario.set_flag(_repo(args), args.campaign, args.flag, not args.clear)
    print(("cleared " if args.clear else "set ") + args.flag)
    return 0


def cmd_npc(args) -> int:
    scenario.set_npc_status(_repo(args), args.campaign, args.npc, args.status, args.notes)
    print(f"{args.npc}: {args.status}")
    return 0


def cmd_log(kind):
    def run(args) -> int:
        Session(_repo(args), args.campaign).log({"type": kind, "text": args.text})
        print(f"{kind} logged")
        return 0
    return run


def cmd_lore(args) -> int:
    repo = _repo(args)
    path = repo.paths.campaign(args.campaign) / "lore-deltas" / f"{args.delta}.yaml"
    for line in lore.apply_delta(repo, path):
        print("applied", line)
    return validate.main()


def build() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dm", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate", help="check all data").set_defaults(fn=cmd_validate)

    c = sub.add_parser("campaign", help="manage campaigns").add_subparsers(dest="action", required=True)
    cn = c.add_parser("new")
    cn.add_argument("id")
    cn.add_argument("--mode", choices=["chat", "table"], default="table")
    cn.add_argument("--dm")
    cn.set_defaults(fn=cmd_campaign_new)

    s = sub.add_parser("session", help="start, end, or replay a session")
    s.add_argument("action", choices=["start", "end", "replay"])
    s.add_argument("campaign")
    s.add_argument("number", nargs="?", type=int, help="session number (replay)")
    s.add_argument("--seed")
    s.set_defaults(fn=cmd_session)

    r = sub.add_parser("roll", help="roll dice in the open session")
    r.add_argument("campaign")
    r.add_argument("expr", help="e.g. d20+5, 2d6+3, 'd20+2 adv', 4d6kh3")
    r.add_argument("--who")
    r.add_argument("--why")
    r.set_defaults(fn=cmd_roll)

    sc = sub.add_parser("scenario", help="start a scenario or show task status")
    sc.add_argument("action", choices=["start", "status"])
    sc.add_argument("campaign")
    sc.add_argument("id", type=int)
    sc.set_defaults(fn=cmd_scenario)

    t = sub.add_parser("task", help="complete a scenario task")
    t.add_argument("action", choices=["complete"])
    t.add_argument("campaign")
    t.add_argument("scenario", type=int)
    t.add_argument("task", type=int)
    t.set_defaults(fn=cmd_task)

    f = sub.add_parser("flag", help="set or clear a campaign flag")
    f.add_argument("campaign")
    f.add_argument("flag")
    f.add_argument("--clear", action="store_true")
    f.set_defaults(fn=cmd_flag)

    n = sub.add_parser("npc", help="set an NPC's status in this campaign")
    n.add_argument("campaign")
    n.add_argument("npc")
    n.add_argument("status", choices=["alive", "dead", "missing", "imprisoned", "exiled"])
    n.add_argument("--notes")
    n.set_defaults(fn=cmd_npc)

    for kind, help_ in (("ruling", "log a DM ruling"), ("note", "log a note")):
        x = sub.add_parser(kind, help=help_)
        x.add_argument("campaign")
        x.add_argument("text")
        x.set_defaults(fn=cmd_log(kind))

    lo = sub.add_parser("lore", help="apply an approved lore delta to canon")
    lo.add_argument("action", choices=["apply"])
    lo.add_argument("campaign")
    lo.add_argument("delta", help="delta number, e.g. 0001")
    lo.set_defaults(fn=cmd_lore)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build().parse_args(argv)
    try:
        return args.fn(args) or 0
    except (SessionError, lore.LoreError, KeyError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
