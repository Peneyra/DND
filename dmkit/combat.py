"""Encounters: initiative, turn order, attacks, damage, conditions.

State lives in campaigns/<id>/encounter.yaml while a fight is on, and moves to
campaigns/<id>/encounters/NNNN.yaml when it ends. Every roll goes through the
session, so a whole fight replays exactly.

Player characters keep their hit points on their sheet; the encounter never
copies them. Everyone else carries hit points in the encounter file.
"""
from __future__ import annotations

import re

from .characters import Characters, modifier
from .data import Repo, load_yaml, save_yaml
from .session import Session

# Hit die by class (SRD 5.1). Used to estimate NPC hit points when none are given.
HIT_DIE = {"barbarian": 12, "fighter": 10, "paladin": 10, "ranger": 10, "bard": 8, "cleric": 8,
           "druid": 8, "monk": 8, "rogue": 8, "warlock": 8, "sorcerer": 6, "wizard": 6}


# Armor table (SRD 5.1): base AC and the cap on the Dexterity bonus (None = no cap).
ARMOR = {"padded": (11, None), "leather": (11, None), "studded leather": (12, None),
         "hide": (12, 2), "chain shirt": (13, 2), "scale mail": (14, 2), "breastplate": (14, 2),
         "half plate": (15, 2), "ring mail": (14, 0), "chain mail": (16, 0), "splint": (17, 0),
         "plate": (18, 0)}


def estimate_ac(equipment: dict | None, stats: dict, classtype: str | None = None) -> int:
    """Best match from the armor table, plus 2 for a shield.

    No armor: 10 + DEX, or Unarmored Defense for barbarians (+ CON) and monks (+ WIS, no shield).
    """
    text = " ".join(str(v) for v in (equipment or {}).values()).lower()
    dex = stats.get("dex", 10)
    shield = 2 if "shield" in text else 0
    for name in sorted(ARMOR, key=len, reverse=True):  # "studded leather" before "leather"
        if name in text:
            base, cap = ARMOR[name]
            dmod = modifier(dex) if cap is None else min(modifier(dex), cap)
            return base + dmod + shield
    cls = (classtype or "").strip().lower()
    if cls == "barbarian":
        return 10 + modifier(dex) + modifier(stats.get("con", 10)) + shield
    if cls == "monk" and not shield:
        return 10 + modifier(dex) + modifier(stats.get("wis", 10))
    return 10 + modifier(dex) + shield


class CombatError(RuntimeError):
    pass


def creatures(repo: Repo) -> dict:
    """SRD stat blocks in rules/srd/creatures.yaml, keyed by name."""
    p = repo.paths.root / "rules" / "srd" / "creatures.yaml"
    return load_yaml(p) if p.exists() else {}


