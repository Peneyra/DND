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
  dm tell thursday "The lamps gutter as the door swings open."
  dm tell thursday --scenario 0 --task 1            # every events paragraph, verbatim
  dm tell thursday --scenario 0 --task 1 --part results --line 0
  dm story thursday                                 # what players see
  dm story thursday --retract 2
  dm session end chat
  dm session replay chat 1
  dm lore apply chat 0001
  dm character new thursday brandon --name Brandon --player Sam --class rogue --race human \
      --abilities 10,16,12,13,11,14 --hp 9 --ac 14
  dm character show thursday brandon
  dm build options --race half-elf --class rogue --background criminal
  dm build character thursday mira.yaml
  dm check thursday brandon stealth --adv
  dm hp thursday brandon -4
  dm encounter start thursday --name "Warehouse ambush"
  dm encounter add thursday pc brandon --init 17
  dm encounter add thursday template 1:security --count 3
  dm encounter add thursday party                    # everyone not in yet, rolling initiative
  dm encounter add thursday creature wolf --count 2   # SRD foes come with their attacks
  dm encounter add thursday npc kaelthorn
  dm encounter add thursday custom Wolf --count 2 --hp 11 --ac 13 --dex 15
  dm encounter next thursday
  dm attack thursday brandon warehouse-guard-2 --bonus 5 --damage 1d6+3
  dm attack thursday brandon warehouse-guard-2 --weapon shortsword   # bonus and damage from the sheet
  dm give thursday brandon "potion of healing" --qty 2
  dm buy thursday brandon "hempen rope (50 feet)"                     # pays the listed price
  dm earn thursday brandon "10 gp 5 sp"
  dm pay thursday brandon "2 gp" --why "room at the Fiddle"
  dm damage thursday kaelthorn 9
  dm condition thursday brandon poisoned --rounds 3
  dm encounter end thursday
  dm app                      # the DM view in your browser
  dm app --players            # plus the player view for phones on your Wi-Fi
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import lore, scenario, validate
from .combat import CombatError, Encounter
from .characters import Characters, check_bonus, modifier, proficiency_bonus, SKILLS
from .data import Repo
from .session import Session, SessionError
from .story import PARTS, Story


def _repo(_args) -> Repo:
    return Repo()


def cmd_validate(args) -> int:
    return validate.main()


def cmd_campaign_new(args) -> int:
    _repo(args).new_campaign(args.id, args.mode, args.dm)
    print(f"created campaigns/{args.id}/")
    return 0


def cmd_campaign_mode(args) -> int:
    repo = _repo(args)
    camp = repo.campaign(args.id)
    camp["dm_mode"] = args.mode
    repo.save_campaign(camp)
    print(f"{args.id}: {'Claude (AI) runs this game' if args.mode == 'ai' else 'a person runs this game'}")
    return 0


def cmd_agent(args) -> int:
    from . import agent
    return agent.main(["--port", str(args.port)])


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


def cmd_tell(args) -> int:
    story = Story(_repo(args), args.campaign)
    if args.task is not None:
        if args.scenario is None:
            raise ValueError("--task needs --scenario")
        posts = story.post_task(args.scenario, args.task, args.part, args.line)
    elif args.text:
        posts = [story.post(" ".join(args.text))]
    else:
        raise ValueError("give text to tell, or --scenario and --task")
    for e in posts:
        print(f"told [{e['id']}] {e['text']}")
    return 0


def cmd_story(args) -> int:
    story = Story(_repo(args), args.campaign)
    if args.retract is not None:
        story.retract(args.retract)
        print(f"retracted [{args.retract}]")
        return 0
    entries = story.entries()
    for e in entries:
        print(f"[{e['id']}] {e['text']}")
    if not entries:
        print("nothing told yet this session")
    return 0


def cmd_lore(args) -> int:
    repo = _repo(args)
    path = repo.paths.campaign(args.campaign) / "lore-deltas" / f"{args.delta}.yaml"
    for line in lore.apply_delta(repo, path):
        print("applied", line)
    return validate.main()


