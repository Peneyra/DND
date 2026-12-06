"""Spells: details from rules/phb/spells.yaml, save DC and attack bonus, slots, and casting.

Slots used are stored on the sheet as `slots_used: {"1": 1}`; totals come from the class
and level, so they're never out of date. A long rest clears `slots_used`.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from .characters import modifier, proficiency_bonus

CASTING = {"bard": "cha", "cleric": "wis", "druid": "wis", "paladin": "cha", "ranger": "wis",
           "sorcerer": "cha", "warlock": "cha", "wizard": "int"}
FULL = ("bard", "cleric", "druid", "sorcerer", "wizard")
HALF = ("paladin", "ranger")

# Spell slots by character level for full casters (Player's Handbook table), slot levels 1-9.
FULL_SLOTS = {
    1: [2], 2: [3], 3: [4, 2], 4: [4, 3], 5: [4, 3, 2], 6: [4, 3, 3], 7: [4, 3, 3, 1], 8: [4, 3, 3, 2],
    9: [4, 3, 3, 3, 1], 10: [4, 3, 3, 3, 2], 11: [4, 3, 3, 3, 2, 1], 12: [4, 3, 3, 3, 2, 1],
    13: [4, 3, 3, 3, 2, 1, 1], 14: [4, 3, 3, 3, 2, 1, 1], 15: [4, 3, 3, 3, 2, 1, 1, 1],
    16: [4, 3, 3, 3, 2, 1, 1, 1], 17: [4, 3, 3, 3, 2, 1, 1, 1, 1], 18: [4, 3, 3, 3, 3, 1, 1, 1, 1],
    19: [4, 3, 3, 3, 3, 2, 1, 1, 1], 20: [4, 3, 3, 3, 3, 2, 2, 1, 1]}
# Half casters start at 2nd level and use half their level (rounded up) on the same table.
# Warlock pact magic: (number of slots, slot level).
PACT = {1: (1, 1), 2: (2, 1), 3: (2, 2), 4: (2, 2), 5: (2, 3), 6: (2, 3), 7: (2, 4), 8: (2, 4), 9: (2, 5),
        10: (2, 5), 11: (3, 5), 12: (3, 5), 13: (3, 5), 14: (3, 5), 15: (3, 5), 16: (3, 5), 17: (4, 5),
        18: (4, 5), 19: (4, 5), 20: (4, 5)}


def clean_name(name: str) -> str:
    """'dancing lights (chr)' -> 'dancing lights'; race spell notes live in parentheses."""
    return re.sub(r"\s*\(.*?\)", "", str(name)).strip()


@lru_cache(maxsize=4)
def _book(root: str) -> dict:
    p = Path(root) / "rules" / "phb" / "spells.yaml"
    data = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    return {k.lower(): {"name": k, **v} for k, v in data.items()}


def spell(root, name: str) -> dict | None:
    return _book(str(root)).get(clean_name(name).lower())


def slot_totals(cls: str, level: int) -> dict[int, int]:
    """{slot level: number of slots} for a class at a character level."""
    c = (cls or "").lower()
    level = max(1, min(20, int(level or 1)))
    if c in FULL:
        return {i + 1: n for i, n in enumerate(FULL_SLOTS[level])}
    if c in HALF:
        if level < 2:
            return {}
        return {i + 1: n for i, n in enumerate(FULL_SLOTS[(level + 1) // 2])}
    if c == "warlock":
        n, lvl = PACT[level]
        return {lvl: n}
    return {}


def casting_numbers(char: dict) -> dict | None:
    """Spell save DC and attack bonus for the character's class, or None for non-casters."""
    ab = CASTING.get(str(char.get("class", "")).lower())
    if not ab:
        return None
    mod = modifier(char["abilities"][ab])
    pb = proficiency_bonus(char.get("level", 1))
    return {"ability": ab, "mod": mod, "dc": 8 + pb + mod, "attack": pb + mod}


def cantrip_dice(dice: str, level: int) -> str:
    """Cantrip damage grows at character levels 5, 11 and 17: 1d10 -> 2d10 -> 3d10 -> 4d10."""
    n = 1 + (level >= 5) + (level >= 11) + (level >= 17)
    return re.sub(r"^(\d*)d", lambda m: f"{int(m[1] or 1) * n}d", dice)


def describe(sp: dict) -> str:
    bits = [("cantrip" if sp["level"] == 0 else f"level {sp['level']}") + f" {sp.get('school', '')}",
            sp.get("time"), sp.get("range")]
    if sp.get("concentration"):
        bits.append("concentration")
    if sp.get("ritual"):
        bits.append("ritual")
    if sp.get("damage") and sp["damage"] != "0":
        bits.append(f"{sp['damage']} {sp.get('damage_type', '')}".strip())
    if sp.get("heal"):
        bits.append(f"heals {sp['heal']}")
    if sp.get("save"):
        bits.append(f"{sp['save'].upper()} save")
    if sp.get("attack"):
        bits.append(f"{sp['attack']} spell attack")
    return " · ".join(b for b in bits if b)
