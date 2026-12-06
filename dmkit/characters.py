"""Player characters. One YAML file per character in campaigns/<id>/characters/.

Derived numbers (modifiers, proficiency bonus, skill and save bonuses) are computed,
never stored, so a sheet can't drift out of sync with its ability scores.
"""
from __future__ import annotations

from .data import Repo, load_yaml, save_yaml
from .session import Session

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")

# 5e skill -> governing ability (SRD 5.1)
SKILLS = {
    "acrobatics": "dex", "animal handling": "wis", "arcana": "int", "athletics": "str",
    "deception": "cha", "history": "int", "insight": "wis", "intimidation": "cha",
    "investigation": "int", "medicine": "wis", "nature": "int", "perception": "wis",
    "performance": "cha", "persuasion": "cha", "religion": "int", "sleight of hand": "dex",
    "stealth": "dex", "survival": "wis",
}


def modifier(score: int) -> int:
    return (score - 10) // 2


def proficiency_bonus(level: int) -> int:
    return 2 + (level - 1) // 4


def _norm(name: str) -> str:
    return name.strip().lower().replace("_", " ").replace("-", " ")


def check_bonus(char: dict, what: str) -> tuple[int, str]:
    """Bonus for an ability check, skill check, or saving throw.

    what: an ability ('dex'), a skill ('stealth'), or a save ('dex save').
    Returns (bonus, label).
    """
    w = _norm(what)
    prof = char.get("proficiencies") or {}
    pb = proficiency_bonus(char["level"])
    if w.endswith(" save"):
        ab = w[:-5].strip()
        if ab not in ABILITIES:
            raise ValueError(f"unknown save '{what}'")
        bonus = modifier(char["abilities"][ab]) + (pb if ab in (prof.get("saves") or []) else 0)
        return bonus, f"{ab.upper()} save"
    if w in ABILITIES:
        return modifier(char["abilities"][w]), f"{w.upper()} check"
    if w in SKILLS:
        skills = {_norm(s) for s in prof.get("skills") or []}
        expert = {_norm(s) for s in prof.get("expertise") or []}
        mult = 2 if w in expert else 1 if w in skills else 0
        return modifier(char["abilities"][SKILLS[w]]) + mult * pb, w.title()
    raise ValueError(f"unknown check '{what}'. Use an ability, a skill, or '<ability> save'")


