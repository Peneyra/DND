"""Features with limited uses, short and long rests, and levelling up.

Features are worked out from the rules (race, class, background, subclass and level) every
time, so older sheets get them too. The sheet stores only what changes in play:
feature_uses {name: used}, hit_dice_used, slots_used, and the choices made at level up.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from .characters import ABILITIES, Characters, modifier
from .combat import HIT_DIE
from .session import Session
from .spells import clean_name, slot_totals

ASI_LEVELS = {4, 8, 12, 16, 19}
EXTRA_ASI = {"fighter": {6, 14}, "rogue": {10}}
XP_FOR_LEVEL = {2: 300, 3: 900, 4: 2700, 5: 6500, 6: 14000, 7: 23000, 8: 34000, 9: 48000, 10: 64000,
                11: 85000, 12: 100000, 13: 120000, 14: 140000, 15: 165000, 16: 195000, 17: 225000,
                18: 265000, 19: 305000, 20: 355000}
SPELLS_KNOWN = {  # Player's Handbook class tables, levels 1-20
    "bard": [4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 15, 16, 18, 19, 19, 20, 22, 22, 22],
    "sorcerer": [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 12, 13, 13, 14, 14, 15, 15, 15, 15],
    "warlock": [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15],
    "ranger": [0, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11],
}
CANTRIPS = {"bard": (2, 3, 4), "cleric": (3, 4, 5), "druid": (2, 3, 4), "sorcerer": (4, 5, 6),
            "warlock": (2, 3, 4), "wizard": (3, 4, 5)}  # at levels 1, 4 and 10


def _wis(ab): return max(1, modifier(ab.get("wis", 10)))
def _cha(ab): return max(1, modifier(ab.get("cha", 10)))


# name (lower case) -> (uses at a level, rest that restores them)
FEATURE_USES = {
    "rage": (lambda lv, ab: 2 if lv < 3 else 3 if lv < 6 else 4 if lv < 12 else 5 if lv < 17 else 6, "long"),
    "second wind": (lambda lv, ab: 1, "short"),
    "action surge": (lambda lv, ab: 1 if lv < 17 else 2, "short"),
    "channel divinity": (lambda lv, ab: 1 if lv < 6 else 2 if lv < 18 else 3, "short"),
    "bardic inspiration": (lambda lv, ab: _cha(ab), lambda lv: "short" if lv >= 5 else "long"),
    "ki": (lambda lv, ab: lv, "short"),
    "lay on hands": (lambda lv, ab: 5 * lv, "long"),
    "divine sense": (lambda lv, ab: 1 + max(0, modifier(ab.get("cha", 10))), "long"),
    "wild shape": (lambda lv, ab: 2, "short"),
    "arcane recovery": (lambda lv, ab: 1, "long"),
    "font of magic": (lambda lv, ab: lv, "long"),
    "warding flare": (lambda lv, ab: _wis(ab), "long"),
    "war priest": (lambda lv, ab: _wis(ab), "long"),
    "wrath of the storm": (lambda lv, ab: _wis(ab), "long"),
    "fey presence": (lambda lv, ab: 1, "short"),
    "tides of chaos": (lambda lv, ab: 1, "long"),
    "breath weapon": (lambda lv, ab: 1, "short"),
    "relentless endurance": (lambda lv, ab: 1, "long"),
}


@lru_cache(maxsize=4)
def _levels(root: str) -> dict:
    p = Path(root) / "rules" / "phb" / "levels.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def _key(cls) -> str:
    return str(cls or "").lower()


def hit_die(char: dict) -> int:
    return HIT_DIE.get(_key(char.get("class")), 8)


def features(rules, char: dict) -> list[dict]:
    """Every feature the character has now, with text and uses (max, used, rest) where limited."""
    cls, lv = _key(char.get("class")), int(char.get("level", 1))
    race = next((k for k, v in rules.races.items() if v["name"].lower() == str(char.get("race", "")).lower()), None)
    bg = next((k for k, v in rules.backgrounds.items() if v["name"].lower() == str(char.get("background", "")).lower()), None)
    out: list[dict] = []

    def add(name, text, source, level=1):
        if not any(f["name"].lower() == str(name).lower() for f in out):
            out.append({"name": str(name), "text": " ".join(text) if isinstance(text, list) else str(text or ""),
                        "source": source, "level": level})

    for name, text in ((rules.races.get(race) or {}).get("traits") or {}).items():
        add(name, text, rules.races[race]["name"])
    sub_label = (rules.subclasses.get(cls) or {}).get("label")
    traits = (rules.classes.get(cls) or {}).get("traits") or {}
    for name, text in (traits.items() if isinstance(traits, dict) else []):
        if name == sub_label:
            continue  # shown as the subclass's own features
        add(name, text, char.get("class", ""))
    table = _levels(str(rules.root)).get(cls) or {}
    for level in range(1, lv + 1):
        for name, text in (table.get(level) or {}).items():
            if name == "subclass":
                opt = (text.get("options") or {}).get(char.get("subclass"))
                if opt:
                    add(char["subclass"], opt, text["label"], level)
            else:
                add(name, text, char.get("class", ""), level)
    for f in char.get("features") or []:  # level 1 subclass features written by the builder
        add(f["name"], f.get("text", ""), f.get("source", ""))
    for name, text in ((rules.backgrounds.get(bg) or {}).get("traits") or {}).items():
        add(name, text, rules.backgrounds[bg]["name"])
    if lv > 5 and not any(int(k) > 5 for k in table if str(k).isdigit()):
        add("Higher-level features", "Features past 5th level aren't written up here yet; see the Player's Handbook.",
            char.get("class", ""), 6)
    used = char.get("feature_uses") or {}
    for f in out:
        rule = FEATURE_USES.get(f["name"].lower().replace("thievescant", "thieves' cant"))
        if rule:
            n, rest = rule
            f["uses"] = {"max": n(lv, char["abilities"]), "used": int(used.get(f["name"], 0)),
                         "rest": rest(lv) if callable(rest) else rest}
    return out


# ---------- using features and resting ----------
def use_feature(chars: Characters, char_id: str, name: str, amount: int = 1) -> dict:
    """Spend (amount > 0) or give back (amount < 0) uses of a limited feature."""
    from .builder import Rules
    c = chars.get(char_id)
    f = next((f for f in features(Rules(chars.repo.paths.root), c) if f["name"].lower() == name.lower()), None)
    if not f or "uses" not in f:
        raise ValueError(f"{name} doesn't have limited uses")
    left = f["uses"]["max"] - f["uses"]["used"]
    if amount > left:
        raise ValueError(f"{f['name']}: only {left} left")
    used = max(0, f["uses"]["used"] + amount)
    c.setdefault("feature_uses", {})[f["name"]] = used
    c["feature_uses"] = {k: v for k, v in c["feature_uses"].items() if v}
    chars.save(c)
    chars._log({"type": "feature", "character": char_id, "feature": f["name"], "delta": amount})
    return {"max": f["uses"]["max"], "used": used}


def short_rest(chars: Characters, char_id: str, dice: int = 0) -> dict:
    """Spend hit dice to heal, and get back short-rest features (and warlock slots)."""
    from .builder import Rules
    c = chars.get(char_id)
    lv, die = int(c.get("level", 1)), hit_die(c)
    left = lv - int(c.get("hit_dice_used", 0))
    if dice > left:
        raise ValueError(f"only {left} hit dice left")
    healed, rolls = 0, []
    session = Session(chars.repo, chars.cid)
    con = modifier(c["abilities"]["con"])
    for _ in range(dice):
        r = session.roll(f"d{die}{con:+d}" if con else f"d{die}", who=c["name"], reason="hit die (short rest)")
        healed += max(0, r.total)
        rolls.append(r.total)
    if healed:
        chars.adjust_hp(char_id, healed)
    c = chars.get(char_id)
    c["hit_dice_used"] = int(c.get("hit_dice_used", 0)) + dice
    for f in features(Rules(chars.repo.paths.root), c):
        if f.get("uses", {}).get("rest") == "short":
            (c.get("feature_uses") or {}).pop(f["name"], None)
    if _key(c.get("class")) == "warlock":
        c.pop("slots_used", None)
    chars.save(c)
    chars._log({"type": "rest", "character": char_id, "kind": "short", "healed": healed, "dice": dice})
    return {"healed": healed, "rolls": rolls, "hit_dice_left": lv - c["hit_dice_used"]}


def long_rest(chars: Characters, char_id: str) -> dict:
    """Full hit points, half your hit dice back, every feature and slot back."""
    c = chars.get(char_id)
    lv = int(c.get("level", 1))
    c["hp"]["current"], c["hp"]["temp"] = c["hp"]["max"], 0
    c["hit_dice_used"] = max(0, int(c.get("hit_dice_used", 0)) - max(1, lv // 2))
    for k in ("feature_uses", "slots_used", "death_saves", "concentrating"):
        c.pop(k, None)
    chars.save(c)
    chars._log({"type": "rest", "character": char_id, "kind": "long"})
    return {"hp": c["hp"]["current"], "hit_dice_left": lv - c["hit_dice_used"]}


# ---------- levelling up ----------
def _asi_levels(cls: str) -> set:
    return ASI_LEVELS | EXTRA_ASI.get(cls, set())


def _prepared(cls: str, abilities: dict, lv: int) -> int | None:
    if cls in ("cleric", "druid"):
        return max(1, modifier(abilities["wis"]) + lv)
    if cls == "paladin":
        return 0 if lv < 2 else max(1, modifier(abilities["cha"]) + lv // 2)
    return None


def _cantrips(cls: str, lv: int) -> int:
    t = CANTRIPS.get(cls)
    return 0 if not t else t[0] if lv < 4 else t[1] if lv < 10 else t[2]


def plan(rules, char: dict) -> dict:
    """What the next level brings and which choices it needs."""
    cls, lv = _key(char.get("class")), int(char.get("level", 1))
    if lv >= 20:
        raise ValueError(f"{char['name']} is already level 20")
    new = lv + 1
    die = hit_die(char)
    con = modifier(char["abilities"]["con"])
    bonus = int((char.get("build") or {}).get("hp_per_level_bonus", 0))
    table = _levels(str(rules.root)).get(cls) or {}
    gains = table.get(new) or {}
    sub = gains.get("subclass") if not char.get("subclass") or new == 1 else None
    book = (rules.classes.get(cls, {}).get("proficiencies") or {}).get("spells") or {}
    max_slot = max(slot_totals(cls, new) or {0: 0})
    known = {clean_name(s).lower() for s in char.get("spells") or []}
    sub_spells = {s.lower() for s in (rules.subclass_data(cls, next((k for k, v in (rules.subclasses.get(cls) or {}).get("options", {}).items()
                                                                     if v.get("name") == char.get("subclass")), None)).get("spells") or [])}
    leveled_now = [s for s in char.get("spells") or [] if clean_name(s).lower() not in sub_spells
                   and any(clean_name(s).lower() in {x.lower() for x in book.get(L) or []} for L in range(1, 10))]
    if cls in SPELLS_KNOWN:
        new_spells = SPELLS_KNOWN[cls][new - 1] - SPELLS_KNOWN[cls][lv - 1]
    elif cls == "wizard":
        new_spells = 2
    else:
        target = _prepared(cls, char["abilities"], new)
        new_spells = max(0, (target or 0) - len(leveled_now))
    spell_options = [s for L in range(1, max_slot + 1) for s in book.get(L) or [] if s.lower() not in known]
    cantrip_options = [s for s in book.get(0) or [] if s.lower() not in known]
    return {
        "level": new, "hit_die": die, "hp_average": max(1, die // 2 + 1 + con + bonus), "con": con, "hp_bonus": bonus,
        "asi": new in _asi_levels(cls),
        "subclass": sub,
        "features": [k if k != "subclass" else gains["subclass"]["label"] for k in gains]
                    or ([] if new <= 5 else ["see the Player's Handbook"]),
        "expertise": 2 if "Expertise" in gains else 0,
        "expertise_options": [s for s in (char.get("proficiencies") or {}).get("skills") or []
                              if s not in ((char.get("proficiencies") or {}).get("expertise") or [])],
        "new_cantrips": max(0, _cantrips(cls, new) - _cantrips(cls, lv)), "cantrip_options": cantrip_options,
        "new_spells": max(0, new_spells), "spell_options": spell_options, "max_slot": max_slot,
        "xp_needed": XP_FOR_LEVEL.get(new),
    }


def level_up(chars: Characters, char_id: str, roll_hp: bool = False, asi: dict | None = None,
             subclass: str | None = None, cantrips: list | None = None, spells: list | None = None,
             expertise: list | None = None) -> dict:
    """Go up one level. Checks every choice the new level needs; raises ValueError listing problems."""
    from .builder import Rules
    rules = Rules(chars.repo.paths.root)
    c = chars.get(char_id)
    p = plan(rules, c)
    problems = []
    asi = {k: int(v) for k, v in (asi or {}).items() if int(v)}
    if p["asi"]:
        if sum(asi.values()) != 2 or any(k not in ABILITIES for k in asi) or any(v not in (1, 2) for v in asi.values()):
            problems.append("ability score increase: +2 to one score or +1 to two")
        elif any(c["abilities"][k] + v > 20 for k, v in asi.items()):
            problems.append("ability scores can't go above 20")
    elif asi:
        problems.append(f"level {p['level']} has no ability score increase")
    if p["subclass"] and subclass not in (p["subclass"]["options"] or {}):
        problems.append(f"choose a {p['subclass']['label']}")
    for got, need, opts, what in ((cantrips or [], p["new_cantrips"], p["cantrip_options"], "cantrip"),
                                  (spells or [], p["new_spells"], p["spell_options"], "spell")):
        if len(got) != need:
            problems.append(f"pick {need} new {what}{'s' if need != 1 else ''} (you picked {len(got)})")
        bad = [x for x in got if x not in opts]
        if bad:
            problems.append(f"{', '.join(bad)} can't be learned at this level")
    expertise = list(expertise or [])
    if len(expertise) != p["expertise"]:
        problems.append(f"pick {p['expertise']} skills for Expertise (you picked {len(expertise)})")
    if [x for x in expertise if x not in p["expertise_options"]]:
        problems.append("Expertise must be in skills you're already proficient in")
    if problems:
        raise ValueError("; ".join(problems))

    old_con = modifier(c["abilities"]["con"])
    for k, v in asi.items():
        c["abilities"][k] += v
    con_gain = modifier(c["abilities"]["con"]) - old_con
    if roll_hp:
        r = Session(chars.repo, chars.cid).roll(f"d{p['hit_die']}", who=c["name"], reason=f"hit points for level {p['level']}")
        gain = max(1, r.total + modifier(c["abilities"]["con"]) + p["hp_bonus"])
    else:
        gain = max(1, p["hit_die"] // 2 + 1 + modifier(c["abilities"]["con"]) + p["hp_bonus"])
    gain += con_gain * (p["level"] - 1)  # a higher CON raises hit points for every earlier level too
    c["level"] = p["level"]
    c["hp"]["max"] += gain
    c["hp"]["current"] += gain
    if subclass:
        c["subclass"] = subclass
    if expertise:
        c["proficiencies"]["expertise"] = list((c["proficiencies"].get("expertise") or [])) + expertise
    c["spells"] = list(c.get("spells") or []) + list(cantrips or []) + list(spells or [])
    c.setdefault("levels", []).append({"level": p["level"], "hp": gain, **({"asi": asi} if asi else {}),
                                       **({"subclass": subclass} if subclass else {})})
    chars.save(c)
    if {"dex", "con", "wis"} & set(asi):
        chars.recalc_ac(char_id)
    chars._log({"type": "level_up", "character": char_id, "level": p["level"], "hp": gain})
    return {"level": p["level"], "hp_gain": gain, "features": p["features"]}
