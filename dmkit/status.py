"""A plain-text snapshot of the table, rewritten on every event.

campaigns/<id>/table-status.md (ignored by git) lets someone without the app open, such as
Claude reading the folder, see where the game stands: session, fight, party and recent story.
"""
from __future__ import annotations

from .data import Repo


def write(repo: Repo, cid: str) -> None:
    from .characters import Characters
    from .combat import Encounter
    from .session import Session, describe
    from .story import Story
    camp = repo.campaign(cid)
    lines = [f"# Table status: {cid}", ""]
    n = camp.get("current_session")
    lines.append(f"Session {n} open" if n else "No session open")
    chars = Characters(repo, cid)
    lines += ["", "## Party"]
    for p in camp.get("party") or []:
        if p in chars.ids():
            c = chars.get(p)
            hp = c["hp"]
            conds = f", {', '.join(c['conditions'])}" if c.get("conditions") else ""
            lines.append(f"- {c['name']} ({str(c['class']).title()} {c['level']}, {c['player']}): HP {hp['current']}/{hp['max']}"
                         + (f" +{hp['temp']} temp" if hp.get("temp") else "") + f", AC {c['ac']}{conds}")
    enc = Encounter(repo, cid)
    if enc.active():
        st = enc.state()
        lines += ["", f"## Fight: {st['name']}, round {st['round']}"]
        for i, c in enumerate(st["combatants"]):
            hp = enc.hp_of(c)
            mark = "▶ " if st["round"] > 0 and i == st["turn"] else ""
            lines.append(f"- {mark}{c['init']} {c['name']}: {hp['current']}/{hp['max']} HP, AC {c['ac']}, {c.get('status', 'up')}")
    if n:
        lines += ["", "## Told to the table (latest)"] + [f"- {e['text']}" for e in Story(repo, cid).entries()[-5:]]
        lines += ["", "## Log (latest)"] + [f"- {describe(e)}" for e in Session(repo, cid).events()[-10:]]
    (repo.paths.campaign(cid) / "table-status.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