def _catalog(repo: Repo):
    from .equipment import catalog
    return catalog(str(repo.paths.root))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def estimate_hp(classtype: str | None, level: int | None, con: int) -> int:
    """Max hit die at level 1, then the rounded-up average per level, plus CON each level."""
    die = HIT_DIE.get((classtype or "").strip().lower(), 8)
    lvl = max(1, int(level or 1))
    return max(1, die + (lvl - 1) * (die // 2 + 1) + lvl * modifier(con))


def crit_expr(expr: str) -> str:
    """Double the number of dice for a critical hit: 1d8+3 -> 2d8+3."""
    return re.sub(r"(\d*)d(\d+)", lambda m: f"{2 * int(m.group(1) or 1)}d{m.group(2)}", expr)


class Encounter:
    def __init__(self, repo: Repo, cid: str):
        self.repo = repo
        self.cid = cid
        self.path = repo.paths.campaign(cid) / "encounter.yaml"
        self.archive = repo.paths.campaign(cid) / "encounters"
        self.session = Session(repo, cid)
        self.chars = Characters(repo, cid)

    # --- state ---
    def active(self) -> bool:
        return self.path.exists()

    def state(self) -> dict:
        if not self.path.exists():
            raise CombatError(f"no encounter running in '{self.cid}'. Run: dm encounter start {self.cid}")
        return load_yaml(self.path)

    def _save(self, st: dict) -> None:
        save_yaml(st, self.path, "Active encounter. Managed by dm encounter; moves to encounters/ when it ends")

    def _find(self, st: dict, key: str) -> dict:
        for c in st["combatants"]:
            if c["key"] == key:
                return c
        raise CombatError(f"no combatant '{key}'; have {[c['key'] for c in st['combatants']]}")

    def _unique_key(self, st: dict, base: str) -> str:
        keys = {c["key"] for c in st["combatants"]}
        if base not in keys:
            return base
        n = 2
        while f"{base}-{n}" in keys:
            n += 1
        return f"{base}-{n}"

    # --- lifecycle ---
    def start(self, name: str | None = None) -> int:
        self.session._require_open()
        if self.active():
            raise CombatError("an encounter is already running; end it first")
        n = max([int(p.stem) for p in self.archive.glob("*.yaml")], default=0) + 1
        st = {"number": n, "name": name or f"Encounter {n}", "session": self.session.current(),
              "round": 0, "turn": 0, "combatants": []}
        self._save(st)
        self.session.log({"type": "encounter_start", "encounter": n, "name": st["name"]})
        return n

    def end(self) -> tuple[str, list[str]]:
        st = self.state()
        self.archive.mkdir(parents=True, exist_ok=True)
        out = self.archive / f"{st['number']:04d}.yaml"
        save_yaml(st, out, "Finished encounter")
        self.path.unlink()
        downed_canon = [c["ref"] for c in st["combatants"] if c["kind"] == "npc" and c.get("status") == "down"]
        self.session.log({"type": "encounter_end", "encounter": st["number"], "rounds": st["round"],
                          "downed_canon_npcs": downed_canon})
        return str(out.relative_to(self.repo.paths.root)), downed_canon

    # --- adding combatants ---
    def _roll_init(self, name: str, bonus: int) -> int:
        r = self.session.roll(f"d20{bonus:+d}", who=name, reason="initiative")
        return r.total

    def _add(self, st: dict, entry: dict, init: int | None) -> dict:
        entry["key"] = self._unique_key(st, entry["key"])
        entry["init"] = init if init is not None else self._roll_init(entry["name"], entry["init_bonus"])
        entry.setdefault("conditions", [])
        entry.setdefault("status", "up")
        entry.setdefault("revealed", entry["kind"] != "npc")  # canon NPC names stay hidden until introduced
        current = st["combatants"][st["turn"]]["key"] if st["round"] > 0 and st["combatants"] else None
        st["combatants"].append(entry)
        st["combatants"].sort(key=lambda c: (-c["init"], -c["init_bonus"]))
        if current:  # keep the turn pointer on whoever was acting
            st["turn"] = next(i for i, c in enumerate(st["combatants"]) if c["key"] == current)
        self.session.log({"type": "combatant_add", "key": entry["key"], "init": entry["init"]})
        return entry

    def add_pc(self, char_id: str, init: int | None = None) -> dict:
        st = self.state()
        ch = self.chars.get(char_id)
        if any(c["kind"] == "pc" and c["ref"] == char_id for c in st["combatants"]):
            raise CombatError(f"{ch['name']} is already in the fight")
        e = self._add(st, {"key": char_id, "name": ch["name"], "kind": "pc", "ref": char_id,
                           "init_bonus": modifier(ch["abilities"]["dex"]), "ac": ch["ac"]}, init)
        self._save(st)
        return e

    def add_npc(self, nid: str, init: int | None = None, hp: int | None = None, ac: int | None = None) -> dict:
        st = self.state()
        npc = self.repo.npc(nid)
        stats = npc.get("stats") or npc.get("abilities") or {}
        dex, con = stats.get("dex", 10), stats.get("con", 10)
        hp = hp or estimate_hp(npc.get("classtype"), npc.get("level"), con)
        gear = " ".join(str(v) for v in (npc.get("equipment") or {}).values())
        e = self._add(st, {"key": nid, "name": npc["name"], "kind": "npc", "ref": nid,
                           "init_bonus": modifier(dex), "hp": {"max": hp, "current": hp, "temp": 0},
                           "ac": ac if ac is not None else estimate_ac(npc.get("equipment"), stats, npc.get("classtype")),
                           "attacks": _catalog(self.repo).weapon_attacks_from_text(gear, stats, npc.get("level"))}, init)
        self._save(st)
        return e

    def add_group(self, name: str, count: int, dex: int, hp: int, ac: int, kind: str, ref: str | None,
                  init: int | None = None) -> list[dict]:
        """Identical creatures share one initiative roll, per common 5e practice."""
        st = self.state()
        bonus = modifier(dex)
        shared = init if init is not None else self._roll_init(name if count == 1 else f"{name} x{count}", bonus)
        added = []
        for i in range(count):
            label = name if count == 1 else f"{name} {i + 1}"
            added.append(self._add(st, {"key": _slug(label), "name": label, "kind": kind, "ref": ref,
                                        "init_bonus": bonus, "hp": {"max": hp, "current": hp, "temp": 0},
                                        "ac": ac}, shared))
        self._save(st)
        return added

    def add_creature(self, ckey: str, count: int = 1, init: int | None = None) -> list[dict]:
        """A foe from the SRD list, with its own attacks."""
        c = creatures(self.repo).get(ckey)
        if c is None:
            raise CombatError(f"no creature '{ckey}'; have {', '.join(creatures(self.repo))}")
        added = self.add_group(c["name"], count, c.get("dex", 10), c["hp"], c["ac"], "creature", ckey, init)
        st = self.state()
        keys = {a["key"] for a in added}
        for x in st["combatants"]:
            if x["key"] in keys:
                x["attacks"] = [dict(a) for a in c.get("attacks") or []]
        self._save(st)
        return added

    def add_party(self) -> list[dict]:
        """Everyone in the party who isn't in the fight yet, each rolling initiative."""
        have = {c["ref"] for c in self.state()["combatants"] if c["kind"] == "pc"}
        party = [p for p in (self.repo.campaign(self.cid).get("party") or []) if p in self.chars.ids()]
        return [self.add_pc(p) for p in party if p not in have]

    def in_fight(self, char_id: str) -> bool:
        return self.active() and any(c["kind"] == "pc" and c["ref"] == char_id for c in self.state()["combatants"])

    def attacks_of(self, c: dict) -> list[dict]:
        """What a combatant can attack with: a PC's weapons from the sheet, anyone else's stored attacks."""
        if c["kind"] == "pc":
            return [{"name": a["weapon"].title(), "bonus": a["bonus"], "damage": a["damage"], "type": a["damage_type"],
                     "two_handed": a["two_handed"], "weapon": a["weapon"], "notes": ", ".join(a["notes"])}
                    for a in self.chars.attacks(c["ref"])]
        return list(c.get("attacks") or [])

    def _resolve(self, value, label: str):
        """A list in a template means pick one. Picked with a logged session roll, so it replays."""
        if isinstance(value, list) and value:
            r = self.session.roll(f"d{len(value)}" if len(value) > 1 else "1", reason=f"pick {label}")
            return value[r.total - 1] if len(value) > 1 else value[0]
        return value

    def add_template(self, sid: int, tkey: str, count: int = 1, init: int | None = None,
                     hp: int | None = None, ac: int | None = None) -> list[dict]:
        tpl = (self.repo.scenario(sid).get("npc_templates") or {}).get(tkey)
        if tpl is None:
            raise CombatError(f"scenario {sid} has no template '{tkey}'")
        if "stats" not in tpl and isinstance(tpl.get("genericNPC"), dict):
            tpl = tpl["genericNPC"]
        name = tpl.get("name", tkey)
        st = self.state()
        people = []
        for i in range(count):
            label = name if count == 1 else f"{name} {i + 1}"
            cls = self._resolve(tpl.get("classtype"), f"{label} class")
            stats = {k: self._resolve(v, f"{label} {k}") for k, v in (tpl.get("stats") or {}).items()}
            people.append((label, cls, stats))
        shared = init if init is not None else self._roll_init(
            name if count == 1 else f"{name} x{count}", modifier(people[0][2].get("dex", 10)))
        added = []
        for label, cls, stats in people:
            dex, con = stats.get("dex", 10), stats.get("con", 10)
            php = hp or estimate_hp(cls, tpl.get("level"), con)
            pac = ac if ac is not None else estimate_ac(tpl.get("equipment"), stats, cls)
            gear = " ".join(str(v) for v in (tpl.get("equipment") or {}).values()) if isinstance(tpl.get("equipment"), dict) \
                else str(tpl.get("equipment") or "")
            entry = {"key": _slug(label), "name": label, "kind": "template", "ref": f"{sid}:{tkey}",
                     "init_bonus": modifier(dex), "hp": {"max": php, "current": php, "temp": 0}, "ac": pac,
                     "attacks": _catalog(self.repo).weapon_attacks_from_text(gear, stats, tpl.get("level"))}
            if cls:
                entry["class"] = cls
            added.append(self._add(st, entry, shared))
        self._save(st)
        return added

    # --- turns ---
    def _alive(self, c: dict) -> bool:
        if c["kind"] == "pc":
            return True  # downed characters still get turns for death saves
        return c.get("status") == "up"

    def next_turn(self) -> dict:
        st = self.state()
        if not st["combatants"]:
            raise CombatError("no combatants yet")
        if not any(self._alive(c) for c in st["combatants"]):
            raise CombatError("nobody left standing")
        if st["round"] == 0:
            st["round"], st["turn"] = 1, -1
        while True:
            st["turn"] += 1
            if st["turn"] >= len(st["combatants"]):
                st["turn"], st["round"] = 0, st["round"] + 1
            c = st["combatants"][st["turn"]]
            if self._alive(c):
                break
        expired = []
        for cond in list(c["conditions"]):
            if cond.get("rounds") is not None:
                cond["rounds"] -= 1
                if cond["rounds"] <= 0:
                    c["conditions"].remove(cond)
                    expired.append(cond["name"])
        self._save(st)
        self.session.log({"type": "turn", "round": st["round"], "key": c["key"], "expired": expired})
        return {"round": st["round"], "combatant": c, "expired": expired}

    # --- hit points ---
    def hp_of(self, c: dict) -> dict:
        return self.chars.get(c["ref"])["hp"] if c["kind"] == "pc" else c["hp"]

    def apply(self, key: str, delta: int) -> dict:
        st = self.state()
        c = self._find(st, key)
        if c["kind"] == "pc":
            hp = self.chars.adjust_hp(c["ref"], delta)
        else:
            hp = c["hp"]
            if delta < 0:
                absorbed = min(hp.get("temp", 0), -delta)
                hp["temp"] = hp.get("temp", 0) - absorbed
                hp["current"] = max(0, hp["current"] + delta + absorbed)
            else:
                hp["current"] = min(hp["max"], hp["current"] + delta)
            if hp["current"] == 0 and c["status"] == "up":
                c["status"] = "down"
            elif hp["current"] > 0 and c["status"] == "down":
                c["status"] = "up"
            self.session.log({"type": "hp", "combatant": key, "delta": delta, "current": hp["current"]})
        self._save(st)
        return hp

    def set_status(self, key: str, status: str) -> None:
        st = self.state()
        c = self._find(st, key)
        c["status"] = status
        self._save(st)
        self.session.log({"type": "combatant_status", "key": key, "status": status})

    def reveal(self, key: str, value: bool = True) -> None:
        st = self.state()
        self._find(st, key)["revealed"] = value
        self._save(st)
        self.session.log({"type": "reveal", "key": key, "revealed": value})

    def public_view(self) -> dict:
        """What players may see: no monster hit points, no unrevealed names."""
        st = self.state()
        rows = []
        for i, c in enumerate(st["combatants"]):
            row = {"current": st["round"] > 0 and i == st["turn"], "init": c["init"], "kind": c["kind"],
                   "conditions": [x["name"] for x in c["conditions"]], "status": c.get("status", "up")}
            if c["kind"] == "pc":
                hp = self.hp_of(c)
                row.update(name=c["name"], hp=f"{hp['current']}/{hp['max']}", health=None)
            else:
                if c.get("revealed", c["kind"] != "npc"):
                    row["name"] = c["name"]
                else:
                    npc = self.repo.npc(c["ref"]) if c["kind"] == "npc" else {}
                    row["name"] = f"Unknown {npc.get('race', 'figure')}".strip()
                hp = c["hp"]
                if row["status"] in ("dead", "fled", "down"):
                    row["health"] = row["status"]
                else:
                    row["health"] = "bloodied" if hp["current"] <= hp["max"] / 2 else "healthy"
                row["hp"] = None
            rows.append(row)
        return {"name": st["name"], "round": st["round"], "rows": rows}

    def condition(self, key: str, name: str, rounds: int | None = None, clear: bool = False) -> list[dict]:
        st = self.state()
        c = self._find(st, key)
        c["conditions"] = [x for x in c["conditions"] if x["name"] != name]
        if not clear:
            c["conditions"].append({"name": name, "rounds": rounds})
        self._save(st)
        self.session.log({"type": "condition", "key": key, "condition": name, "rounds": rounds, "clear": clear})
        return c["conditions"]

    # --- attacks ---
    def attack(self, attacker: str, target: str, bonus: int, damage: str, mode: str | None = None) -> dict:
        st = self.state()
        a, t = self._find(st, attacker), self._find(st, target)
        expr = f"d20{bonus:+d}" + (f" {mode}" if mode else "")
        r = self.session.roll(expr, who=a["name"], reason=f"attack {t['name']}")
        natural = r.kept[0][0]
        crit, fumble = natural == 20, natural == 1
        hit = crit or (not fumble and r.total >= t["ac"])
        result = {"roll": r, "natural": natural, "ac": t["ac"], "hit": hit, "crit": crit, "damage": 0}
        if hit:
            d = self.session.roll(crit_expr(damage) if crit else damage, who=a["name"],
                                  reason=f"damage {t['name']}" + (" (crit)" if crit else ""))
            result["damage"] = max(0, d.total)
            result["damage_roll"] = d
            result["hp"] = self.apply(target, -result["damage"])
        self.session.log({"type": "attack", "attacker": attacker, "target": target, "total": r.total,
                          "ac": t["ac"], "hit": hit, "crit": crit, "damage": result["damage"]})
        return result