def cmd_character(args) -> int:
    chars = Characters(_repo(args), args.campaign)
    if args.action == "list":
        for cid in chars.ids():
            c = chars.get(cid)
            print(f"{cid}: {c['name']} ({c['race']} {c['class']} {c['level']}), HP {c['hp']['current']}/{c['hp']['max']}, played by {c['player']}")
        return 0
    if not args.id:
        print("error: character id required", file=sys.stderr)
        return 1
    if args.action == "new":
        scores = [int(x) for x in (args.abilities or "").split(",") if x.strip()]
        if len(scores) != 6:
            print("error: --abilities takes six scores: str,dex,con,int,wis,cha", file=sys.stderr)
            return 1
        missing = [k for k in ("name", "player", "cls", "race", "hp", "ac") if getattr(args, k) is None]
        if missing:
            print(f"error: missing {', '.join('--' + ('class' if m == 'cls' else m) for m in missing)}", file=sys.stderr)
            return 1
        abilities = dict(zip(("str", "dex", "con", "int", "wis", "cha"), scores))
        chars.new(args.id, args.name, args.player, args.cls, args.race, abilities, args.hp, args.ac, args.level)
        print(f"created campaigns/{args.campaign}/characters/{args.id}.yaml and added to party")
        return validate.main()
    c = chars.get(args.id)
    pb = proficiency_bonus(c["level"])
    print(f"{c['name']}, {c['race']} {c['class']} {c['level']} (player: {c['player']})")
    print(f"HP {c['hp']['current']}/{c['hp']['max']}" + (f" +{c['hp']['temp']} temp" if c['hp'].get('temp') else "")
          + f"   AC {c['ac']}   Proficiency +{pb}")
    print("   ".join(f"{k.upper()} {v} ({modifier(v):+d})" for k, v in c["abilities"].items()))
    profs = (c.get("proficiencies") or {}).get("skills") or []
    shown = [f"{s.title()} {check_bonus(c, s)[0]:+d}" for s in SKILLS if s in [x.lower() for x in profs]]
    print("Skills: " + (", ".join(shown) or "none"))
    for a in chars.attacks(args.id):
        two = f" (two hands {a['two_handed']})" if a["two_handed"] else ""
        print(f"Attack: {a['weapon']} {a['bonus']:+d} to hit, {a['damage']} {a['damage_type']}{two}"
              + (f"  [{', '.join(a['notes'])}]" if a["notes"] else ""))
    from .equipment import entries, show_cp, wallet_cp
    inv = entries(c)
    if inv:
        print("Carrying: " + ", ".join(e["item"] + (f" x{e['qty']}" if e["qty"] > 1 else "") for e in inv))
    print(f"Purse: {show_cp(wallet_cp(c.get('money') or {}))}")
    if c.get("conditions"):
        print("Conditions: " + ", ".join(c["conditions"]))
    return 0


def cmd_build(args) -> int:
    from .builder import DEFAULT_METHOD, BuildError, Rules
    from .data import load_yaml
    repo = _repo(args)
    rules = Rules(repo.paths.root)
    if args.action == "options":
        if not (args.race and args.cls and args.background):
            print("races:       " + ", ".join(rules.races))
            print("classes:     " + ", ".join(rules.classes))
            print("backgrounds: " + ", ".join(rules.backgrounds))
            print("Add --race, --class and --background to see the choices for that combination.")
            return 0
        for ch in rules.choices(args.race, args.cls, args.background):
            print(f"{ch.id}: pick {ch.count} ({ch.label})")
            print("    " + " | ".join(map(str, ch.options)))
        return 0
    spec = load_yaml(Path(args.spec))
    spec.setdefault("method", (repo.campaign(args.campaign).get("rules") or {}).get("ability_method", DEFAULT_METHOD))
    try:
        sheet = rules.build(spec)
    except BuildError as e:
        for prob in e.problems:
            print(f"  - {prob}", file=sys.stderr)
        return 1
    Characters(repo, args.campaign).add(sheet)
    print(f"built {sheet['name']}: {sheet['race']} {sheet['class']}, HP {sheet['hp']['max']}, AC {sheet['ac']}")
    return validate.main()


