"""Equipment from rules/phb/equipment.yaml: real items behind generic picks, armor class,
weapon attacks, and coins.

Inventory entries on a sheet are {"item": name, "qty": n}. Older sheets may hold plain
strings like "javelin x4"; entries() reads both.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from .characters import modifier, proficiency_bonus

COINS = ("cp", "sp", "ep", "gp", "pp")
AMMO = {"shortbow": "arrow", "longbow": "arrow", "light crossbow": "crossbow bolt", "hand crossbow": "crossbow bolt",
        "heavy crossbow": "crossbow bolt", "sling": "sling bullet", "blowgun": "blowgun needle"}
CP = {"cp": 1, "sp": 10, "ep": 50, "gp": 100, "pp": 1000}


@dataclass
class Slot:
    """One pick to make inside a generic item, e.g. the weapon in "martial weapon and shield"."""
    label: str
    options: list[str]


def _clean(name: str) -> str:
    return re.sub(r"\s+", " ", str(name).replace("''", "'").strip().lower())


def parse_item(x) -> tuple[str, int]:
    """'javelin x4', {'javelin': 4} or 'javelin' -> ('javelin', 4 or 1)."""
    if isinstance(x, dict):
        (k, v), = x.items()
        return _clean(k), int(v)
    m = re.fullmatch(r"(.+?) x(\d+)", _clean(x))
    return (m[1], int(m[2])) if m else (_clean(x), 1)


SMALL_WORDS = {"and", "or", "of", "for", "the", "a", "an", "to", "in", "on", "with"}


def nice(text: str) -> str:
    """Title case that leaves apostrophes, quantities and small words alone: "explorer's pack" -> "Explorer's Pack"."""
    words = str(text).split(" ")
    out, depth = [], 0
    for i, w in enumerate(words):
        inside = depth > 0 or w.startswith("(")  # "rations (1 day)": leave what's in brackets alone
        depth += w.count("(") - w.count(")")
        if inside or re.fullmatch(r"x\d+", w) or (i and w in SMALL_WORDS):
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def cost_cp(text: str | None) -> int | None:
    m = re.fullmatch(r"\s*(\d+)\s*(cp|sp|ep|gp|pp)\s*", str(text or ""))
    return int(m[1]) * CP[m[2]] if m else None


def show_cp(cp: int) -> str:
    """1550 -> '15 gp 5 sp'."""
    parts = []
    for coin in ("gp", "sp", "cp"):
        n, cp = divmod(cp, CP[coin])
        if n:
            parts.append(f"{n} {coin}")
    return " ".join(parts) or "0 cp"


class Catalog:
    def __init__(self, root: Path):
        data = yaml.safe_load((Path(root) / "rules" / "phb" / "equipment.yaml").read_text(encoding="utf-8"))
        self.weapons: dict = data["weapons"]
        self.armor: dict = data["armor"]
        self.packs: dict = data["packs"]
        self.instruments: dict = data["instruments"]
        self.tools: dict = data["artisan's tools"]
        self.gear: dict = data["gear"]
        self.aliases: dict = data.get("aliases") or {}

    # ---------- names ----------
    def canon(self, name: str) -> str:
        n = _clean(name)
        return self.aliases.get(n, n)

    def kind(self, name: str) -> str | None:
        n = self.canon(name)
        for k, table in (("weapon", self.weapons), ("armor", self.armor), ("pack", self.packs),
                         ("instrument", self.instruments), ("tool", self.tools), ("gear", self.gear)):
            if n in table:
                return k
        return None

    def names(self) -> list[str]:
        """Every catalog item, for an 'add item' picker."""
        return sorted({*self.weapons, *self.armor, *self.instruments, *self.tools, *self.gear})

    def price(self, name: str) -> tuple[int, int] | None:
        """(cost in cp, units it buys), or None when the catalog has no price."""
        n = self.canon(name)
        for table in (self.weapons, self.armor, self.packs, self.instruments, self.tools, self.gear):
            if n in table:
                cp = cost_cp(table[n].get("cost"))
                return (cp, int(table[n].get("per", 1))) if cp is not None else None
        return None

    def describe(self, name: str) -> str:
        """Short stats for a picker: '1d8 slashing · versatile 1d10' or 'AC 11 + DEX'."""
        n = self.canon(name)
        if n in self.weapons:
            w = self.weapons[n]
            props = [p if p != "versatile" else f"versatile {w['versatile']}" for p in w.get("properties") or []]
            if w.get("range"):
                props.append(f"range {w['range']}")
            dmg = f"{w['damage']} {w['damage_type']}" if w["damage"] != "0" else "no damage"
            return " · ".join([dmg] + props)
        if n in self.armor:
            a = self.armor[n]
            if a["category"] == "shield":
                return "+2 AC"
            dex = "" if a.get("dex_max") == 0 else " + DEX" if a.get("dex_max") is None else f" + DEX (max {a['dex_max']})"
            return f"AC {a['ac']}{dex}" + (" · stealth disadvantage" if a.get("stealth") else "")
        if n in self.packs:
            return ", ".join(f"{k}" + (f" x{v}" if v > 1 else "") for k, v in self.packs[n]["contents"].items())
        return ""

    def label(self, text) -> str:
        """A picker label with stats for any equipment line, generic ones included.

        'handaxe x2' -> 'Handaxe x2 (1d6 slashing · light · thrown · range 20/60)'
        'any simple weapon' -> 'Any Simple Weapon (pick one of 14 next)'
        'leather armor + longbow + arrows x20' -> each part with its stats, joined by ' + '
        """
        if isinstance(text, str) and " + " in text:
            return " + ".join(self.label(p) for p in text.split(" + "))
        name, qty = parse_item(text)
        fixed, slots = self.expand(text)
        shown = nice(name) + (f" x{qty}" if qty > 1 else "")
        if slots:
            first = slots[0]
            what = f"pick {len(slots) if len(slots) > 1 else 'one'} of {len(first.options)} next"
            extra = [self.describe(n) for n, _ in fixed if self.describe(n)]
            return f"{shown} ({' · '.join([what] + extra)})"
        about = self.describe(name)
        if not about and self.canon(name) in self.packs:
            about = "pack"
        return f"{shown} ({about})" if about else shown

    def weight(self, name: str) -> float | None:
        n = self.canon(name)
        for table in (self.weapons, self.armor):
            if n in table and table[n].get("weight") is not None:
                return float(table[n]["weight"])
        return None

    def section(self, name: str) -> str:
        """Where an item goes on the sheet: worn and wielded gear, the pack, or keepsakes."""
        k = self.kind(name)
        if k in ("weapon", "armor"):
            return "gear"
        return "pack" if k else "keepsakes"

    def weapon_list(self, category: str | None = None, wtype: str | None = None) -> list[str]:
        return [n for n, w in self.weapons.items()
                if (category is None or w["category"] == category) and (wtype is None or w["type"] == wtype)]

    # ---------- generic picks ----------
    def expand(self, text) -> tuple[list[tuple[str, int]], list[Slot]]:
        """Split an equipment line into fixed items and picks still to make.

        'martial weapon and shield' -> ([('shield', 1)], [Slot('Martial weapon', [...])])
        'martial weapons x2'        -> ([], [Slot('Martial weapon 1 of 2'), Slot('... 2 of 2')])
        'longsword'                 -> ([('longsword', 1)], [])
        'light crossbow + bolts x20' -> ([('light crossbow', 1), ('crossbow bolt', 20)], [])
        """
        if isinstance(text, str) and " + " in text:  # a bundle: "leather armor + longbow + arrows x20"
            fixed, slots = [], []
            for part in text.split(" + "):
                f, sl = self.expand(part)
                fixed += f
                slots += sl
            return fixed, slots
        name, qty = parse_item(text)
        if name == "martial weapon and shield":
            return [("shield", 1)], [Slot("Martial weapon", self.weapon_list("martial"))]
        m = re.fullmatch(r"(?:any )?(simple|martial)(?: (melee|ranged))? weapons?", name)
        if m:
            label = f"{m[1].title()}{' ' + m[2] if m[2] else ''} weapon"
            opts = self.weapon_list(m[1], m[2])
            return [], [Slot(label if qty == 1 else f"{label} {i} of {qty}", opts) for i in range(1, qty + 1)]
        if re.fullmatch(r"(?:any )?(?:other )?musical instrument(?: \(one of your choice\))?", name):
            return [], [Slot("Musical instrument", list(self.instruments))]
        if re.fullmatch(r"artisan's tools(?: \(one of your choice\))?", name):
            return [], [Slot("Artisan's tools", list(self.tools))]
        return [(self.canon(name), qty)], []

    def unpack(self, items: list[tuple[str, int]]) -> list[dict]:
        """Packs become their contents; duplicates merge. Returns inventory entries."""
        out: dict[str, int] = {}
        for name, qty in items:
            n = self.canon(name)
            if n in self.packs:
                for k, v in self.packs[n]["contents"].items():
                    out[_clean(k)] = out.get(_clean(k), 0) + int(v) * qty
            else:
                out[n] = out.get(n, 0) + qty
        return [{"item": k, "qty": v} for k, v in out.items()]

    # ---------- armor class ----------
    def armor_class(self, items, scores: dict, cls: str | None = None, unarmored: int | None = None) -> int:
        """Best armor worn plus a shield; no armor uses 10 + DEX or Unarmored Defense.

        When the inventory marks what's equipped, only equipped armor and shields count."""
        items = list(items)
        if any(isinstance(e, dict) and "equipped" in e for e in items):
            items = [e for e in items if not isinstance(e, dict) or e.get("equipped", True)]
        names = {self.canon(e["item"] if isinstance(e, dict) else parse_item(e)[0]) for e in items}
        shield = 2 if "shield" in names else 0
        dex = modifier(scores.get("dex", 10))
        best = None
        for n in names:
            a = self.armor.get(n)
            if a and a["category"] != "shield":
                d = dex if a.get("dex_max") is None else min(dex, a["dex_max"])
                if best is None or a["ac"] + d > best:
                    best = a["ac"] + d
        if best is not None:
            return best + shield
        c = (cls or "").lower()
        if unarmored:  # Draconic Resilience: 13 + DEX without armor
            return unarmored + dex + shield
        if c == "barbarian":
            return 10 + dex + modifier(scores.get("con", 10)) + shield
        if c == "monk" and not shield:
            return 10 + dex + modifier(scores.get("wis", 10))
        return 10 + dex + shield

    # ---------- attacks ----------
    def weapon_attacks_from_text(self, text: str, stats: dict, level: int | None) -> list[dict]:
        """Attacks for an NPC whose gear is prose: any catalog weapon named in it, proficient."""
        t = " " + _clean(text) + " "
        pb = proficiency_bonus(int(level or 1))
        s, d = modifier(stats.get("str", 10)), modifier(stats.get("dex", 10))
        out = []
        for n, w in sorted(self.weapons.items(), key=lambda kv: -len(kv[0])):
            if f" {n} " in t or f" {n}s " in t or f" {n}," in t or f" {n}." in t:
                if any(n in o["name"].lower() for o in out):  # "light crossbow" already covers "crossbow"
                    continue
                props = w.get("properties") or []
                mod = max(s, d) if "finesse" in props else d if w["type"] == "ranged" else s
                dmg = f"{w['damage']}{mod:+d}" if mod and "d" in w["damage"] else w["damage"]
                out.append({"name": nice(n), "bonus": mod + pb, "damage": dmg, "type": w["damage_type"],
                            "notes": f"range {w['range']}" if w.get("range") else ""})
        return out

    def proficient(self, char: dict, weapon: str) -> bool:
        w = self.weapons[weapon]
        profs = {_clean(p) for p in ((char.get("proficiencies") or {}).get("weapons") or [])}
        singular = {p[:-1] if p.endswith("s") else p for p in profs}
        return f"{w['category']} weapons" in profs or weapon in profs or weapon in singular

    def attacks(self, char: dict) -> list[dict]:
        """Attack bonus and damage for every weapon in the inventory, from the sheet's numbers."""
        ab = char["abilities"]
        pb = proficiency_bonus(char.get("level", 1))
        styles = " ".join(str(n).lower() for n in char.get("notes") or [] if str(n).lower().startswith("fighting style"))
        out = []
        inv = entries(char)
        flagged = any("equipped" in e for e in inv)
        shield = any(self.canon(e["item"]) == "shield" and (e.get("equipped", True) if flagged else True) for e in inv)
        for e in inv:
            n = self.canon(e["item"])
            w = self.weapons.get(n)
            if not w or (flagged and e.get("equipped") is False):
                continue  # stowed weapons aren't to hand
            props = w.get("properties") or []
            s, d = modifier(ab["str"]), modifier(ab["dex"])
            mod = max(s, d) if "finesse" in props else d if w["type"] == "ranged" else s
            prof = self.proficient(char, n)
            bonus = mod + (pb if prof else 0)
            if w["type"] == "ranged" and "archery" in styles:
                bonus += 2
            dmg = w["damage"]
            dmg_expr = (f"{dmg}{mod:+d}" if mod else dmg) if "d" in dmg else str(max(0, int(dmg) + mod)) if dmg != "0" else "0"
            two = f"{w['versatile']}{mod:+d}" if w.get("versatile") and not shield else None  # a shield takes a hand
            if two and not mod:
                two = w["versatile"]
            notes = [p for p in props if p not in ("versatile",)]
            if w.get("range"):
                notes.append(f"range {w['range']}")
            if not prof:
                notes.append("not proficient")
            ammo = None
            if n in AMMO:
                ammo = sum(x["qty"] for x in entries(char) if self.canon(x["item"]) == AMMO[n])
                notes.append(f"{ammo} {AMMO[n]}{'s' if ammo != 1 else ''} left")
            out.append({"weapon": n, "bonus": bonus, "damage": dmg_expr, "damage_type": w["damage_type"],
                        "two_handed": two, "notes": notes, "qty": e["qty"], "ammo": ammo})
        return out