class Characters:
    def __init__(self, repo: Repo, cid: str):
        self.repo = repo
        self.cid = cid
        self.dir = repo.paths.campaign(cid) / "characters"

    def ids(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.yaml"))

    def get(self, char_id: str) -> dict:
        p = self.dir / f"{char_id}.yaml"
        if not p.exists():
            raise KeyError(f"no character '{char_id}' in campaign '{self.cid}'; have {self.ids()}")
        return load_yaml(p)

    def save(self, char: dict) -> None:
        save_yaml(char, self.dir / f"{char['id']}.yaml", f"Player character in campaign {self.cid}")

    def add_to_party(self, char_id: str) -> None:
        camp = self.repo.campaign(self.cid)
        party = list(camp.get("party") or [])
        if char_id not in party:
            party.append(char_id)
            camp["party"] = party
            self.repo.save_campaign(camp)

    def add(self, sheet: dict) -> dict:
        """Save a finished sheet (e.g. from the builder) and add it to the party."""
        if (self.dir / f"{sheet['id']}.yaml").exists():
            raise RuntimeError(f"character '{sheet['id']}' already exists in campaign '{self.cid}'")
        self.save(sheet)
        self.add_to_party(sheet["id"])
        return sheet

    def new(self, char_id: str, name: str, player: str, cls: str, race: str, abilities: dict,
            hp_max: int, ac: int, level: int = 1) -> dict:
        if (self.dir / f"{char_id}.yaml").exists():
            raise RuntimeError(f"character '{char_id}' already exists")
        char = {"id": char_id, "name": name, "player": player, "class": cls, "level": level, "xp": 0,
                "race": race, "abilities": abilities, "hp": {"max": hp_max, "current": hp_max, "temp": 0},
                "ac": ac, "proficiencies": {"saves": [], "skills": []}, "inventory": [], "spells": [],
                "conditions": [], "notes": []}
        self.save(char)
        self.add_to_party(char_id)
        return char

    def check(self, char_id: str, what: str, mode: str | None = None, reason: str | None = None):
        """Roll a check in the open session, using the sheet's bonus. mode: 'adv', 'dis', or None."""
        char = self.get(char_id)
        bonus, label = check_bonus(char, what)
        expr = f"d20{bonus:+d}" + (f" {mode}" if mode else "")
        return Session(self.repo, self.cid).roll(expr, who=char["name"], reason=reason or label), label

    def adjust_hp(self, char_id: str, delta: int) -> dict:
        """Damage (negative) eats temp HP first. Healing caps at max. Logged to the session."""
        char = self.get(char_id)
        hp = char["hp"]
        hp.setdefault("temp", 0)
        was_down = hp["current"] == 0
        if delta < 0:
            absorbed = min(hp["temp"], -delta)
            hp["temp"] -= absorbed
            hp["current"] = max(0, hp["current"] + delta + absorbed)
            if was_down and delta + absorbed < 0:  # hit while down: a failed death save
                ds = char.setdefault("death_saves", {"success": 0, "fail": 0})
                ds["fail"] = min(3, ds["fail"] + 1)
        else:
            hp["current"] = min(hp["max"], hp["current"] + delta)
            if hp["current"] > 0:
                char.pop("death_saves", None)  # back on their feet
        self.save(char)
        session = Session(self.repo, self.cid)
        if session.current() is not None:  # HP can change between sessions too, e.g. a long rest
            session.log({"type": "hp", "character": char_id, "delta": delta,
                         "current": hp["current"], "temp": hp["temp"]})
        return hp

    # ---------- weapons (S30) ----------
    def _catalog(self):
        from .equipment import catalog
        return catalog(str(self.repo.paths.root))

    def attacks(self, char_id: str) -> list[dict]:
        """Every weapon carried, with attack bonus and damage worked out from the sheet."""
        return self._catalog().attacks(self.get(char_id))

    def _weapon(self, char_id: str, weapon: str) -> dict:
        name = self._catalog().canon(weapon)
        for a in self.attacks(char_id):
            if a["weapon"] == name:
                return a
        raise ValueError(f"{self.get(char_id)['name']} isn't carrying a {weapon}")

    def spend_ammo(self, char_id: str, weapon: str) -> int | None:
        """Use one arrow, bolt, bullet or needle for a ranged weapon. Returns what's left (None: no ammo needed)."""
        from .equipment import AMMO
        name = self._catalog().canon(weapon)
        if name not in AMMO:
            return None
        a = self._weapon(char_id, name)
        if not a["ammo"]:
            raise ValueError(f"{self.get(char_id)['name']} is out of {AMMO[name]}s")
        self.take(char_id, AMMO[name], 1)
        return a["ammo"] - 1

    def attack_roll(self, char_id: str, weapon: str, mode: str | None = None):
        """Roll to hit with a carried weapon (uses one piece of ammunition). mode: 'adv', 'dis', or None."""
        a = self._weapon(char_id, weapon)
        self.spend_ammo(char_id, weapon)
        expr = f"d20{a['bonus']:+d}" + (f" {mode}" if mode else "")
        return Session(self.repo, self.cid).roll(expr, who=self.get(char_id)["name"], reason=f"{a['weapon']} attack")

    def damage_roll(self, char_id: str, weapon: str, crit: bool = False, two_handed: bool = False):
        from .combat import crit_expr
        a = self._weapon(char_id, weapon)
        expr = a["two_handed"] if two_handed and a["two_handed"] else a["damage"]
        if expr in ("0",):
            raise ValueError(f"a {a['weapon']} does no damage")
        expr = crit_expr(expr) if crit else expr
        why = f"{a['weapon']} damage" + (" (critical)" if crit else "") + (" (two hands)" if two_handed else "")
        return Session(self.repo, self.cid).roll(expr, who=self.get(char_id)["name"], reason=why)

    # ---------- inventory and money (S30) ----------
    def _log(self, event: dict) -> None:
        session = Session(self.repo, self.cid)
        if session.current() is not None:  # changes between sessions are fine, just not logged
            session.log(event)

    def give(self, char_id: str, item: str, qty: int = 1, note: str | None = None) -> list[dict]:
        """Add items. Catalog names are tidied ("Daggers" -> "dagger"); anything else is kept as typed."""
        from .equipment import entries
        if qty < 1:
            raise ValueError("quantity must be at least 1")
        name = self._catalog().canon(item)
        if not name:
            raise ValueError("name the item")
        char = self.get(char_id)
        inv = entries(char)
        for e in inv:
            if e["item"] == name and e.get("note") == note:
                e["qty"] += qty
                break
        else:
            inv.append({"item": name, "qty": qty, **({"note": note} if note else {})})
        char["inventory"] = inv
        self.save(char)
        self._log({"type": "item", "character": char_id, "item": name, "delta": qty})
        return inv

    def take(self, char_id: str, item: str, qty: int = 1) -> list[dict]:
        """Remove items (used up, lost, sold, given away)."""
        from .equipment import entries
        name = self._catalog().canon(item)
        char = self.get(char_id)
        inv = entries(char)
        have = next((e for e in inv if e["item"] == name), None)
        if have is None:
            raise ValueError(f"{char['name']} has no {name}")
        if qty > have["qty"]:
            raise ValueError(f"{char['name']} has only {have['qty']} {name}")
        have["qty"] -= qty
        char["inventory"] = [e for e in inv if e["qty"] > 0]
        self.save(char)
        self._log({"type": "item", "character": char_id, "item": name, "delta": -qty})
        return char["inventory"]

    def earn(self, char_id: str, coins: dict) -> dict:
        """Add coins, e.g. {"gp": 10, "sp": 5}."""
        from .equipment import COINS
        char = self.get(char_id)
        money = {c: int((char.get("money") or {}).get(c, 0)) for c in COINS}
        for c, n in coins.items():
            if c not in COINS or int(n) < 0:
                raise ValueError(f"coins are {', '.join(COINS)}, in positive amounts")
            money[c] += int(n)
        char["money"] = money
        self.save(char)
        self._log({"type": "money", "character": char_id, "delta": {c: n for c, n in coins.items() if n}})
        return money

    def spend(self, char_id: str, cp: int, why: str | None = None) -> dict:
        """Pay an amount (in copper), making change from bigger coins."""
        from .equipment import pay
        char = self.get(char_id)
        char["money"] = pay(char.get("money") or {}, cp)
        self.save(char)
        self._log({"type": "money", "character": char_id, "spent_cp": cp, **({"reason": why} if why else {})})
        return char["money"]

    def buy(self, char_id: str, item: str, qty: int = 1, price_cp: int | None = None) -> tuple[int, list[dict]]:
        """Pay the Player's Handbook price (or price_cp for the lot) and add the items."""
        from .equipment import show_cp
        cat = self._catalog()
        if price_cp is None:
            p = cat.price(item)
            if p is None:
                raise ValueError(f"no listed price for {item}; enter a price")
            cost, per = p
            price_cp = -(-cost * qty // per)  # round up to the copper
        self.spend(char_id, price_cp, why=f"bought {item} x{qty} for {show_cp(price_cp)}")
        return price_cp, self.give(char_id, item, qty)

    def recalc_ac(self, char_id: str) -> int:
        """Armor class from the armor and shield carried now (after buying or losing armor)."""
        char = self.get(char_id)
        from .equipment import entries
        unarmored = 13 if char.get("subclass") == "Draconic Bloodline" else None
        char["ac"] = self._catalog().armor_class(entries(char), char["abilities"], char.get("class"), unarmored)
        self.save(char)
        self._log({"type": "ac", "character": char_id, "ac": char["ac"]})
        return char["ac"]

    # ---------- death saves (UX review) ----------
    def death_save(self, char_id: str):
        """Roll a death save at 0 HP: 10+ succeeds, a 1 counts twice, a 20 brings them back with 1 HP."""
        char = self.get(char_id)
        if char["hp"]["current"] > 0:
            raise ValueError(f"{char['name']} isn't at 0 HP")
        ds = char.get("death_saves") or {"success": 0, "fail": 0}
        if ds["success"] >= 3 or ds["fail"] >= 3:
            raise ValueError(f"{char['name']} is already {'stable' if ds['success'] >= 3 else 'dead'}")
        r = Session(self.repo, self.cid).roll("d20", who=char["name"], reason="death save")
        n = r.kept[0][0]
        if n == 20:
            self.adjust_hp(char_id, 1)
            return r, "back up with 1 HP"
        ds["fail" if n < 10 else "success"] += 2 if n == 1 else 1
        ds["fail"], ds["success"] = min(3, ds["fail"]), min(3, ds["success"])
        char = self.get(char_id)
        char["death_saves"] = ds
        self.save(char)
        def _n(k, one, many):
            return f"{k} {one if k == 1 else many}"
        state = "dead" if ds["fail"] >= 3 else "stable" if ds["success"] >= 3 else \
            f"{_n(ds['success'], 'success', 'successes')} and {_n(ds['fail'], 'failure', 'failures')} so far"
        self._log({"type": "death_save", "character": char_id, "roll": n, "success": ds["success"], "fail": ds["fail"]})
        return r, state

    # ---------- spells (UX review) ----------
    def slots(self, char_id: str) -> dict[int, tuple[int, int]]:
        """{slot level: (total, used)}."""
        from .spells import slot_totals
        c = self.get(char_id)
        used = {int(k): v for k, v in (c.get("slots_used") or {}).items()}
        return {lv: (n, min(n, used.get(lv, 0))) for lv, n in slot_totals(c.get("class"), c.get("level", 1)).items()}

    def use_slot(self, char_id: str, level: int, delta: int = 1) -> dict:
        """Spend (delta 1) or get back (delta -1) a spell slot."""
        totals = self.slots(char_id)
        if level not in totals:
            raise ValueError(f"no level {level} spell slots")
        total, used = totals[level]
        if delta > 0 and used >= total:
            raise ValueError(f"no level {level} slots left")
        c = self.get(char_id)
        su = {str(k): v for k, v in (c.get("slots_used") or {}).items()}
        su[str(level)] = max(0, min(total, used + delta))
        c["slots_used"] = {k: v for k, v in su.items() if v}
        self.save(c)
        self._log({"type": "slot", "character": char_id, "level": level, "delta": delta})
        return c["slots_used"]

    def cast(self, char_id: str, name: str, slot: int | None = None, ritual: bool = False) -> list[str]:
        """Cast a known spell: spends a slot (not for cantrips or rituals), rolls the attack,
        damage or healing, and notes concentration. Returns lines describing what happened."""
        from .spells import casting_numbers, cantrip_dice, clean_name, spell
        from .wording import ABILITY_NAMES, ordinal, say
        c = self.get(char_id)
        known = {clean_name(s).lower(): s for s in c.get("spells") or []}
        if clean_name(name).lower() not in known:
            raise ValueError(f"{c['name']} doesn't know {name}")
        sp = spell(self.repo.paths.root, name)
        if sp is None:
            raise ValueError(f"no details for {name} yet")
        nums = casting_numbers(c) or {"mod": 0, "dc": 10, "attack": 2}
        lines = []
        if sp["level"] > 0 and not ritual:
            lvl = slot or min((lv for lv, (t, u) in self.slots(char_id).items() if lv >= sp["level"] and u < t),
                              default=None)
            if lvl is None:
                raise ValueError(f"no spell slots left for {sp['name']}")
            if lvl < sp["level"]:
                raise ValueError(f"{sp['name']} needs a level {sp['level']} slot or higher")
            self.use_slot(char_id, lvl)
            lines.append(f"Used a {ordinal(lvl)}-level slot.")
        elif ritual and not sp.get("ritual"):
            raise ValueError(f"{sp['name']} isn't a ritual")
        session = Session(self.repo, self.cid)
        who = c["name"]
        if sp.get("attack"):
            r = session.roll(f"d20{nums['attack']:+d}", who=who, reason=f"{sp['name']} spell attack")
            lines.append(say("Spell attack", r))
        if sp.get("save"):
            lines.append(f"Targets make a {ABILITY_NAMES.get(sp['save'].lower(), sp['save'].upper())} save against DC {nums['dc']}.")
        dmg = sp.get("damage")
        if dmg and dmg not in ("0", "5") and "x(" not in dmg:
            expr = cantrip_dice(dmg, c.get("level", 1)) if sp["level"] == 0 else dmg
            d = session.roll(expr, who=who, reason=f"{sp['name']} damage")
            lines.append(say(f"{sp.get('damage_type', '').title()} damage".strip(), d))
        elif dmg and "x(" in dmg:  # magic missile: three darts
            for i in range(3):
                d = session.roll("1d4+1", who=who, reason=f"{sp['name']} dart {i + 1}")
                lines.append(f"Dart {i + 1}: **{d.total}**")
        if sp.get("heal"):
            expr = sp["heal"] + (f"{nums['mod']:+d}" if "+" not in sp["heal"] else "")
            h = session.roll(expr, who=who, reason=f"{sp['name']} healing")
            lines.append(say("Healing", h))
        if sp.get("concentration"):
            prev = c.get("concentrating")
            c = self.get(char_id)
            c["concentrating"] = sp["name"]
            self.save(c)
            lines.append("You're concentrating on it." + (f" {prev} ends." if prev and prev != sp["name"] else ""))
        self._log({"type": "cast", "character": char_id, "spell": sp["name"], "slot": slot})
        return lines or ["cast"]

    def end_concentration(self, char_id: str) -> None:
        c = self.get(char_id)
        c.pop("concentrating", None)
        self.save(c)

    # ---------- equipped gear and hit points from the console (UX review) ----------
    def equip(self, char_id: str, item: str, on: bool = True) -> int:
        """Put on or take off armor, a shield or a weapon. Wearing armor takes off other armor. Returns AC."""
        from .equipment import entries
        cat = self._catalog()
        name = cat.canon(item)
        c = self.get(char_id)
        inv = entries(c)
        if not any(e["item"] == name for e in inv):
            raise ValueError(f"{c['name']} has no {name}")
        is_body_armor = cat.kind(name) == "armor" and name != "shield"
        for e in inv:
            if e["item"] == name:
                e["equipped"] = on
            elif on and is_body_armor and cat.kind(e["item"]) == "armor" and e["item"] != "shield":
                e["equipped"] = False
            elif "equipped" not in e and cat.kind(e["item"]) in ("weapon", "armor"):
                e["equipped"] = True  # older sheets: everything counted as worn before
        c["inventory"] = inv
        self.save(c)
        self._log({"type": "equip", "character": char_id, "item": name, "on": on})
        return self.recalc_ac(char_id)

    def set_temp_hp(self, char_id: str, amount: int) -> dict:
        """Temporary hit points don't stack: keep the higher."""
        c = self.get(char_id)
        c["hp"]["temp"] = max(int(c["hp"].get("temp", 0)), int(amount))
        self.save(c)
        self._log({"type": "temp_hp", "character": char_id, "temp": c["hp"]["temp"]})
        return c["hp"]

    # ---------- housekeeping (UX review) ----------
    def edit(self, char_id: str, name: str | None = None, player: str | None = None, backstory: str | None = None) -> dict:
        c = self.get(char_id)
        if name:
            c["name"] = name.strip()
        if player:
            c["player"] = player.strip()
        if backstory is not None:
            c["backstory"] = backstory
        self.save(c)
        return c

    def retire(self, char_id: str, on: bool = True) -> None:
        """Take a character out of the party without deleting them."""
        camp = self.repo.campaign(self.cid)
        party = [p for p in camp.get("party") or [] if p != char_id]
        if not on:
            party.append(char_id)
        camp["party"] = party
        self.repo.save_campaign(camp)

    def delete(self, char_id: str) -> None:
        self.get(char_id)
        (self.dir / f"{char_id}.yaml").unlink()
        self.retire(char_id)


def passive(char: dict, skill: str) -> int:
    """Passive score: 10 + the skill's check bonus."""
    return 10 + check_bonus(char, skill)[0]