def cmd_check(args) -> int:
    mode = "adv" if args.adv else "dis" if args.dis else None
    r, label = Characters(_repo(args), args.campaign).check(args.char, args.what, mode, args.why)
    print(f"{label}: {r}")
    return 0


def cmd_hp(args) -> int:
    hp = Characters(_repo(args), args.campaign).adjust_hp(args.char, args.delta)
    print(f"{args.char}: HP {hp['current']}" + (f" +{hp['temp']} temp" if hp.get("temp") else ""))
    return 0


def _row(enc: Encounter, c: dict, current: bool) -> str:
    hp = enc.hp_of(c)
    hp_s = f"{hp['current']}/{hp['max']}" + (f"+{hp['temp']}" if hp.get("temp") else "")
    conds = ", ".join(x["name"] + (f" ({x['rounds']})" if x.get("rounds") else "") for x in c["conditions"])
    status = "" if c.get("status", "up") == "up" else f"  [{c['status']}]"
    return (f"{'>' if current else ' '} {c['init']:>3}  {c['key']:<28} HP {hp_s:<9} AC {c['ac']}"
            f"{status}{'  ' + conds if conds else ''}")


def cmd_encounter(args) -> int:
    enc = Encounter(_repo(args), args.campaign)
    a = args.action
    if a == "start":
        n = enc.start(args.name)
        print(f"encounter {n} started. Add combatants, then: dm encounter next {args.campaign}")
        return 0
    if a == "end":
        path, downed = enc.end()
        print(f"encounter saved to {path}")
        for nid in downed:
            print(f"  {nid} is down. If they died, record it: dm npc {args.campaign} {nid} dead")
        return 0
    if a == "add":
        if args.kind == "party":
            added = enc.add_party()
        elif args.kind == "creature":
            added = enc.add_creature(args.ref, args.count, args.init)
        elif args.kind == "pc":
            added = [enc.add_pc(args.ref, args.init)]
        elif args.kind == "npc":
            added = [enc.add_npc(args.ref, args.init, args.hp, args.ac)]
        elif args.kind == "template":
            sid, _, key = args.ref.partition(":")
            if not key:
                print("error: template is <scenario>:<template>, e.g. 1:security", file=sys.stderr)
                return 1
            added = enc.add_template(int(sid), key, args.count, args.init, args.hp, args.ac)
        else:
            if args.hp is None or args.ac is None:
                print("error: custom combatants need --hp and --ac", file=sys.stderr)
                return 1
            added = enc.add_group(args.ref, args.count, args.dex, args.hp, args.ac, "custom", None, args.init)
        for c in added:
            print(f"added {c['key']} (initiative {c['init']}, AC {c['ac']}, HP {enc.hp_of(c)['max']})")
        return 0
    if a == "next":
        t = enc.next_turn()
        c = t["combatant"]
        print(f"Round {t['round']}: {c['name']}'s turn" + (f" ({', '.join(t['expired'])} ended)" if t["expired"] else ""))
        if c["kind"] == "pc" and enc.hp_of(c)["current"] == 0:
            print(f"  {c['name']} is at 0 HP: roll a death save")
        return 0
    st = enc.state()
    print(f"{st['name']}, round {st['round']}")
    for i, c in enumerate(st["combatants"]):
        print(_row(enc, c, st["round"] > 0 and i == st["turn"]))
    return 0