@lru_cache(maxsize=4)
def catalog(root: str) -> Catalog:
    return Catalog(Path(root))


def entries(char: dict) -> list[dict]:
    """The sheet's inventory as {"item", "qty"} entries, whatever form it was saved in."""
    out = []
    for e in char.get("inventory") or []:
        if isinstance(e, dict) and "item" in e:
            out.append({"item": e["item"], "qty": int(e.get("qty", 1)), **({"note": e["note"]} if e.get("note") else {}),
                        **({"equipped": bool(e["equipped"])} if "equipped" in e else {})})
        else:
            name, qty = parse_item(e)
            out.append({"item": name, "qty": qty})
    return out


# ---------- coins ----------
def wallet_cp(money: dict) -> int:
    return sum(int(money.get(c, 0)) * CP[c] for c in COINS)


def pay(money: dict, cp: int) -> dict:
    """Take cp worth of coins: smallest coins first, breaking a bigger coin for change.

    Change comes back as gp, sp and cp. Returns the new purse; raises ValueError if short.
    """
    if cp > wallet_cp(money):
        raise ValueError(f"not enough money: need {show_cp(cp)}, have {show_cp(wallet_cp(money))}")
    purse = {c: int(money.get(c, 0)) for c in COINS}
    owed = cp
    while owed > 0:
        c = next(c for c in COINS if purse[c] > 0)  # smallest coin on hand
        if CP[c] <= owed:
            use = min(purse[c], owed // CP[c])
            purse[c] -= use
            owed -= use * CP[c]
        else:
            purse[c] -= 1
            change, owed = CP[c] - owed, 0
            for small in ("gp", "sp", "cp"):
                n, change = divmod(change, CP[small])
                purse[small] += n
    return purse
