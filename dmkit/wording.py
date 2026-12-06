"""Plain-English wording for rolls and stats, for screens players read.

The dice log keeps its exact form (expression, faces, total) for replay; this only
changes how a roll is said on screen.
"""
from __future__ import annotations

from .equipment import nice

ABILITY_NAMES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
                 "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}


def signed(n: int) -> str:
    return f"+{n}" if n >= 0 else f"−{abs(n)}"


def ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def check_name(what: str) -> str:
    """'dex save' -> 'Dexterity save', 'str' -> 'Strength check', 'sleight of hand' -> 'Sleight of Hand check'."""
    w = what.strip().lower()
    if w.endswith(" save"):
        return f"{ABILITY_NAMES.get(w[:-5].strip(), w[:-5].upper())} save"
    if w in ABILITY_NAMES:
        return f"{ABILITY_NAMES[w]} check"
    return f"{nice(w)} check"


def _and(items: list) -> str:
    items = [str(i) for i in items]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _parts(r) -> tuple[str, int, list, list, int]:
    """Works on a dice.Roll or a logged roll event."""
    if isinstance(r, dict):
        dice, kept, total = r.get("dice") or [], r.get("kept") or [], r["total"]
        mod = total - sum(sum(k) for k in kept) if kept else 0
        return r.get("expr", ""), total, dice, kept, mod
    return r.expr, r.total, r.dice, r.kept, r.modifier


def how(r) -> str:
    """'rolled 14 and 6 with advantage, kept 14, plus 3'."""
    expr, _, dice, kept, mod = _parts(r)
    bits = []
    for d, k in zip(dice, kept):
        if len(d) == 2 and len(k) == 1 and "d20" in expr.replace("2d20", "d20"):
            word = "advantage" if k[0] == max(d) else "disadvantage"
            if d[0] == d[1]:
                word = "advantage" if expr.rstrip().endswith("adv") or "kh" in expr else "disadvantage"
            bits.append(f"rolled {d[0]} and {d[1]} with {word}, kept {k[0]}")
        else:
            bits.append(f"rolled {_and(d)}")
    text = "; ".join(bits) or "no dice"
    if mod:
        text += f", {'plus' if mod > 0 else 'minus'} {abs(mod)}"
    return text


def natural(r) -> str:
    expr, _, dice, kept, _ = _parts(r)
    if dice and "d20" in expr and len(kept[0]) == 1:
        if kept[0][0] == 20:
            return "Natural 20!"
        if kept[0][0] == 1:
            return "Natural 1."
    return ""


def say(label: str, r) -> str:
    """'Stealth check: **15**. You rolled 12, plus 3.'"""
    _, total, _, _, _ = _parts(r)
    nat = natural(r)
    return f"{label}: **{total}**" + (f" · {nat}" if nat else "") + f"  \n{how(r).capitalize()}."


def reason_phrase(reason: str | None) -> str:
    """Turn a logged reason ('DEX save', 'Stealth', 'longsword attack') into words for the table feed."""
    if not reason:
        return ""
    r = reason.strip()
    head, _, rest = r.partition(" ")
    if head.lower() in ABILITY_NAMES and rest in ("save", "check"):
        r = f"{ABILITY_NAMES[head.lower()]} {rest}"
    elif r.lower() in {s for s in _skills()}:
        r = f"{nice(r.lower())} check"
    elif r.lower().endswith((" attack", " damage", " healing")) or " dart " in r.lower():
        first, _, tail = r.partition(" ")
        r = (nice(first) if first.islower() else first) + (" " + tail if tail else "")
    else:
        r = r[:1].upper() + r[1:]
    return r


def _skills():
    from .characters import SKILLS
    return SKILLS


def feed_line(e: dict) -> str:
    """'Brandon · Stealth check · **15**' for the table's roll list."""
    what = reason_phrase(e.get("reason")) or e.get("expr", "a roll")
    mode = " with advantage" if str(e.get("expr", "")).endswith("adv") else \
        " with disadvantage" if str(e.get("expr", "")).endswith("dis") else ""
    return f"**{e.get('who') or 'Someone'}** · {what}{mode} · **{e['total']}**"


def death_state(state: str) -> str:
    return {"dead": "three failures. You have died.", "stable": "three successes. You're stable.",
            "back up with 1 HP": "a natural 20! You're back up with 1 HP."}.get(state, state)