def cmd_attack(args) -> int:
    mode = "adv" if args.adv else "dis" if args.dis else None
    enc = Encounter(_repo(args), args.campaign)
    bonus, damage = args.bonus, args.damage
    if args.weapon:  # a party member's weapon: numbers come from the sheet
        me = next((c for c in enc.state()["combatants"] if c["key"] == args.attacker), None)
        if not me or me["kind"] != "pc":
            raise ValueError("--weapon works for party members in the encounter")
        a = Characters(_repo(args), args.campaign)._weapon(me["ref"], args.weapon)
        Characters(_repo(args), args.campaign).spend_ammo(me["ref"], args.weapon)
        bonus = a["bonus"] if bonus is None else bonus
        damage = damage or (a["two_handed"] if args.two_handed and a["two_handed"] else a["damage"])
    if bonus is None or not damage:
        raise ValueError("give --bonus and --damage, or --weapon for a party member")
    r = enc.attack(args.attacker, args.target, bonus, damage, mode)
    line = f"{r['roll']} vs AC {r['ac']}: "
    if r["crit"]:
        line += "CRITICAL HIT. "
    elif r["natural"] == 1:
        line += "natural 1, miss."
    line += (f"hit for {r['damage']} ({r['damage_roll']}). {args.target} at {r['hp']['current']} HP"
             if r["hit"] else ("" if r["natural"] == 1 else "miss."))
    print(line)
    return 0


def cmd_item(args) -> int:
    from .equipment import show_cp
    chars = Characters(_repo(args), args.campaign)
    if args.cmd == "give":
        chars.give(args.char, args.item, args.qty)
        print(f"{args.char} gets {args.item} x{args.qty}")
    elif args.cmd == "take":
        chars.take(args.char, args.item, args.qty)
        print(f"{args.char} loses {args.item} x{args.qty}")
    else:
        paid, _ = chars.buy(args.char, args.item, args.qty, _price(args.price) if args.price else None)
        print(f"{args.char} buys {args.item} x{args.qty} for {show_cp(paid)}")
    return 0


def _price(text: str) -> int:
    from .equipment import cost_cp
    parts = text.split()
    cps = [cost_cp(f"{parts[i]} {parts[i + 1]}") for i in range(0, len(parts) - 1, 2)] if len(parts) % 2 == 0 else [None]
    if not parts or None in cps:
        raise ValueError("write amounts like '5 gp' or '1 gp 5 sp'")
    return sum(cps)


def cmd_money(args) -> int:
    from .equipment import show_cp, wallet_cp
    chars = Characters(_repo(args), args.campaign)
    cp = _price(args.amount)
    if args.cmd == "earn":
        parts = args.amount.split()
        purse = chars.earn(args.char, {parts[i + 1]: int(parts[i]) for i in range(0, len(parts), 2)})
    else:
        purse = chars.spend(args.char, cp, args.why)
    print(f"{args.char} {'gets' if args.cmd == 'earn' else 'pays'} {show_cp(cp)}; purse now {show_cp(wallet_cp(purse))}")
    return 0


def cmd_cast(args) -> int:
    for line in Characters(_repo(args), args.campaign).cast(args.char, " ".join(args.spell), args.slot, args.ritual):
        line = line.replace("**", "").replace("  \n", " ")
        print(line)
    return 0


def cmd_rest(args) -> int:
    from . import levelling as L
    chars = Characters(_repo(args), args.campaign)
    out = L.short_rest(chars, args.char, args.dice) if args.kind == "short" else L.long_rest(chars, args.char)
    print(f"{args.kind} rest: {out}")
    return 0


def cmd_levelup(args) -> int:
    from . import levelling as L
    asi = {}
    for x in args.asi or []:
        k, _, v = x.partition("=")
        asi[k.lower()] = int(v or 1)
    out = L.level_up(Characters(_repo(args), args.campaign), args.char, args.roll, asi, args.subclass,
                     args.cantrips, args.spells, args.expertise)
    print(f"now level {out['level']} (+{out['hp_gain']} HP)" + (f"; gains {', '.join(out['features'])}" if out["features"] else ""))
    return 0


def cmd_use(args) -> int:
    from . import levelling as L
    out = L.use_feature(Characters(_repo(args), args.campaign), args.char, " ".join(args.feature), -1 if args.undo else 1)
    print(f"{out['max'] - out['used']} of {out['max']} left")
    return 0


def cmd_deathsave(args) -> int:
    r, state = Characters(_repo(args), args.campaign).death_save(args.char)
    print(f"{r} · {state}")
    return 0


def cmd_damage(sign):
    def run(args) -> int:
        hp = Encounter(_repo(args), args.campaign).apply(args.target, sign * args.amount)
        print(f"{args.target}: {hp['current']}/{hp['max']} HP")
        return 0
    return run


def cmd_condition(args) -> int:
    conds = Encounter(_repo(args), args.campaign).condition(args.target, args.condition, args.rounds, args.clear)
    print(f"{args.target}: " + (", ".join(c["name"] for c in conds) or "no conditions"))
    return 0


def cmd_status(args) -> int:
    Encounter(_repo(args), args.campaign).set_status(args.target, args.status)
    print(f"{args.target}: {args.status}")
    return 0


def cmd_app(args) -> int:
    import os
    import subprocess
    from .net import lan_ip
    from .paths import find_root
    try:
        import streamlit  # noqa: F401
    except ImportError:
        print('error: the app needs Streamlit. Install it with: pip install -e ".[app]"', file=sys.stderr)
        return 1
    root = find_root()

    def server(script: str, port: int, address: str, env: dict) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", str(root / "app" / script), "--server.port", str(port),
             "--server.address", address, "--server.headless", "true", "--browser.gatherUsageStats", "false",
             "--client.toolbarMode", "viewer"], env=env)

    env = dict(os.environ, DM_ROOT=str(root))
    procs = []
    if args.players:
        url = f"http://{lan_ip()}:{args.player_port}"
        env["DM_PLAYER_URL"] = url
        procs.append(server("player.py", args.player_port, "0.0.0.0", env))
        print(f"Player view: {url}  (players open this on their phones, same Wi-Fi)")
        try:  # a QR code in the terminal saves typing the address
            import segno
            segno.make(url).terminal(compact=True)
        except Exception:
            pass
    procs.append(server("dm.py", args.port, "localhost", env))
    print(f"DM view:     http://localhost:{args.port}  (this computer only)")
    if args.agent:
        procs.append(subprocess.Popen([sys.executable, "-m", "dmkit.agent", "--port", str(args.agent_port)],
                                      env=env, cwd=str(root)))
        print(f"Agent:       http://localhost:{args.agent_port}  (this computer only, for an AI DM)")
    print("Ctrl+C to stop")
    try:
        return max(p.wait() for p in procs)
    except KeyboardInterrupt:
        for p in procs:
            p.terminate()
        return 0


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
    cm = c.add_parser("mode", help="who runs the game: ai (Claude, through the agent endpoint) or human")
    cm.add_argument("id")
    cm.add_argument("mode", choices=["ai", "human"])
    cm.set_defaults(fn=cmd_campaign_mode)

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

    te = sub.add_parser("tell", help="post to the players' story feed: your own text, or a task's text verbatim")
    te.add_argument("campaign")
    te.add_argument("text", nargs="*", help="the rest of the line; quotes are optional")
    te.add_argument("--scenario", type=int)
    te.add_argument("--task", type=int)
    te.add_argument("--part", choices=PARTS, default="events")
    te.add_argument("--line", type=int, help="post one paragraph (0-based) instead of all")
    te.set_defaults(fn=cmd_tell)

    so = sub.add_parser("story", help="show what players see in the story feed, or retract a post")
    so.add_argument("campaign")
    so.add_argument("--retract", type=int, metavar="ID")
    so.set_defaults(fn=cmd_story)

    ch = sub.add_parser("character", help="create, list, or show player characters")
    ch.add_argument("action", choices=["new", "list", "show"])
    ch.add_argument("campaign")
    ch.add_argument("id", nargs="?")
    ch.add_argument("--name")
    ch.add_argument("--player")
    ch.add_argument("--class", dest="cls")
    ch.add_argument("--race")
    ch.add_argument("--abilities", help="six scores: str,dex,con,int,wis,cha")
    ch.add_argument("--hp", type=int)
    ch.add_argument("--ac", type=int)
    ch.add_argument("--level", type=int, default=1)
    ch.set_defaults(fn=cmd_character)

    bd = sub.add_parser("build", help="build a character from the Player's Handbook data")
    bd.add_argument("action", choices=["options", "character"])
    bd.add_argument("campaign", nargs="?")
    bd.add_argument("spec", nargs="?", help="YAML file: name, player, race, class, background, base, picks")
    bd.add_argument("--race")
    bd.add_argument("--class", dest="cls")
    bd.add_argument("--background")
    bd.set_defaults(fn=cmd_build)

    ck = sub.add_parser("check", help="roll a check or save from a character's sheet")
    ck.add_argument("campaign")
    ck.add_argument("char")
    ck.add_argument("what", help="ability (dex), skill (stealth), or save ('dex save')")
    g = ck.add_mutually_exclusive_group()
    g.add_argument("--adv", action="store_true")
    g.add_argument("--dis", action="store_true")
    ck.add_argument("--why")
    ck.set_defaults(fn=cmd_check)

    hp = sub.add_parser("hp", help="damage (negative) or heal (positive) a character")
    hp.add_argument("campaign")
    hp.add_argument("char")
    hp.add_argument("delta", type=int)
    hp.set_defaults(fn=cmd_hp)

    en = sub.add_parser("encounter", help="run a fight: start, add, next, show, end")
    en.add_argument("action", choices=["start", "add", "next", "show", "end"])
    en.add_argument("campaign")
    en.add_argument("kind", nargs="?", choices=["party", "pc", "creature", "npc", "template", "custom"], help="for add")
    en.add_argument("ref", nargs="?", help="character id, creature (wolf, goblin...), NPC id, <scenario>:<template>, or a name")
    en.add_argument("--name", help="encounter name (start)")
    en.add_argument("--init", type=int, help="use this initiative instead of rolling")
    en.add_argument("--count", type=int, default=1)
    en.add_argument("--hp", type=int)
    en.add_argument("--ac", type=int)
    en.add_argument("--dex", type=int, default=10, help="DEX score for custom combatants")
    en.set_defaults(fn=cmd_encounter)

    ca = sub.add_parser("cast", help="cast a spell a character knows: spends a slot, rolls attack and damage")
    ca.add_argument("campaign")
    ca.add_argument("char")
    ca.add_argument("spell", nargs="+")
    ca.add_argument("--slot", type=int, help="slot level (default: the lowest that works)")
    ca.add_argument("--ritual", action="store_true", help="cast as a ritual, without a slot")
    ca.set_defaults(fn=cmd_cast)

    rs = sub.add_parser("rest", help="short rest (spend hit dice) or long rest for a character")
    rs.add_argument("campaign")
    rs.add_argument("char")
    rs.add_argument("kind", choices=["short", "long"])
    rs.add_argument("--dice", type=int, default=0, help="hit dice to spend on a short rest")
    rs.set_defaults(fn=cmd_rest)

    lu = sub.add_parser("levelup", help="take a character up one level")
    lu.add_argument("campaign")
    lu.add_argument("char")
    lu.add_argument("--roll", action="store_true", help="roll hit points instead of taking the average")
    lu.add_argument("--asi", nargs="*", help="ability increases, e.g. str=2 or dex=1 con=1")
    lu.add_argument("--subclass", help="when the level brings one, e.g. 'Champion'")
    lu.add_argument("--spells", nargs="*", default=[])
    lu.add_argument("--cantrips", nargs="*", default=[])
    lu.add_argument("--expertise", nargs="*", default=[])
    lu.set_defaults(fn=cmd_levelup)

    us = sub.add_parser("use", help="use a limited feature (Rage, Second Wind...)")
    us.add_argument("campaign")
    us.add_argument("char")
    us.add_argument("feature", nargs="+")
    us.add_argument("--undo", action="store_true")
    us.set_defaults(fn=cmd_use)

    dsv = sub.add_parser("deathsave", help="roll a death save for a character at 0 HP")
    dsv.add_argument("campaign")
    dsv.add_argument("char")
    dsv.set_defaults(fn=cmd_deathsave)

    at = sub.add_parser("attack", help="roll an attack and apply damage on a hit")
    at.add_argument("campaign")
    at.add_argument("attacker")
    at.add_argument("target")
    at.add_argument("--bonus", type=int, help="attack bonus (worked out from the sheet with --weapon)")
    at.add_argument("--damage", help="damage dice, e.g. 1d8+3 (doubled on a crit)")
    at.add_argument("--weapon", help="a party member's carried weapon; fills in bonus and damage")
    at.add_argument("--two-handed", action="store_true", help="versatile weapon held in two hands")
    ag = at.add_mutually_exclusive_group()
    ag.add_argument("--adv", action="store_true")
    ag.add_argument("--dis", action="store_true")
    at.set_defaults(fn=cmd_attack)

    for name, help_ in (("give", "add items to a character (no cost)"), ("take", "remove items from a character"),
                        ("buy", "buy items at the Player's Handbook price, or --price")):
        x = sub.add_parser(name, help=help_)
        x.add_argument("campaign")
        x.add_argument("char")
        x.add_argument("item")
        x.add_argument("--qty", type=int, default=1)
        if name == "buy":
            x.add_argument("--price", help="price for the lot, e.g. '3 gp 5 sp'")
        x.set_defaults(fn=cmd_item)
    for name, help_ in (("earn", "give a character coins, e.g. '10 gp 5 sp'"),
                        ("pay", "a character pays an amount, making change")):
        x = sub.add_parser(name, help=help_)
        x.add_argument("campaign")
        x.add_argument("char")
        x.add_argument("amount")
        x.add_argument("--why")
        x.set_defaults(fn=cmd_money)

    for name, sign, help_ in (("damage", -1, "damage a combatant"), ("heal", 1, "heal a combatant")):
        x = sub.add_parser(name, help=help_)
        x.add_argument("campaign")
        x.add_argument("target")
        x.add_argument("amount", type=int)
        x.set_defaults(fn=cmd_damage(sign))

    co = sub.add_parser("condition", help="add or clear a condition, optionally for N rounds")
    co.add_argument("campaign")
    co.add_argument("target")
    co.add_argument("condition")
    co.add_argument("--rounds", type=int)
    co.add_argument("--clear", action="store_true")
    co.set_defaults(fn=cmd_condition)

    stt = sub.add_parser("status", help="mark a combatant up, down, dead, or fled")
    stt.add_argument("campaign")
    stt.add_argument("target")
    stt.add_argument("status", choices=["up", "down", "dead", "fled"])
    stt.set_defaults(fn=cmd_status)

    ap = sub.add_parser("app", help="open the DM view; --players also serves the player view to phones")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--players", action="store_true", help="also serve the player view on the home network")
    ap.add_argument("--player-port", type=int, default=8502)
    ap.add_argument("--agent", action="store_true", help="also serve the agent endpoint for an AI DM (this computer only)")
    ap.add_argument("--agent-port", type=int, default=8503)
    ap.set_defaults(fn=cmd_app)

    ag = sub.add_parser("agent", help="serve the agent endpoint an AI DM uses (this computer only)")
    ag.add_argument("--port", type=int, default=8503)
    ag.set_defaults(fn=cmd_agent)

    lo = sub.add_parser("lore", help="apply an approved lore delta to canon")
    lo.add_argument("action", choices=["apply"])
    lo.add_argument("campaign")
    lo.add_argument("delta", help="delta number, e.g. 0001")
    lo.set_defaults(fn=cmd_lore)
    return p


COMMON = """Common commands:
  dm app --players                  start the DM view and the player view
  dm app --players --agent          ...and the endpoint an AI DM uses
  dm campaign mode <name> ai        let Claude run this campaign (human: you run it)
  dm campaign new <name>            make a campaign
  dm session start <campaign>       open a session (rolling starts)
  dm tell <campaign> The door opens.   post to the players' story feed
  dm character show <campaign> <id>
  dm validate                       check all the data
Run "dm -h" for every command, or "dm <command> -h" for one."""


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(COMMON)
        return 0
    args = build().parse_args(argv)
    try:
        return args.fn(args) or 0
    except (SessionError, lore.LoreError, CombatError, KeyError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
