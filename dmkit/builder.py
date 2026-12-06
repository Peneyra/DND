"""Build level 1 characters from the Player's Handbook data in rules/phb/.

Data conventions (from the original app's YAML):
- a plain value is granted
- a list nested inside a list means "pick one of these"; several such slots in a row
  are one choice with a count (a rogue's four skill slots = pick four)
- "any" in languages means "pick a language"
- {name: n} in equipment is n of that item; {gp: 15} is money
- generic gear ("any simple weapon", "martial weapon and shield", "musical instrument (one
  of your choice)") becomes a pick from rules/phb/equipment.yaml; packs are unpacked

Usage: rules = Rules(repo.paths.root); choices = rules.choices(race, cls, background);
       sheet = rules.build(spec)  # raises BuildError listing every problem
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .characters import ABILITIES, SKILLS, modifier, proficiency_bonus
from .equipment import Catalog

LANGUAGES = ["Common", "Dwarvish", "Elvish", "Giant", "Gnomish", "Goblin", "Halfling", "Orc", "Abyssal",
             "Celestial", "Draconic", "Deep Speech", "Infernal", "Primordial", "Sylvan", "Undercommon"]
MONEY = ("cp", "sp", "ep", "gp", "pp")

# Ability score methods. Point buy (Player's Handbook) is the default; the old app's
# 72-total house rule stays available for campaigns that want it.
DEFAULT_METHOD = "point-buy"
METHODS = {
    "point-buy": "Player's Handbook point buy: 27 points, scores 8 to 15 before race bonuses",
    "standard-array": "Assign 15, 14, 13, 12, 10 and 8",
    "rolled": "Enter scores rolled at the table (3 to 18 each)",
    "house-72": "House rule: each score 8 to 18, all six adding up to exactly 72 (the old app's rule)",
}
POINT_COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
STANDARD_ARRAY = [15, 14, 13, 12, 10, 8]


class BuildError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass
class Choice:
    id: str
    label: str
    options: list[str]
    count: int = 1
    kind: str = "other"   # skill | language | tool | equipment | cantrip | spell | style | ability | variation
    source: str = ""      # race | class | background


@dataclass
class Plan:
    """Everything granted outright, plus the choices still to make."""
    granted_skills: list[str] = field(default_factory=list)
    granted_languages: list[str] = field(default_factory=list)
    granted_tools: list[str] = field(default_factory=list)
    granted_items: list[tuple[str, int]] = field(default_factory=list)
    class_items: list[tuple[str, int]] = field(default_factory=list)  # only class gear counts toward armor
    granted_spells: list[str] = field(default_factory=list)
    money: dict = field(default_factory=dict)
    choices: list[Choice] = field(default_factory=list)


def skill_key(name: str) -> str:
    k = name.strip().lower().replace("slight", "sleight")
    if k not in SKILLS:
        raise KeyError(f"unknown skill {name!r}")
    return k


def item_text(x) -> str:
    if isinstance(x, dict):
        return ", ".join(f"{k} x{v}" for k, v in x.items())
    return str(x).replace("''", "'")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def check_scores(method: str, base: dict) -> list[str]:
    vals = [base.get(a) for a in ABILITIES]
    if any(not isinstance(v, int) for v in vals):
        return ["enter all six ability scores"]
    if method == "house-72":
        p = [f"scores must be 8 to 18 under the house rule" for v in vals if not 8 <= v <= 18][:1]
        if sum(vals) != 72:
            p.append(f"scores add up to {sum(vals)}; the house rule needs exactly 72")
        return p
    if method == "point-buy":
        if any(v not in POINT_COST for v in vals):
            return ["point-buy scores must be 8 to 15"]
        spent = sum(POINT_COST[v] for v in vals)
        return [] if spent == 27 else [f"{spent} of 27 points spent; point buy needs exactly 27"]
    if method == "standard-array":
        return [] if sorted(vals, reverse=True) == STANDARD_ARRAY else ["use each of 15, 14, 13, 12, 10, 8 once"]
    if method == "rolled":
        return [] if all(3 <= v <= 18 for v in vals) else ["rolled scores must be 3 to 18"]
    return [f"unknown ability method {method!r}; use one of {', '.join(METHODS)}"]


class Rules:
    def __init__(self, root: Path):
        self.root = Path(root)
        base = Path(root) / "rules" / "phb"
        self.races = yaml.safe_load((base / "races.yaml").read_text(encoding="utf-8"))
        self.classes = yaml.safe_load((base / "classes.yaml").read_text(encoding="utf-8"))
        self.backgrounds = yaml.safe_load((base / "backgrounds.yaml").read_text(encoding="utf-8"))
        self.catalog = Catalog(root)
        sub = base / "subclasses.yaml"
        self.subclasses = yaml.safe_load(sub.read_text(encoding="utf-8")) if sub.exists() else {}

    def _get(self, table: dict, key: str, what: str) -> dict:
        if key not in table:
            raise BuildError([f"unknown {what} {key!r}; choose from {', '.join(table)}"])
        return table[key]

    # ---------- the plan: what's granted, what's a choice ----------
    def plan(self, race: str, cls: str, background: str) -> Plan:
        r = self._get(self.races, race, "race")
        c = self._get(self.classes, cls, "class")
        b = self._get(self.backgrounds, background, "background")
        p = Plan()

        # level 1 subclass (cleric domain, sorcerer origin, warlock patron) comes first: it changes other picks
        if cls in self.subclasses:
            sc = self.subclasses[cls]
            p.choices.append(Choice("subclass", sc["label"], list(sc["options"]), 1, "subclass", "class"))

        # skills: nested lists are pick-one slots; a one-option slot is granted
        for src, data in (("race", r), ("class", c), ("background", b)):
            slots = (data.get("proficiencies") or {}).get("skills") or []
            picks = []
            for slot in slots:
                opts = slot if isinstance(slot, list) else [slot]
                if len(opts) == 1:
                    p.granted_skills.append(skill_key(opts[0]))
                else:
                    picks.append([skill_key(o) for o in opts])
            if picks:
                # skills you already get from the race or background aren't offered again
                already = set(p.granted_skills) | {skill_key(sl[0] if isinstance(sl, list) else sl)
                                                   for d in (r, c, b) for sl in (d.get("proficiencies") or {}).get("skills") or []
                                                   if not isinstance(sl, list) or len(sl) == 1}
                options = sorted({o for s in picks for o in s} - already, key=list(SKILLS).index)
                p.choices.append(Choice(f"{src}-skills", f"{data['name'].title()} skills", options,
                                        len(picks), "skill", src))

        # the same skill granted twice (e.g. elf and sailor both give Perception): 5e lets you
        # pick any other skill instead of the duplicate
        repeats = len(p.granted_skills) - len(set(p.granted_skills))
        if repeats:
            p.granted_skills = list(dict.fromkeys(p.granted_skills))
            p.choices.insert(0, Choice("replacement-skills", "Replacement skill (you got one skill twice)",
                                       [k for k in SKILLS if k not in p.granted_skills], repeats, "skill", "rules"))

        # languages: "any" is a pick
        any_count = 0
        for src, data in (("race", r), ("background", b)):
            for lang in (data.get("proficiencies") or {}).get("languages") or []:
                if lang == "any":
                    any_count += 1
                else:
                    p.granted_languages.append(lang.title())
        if any_count:
            p.choices.append(Choice("languages", "Extra languages",
                                    [x for x in LANGUAGES if x not in p.granted_languages], any_count, "language"))

        # tools
        for src, data in (("race", r), ("class", c), ("background", b)):
            for i, t in enumerate((data.get("proficiencies") or {}).get("tools") or []):
                if isinstance(t, list):
                    p.choices.append(Choice(f"{src}-tool-{i}", f"{data['name'].title()} tool", t, 1, "tool", src))
                else:
                    p.granted_tools.append(t)

        # equipment and money
        for src, data in (("class", c), ("background", b)):
            for i, e in enumerate(data.get("equipment") or []):
                if isinstance(e, list):
                    p.choices.append(Choice(f"{src}-equip-{i}", f"{data['name'].title()} equipment",
                                            [item_text(x) for x in e], 1, "equipment", src))
                elif isinstance(e, dict) and set(e) <= set(MONEY):
                    for k, v in e.items():
                        p.money[k] = p.money.get(k, 0) + v
                else:
                    fixed, slots = self.catalog.expand(e)
                    p.granted_items += fixed
                    if src == "class":
                        p.class_items += fixed
                    for j, sl in enumerate(slots, 1):
                        p.choices.append(Choice(f"{src}-equip-{i}-{j}", f"{data['name'].title()} {sl.label.lower()}",
                                                sl.options, 1, "gear", src))

        # spells: class cantrips and level 1 spells; race spells are granted or a cantrip pick
        book = (c.get("proficiencies") or {}).get("spells") or {}
        if c.get("cantrip list") and book.get(0) or c.get("cantrip list") and book.get("0"):
            p.choices.append(Choice("cantrips", f"{c['name'].title()} cantrips", book.get(0) or book.get("0"),
                                    c["cantrip list"], "cantrip", "class"))
        if r.get("proficiencies", {}).get("cantrip list"):
            wiz = (self.classes["wizard"]["proficiencies"]["spells"])
            p.choices.append(Choice("race-cantrip", f"{r['name'].title()} cantrip (wizard list)",
                                    wiz.get(0) or wiz.get("0"), r["proficiencies"]["cantrip list"], "cantrip", "race"))
        for sp in (r.get("proficiencies") or {}).get("spells") or []:
            p.granted_spells.append(sp)
        for sp in (r.get("proficiencies") or {}).get("race skills") or []:
            if isinstance(sp, str):
                p.granted_spells.append(sp)
        breath = [list(x)[0] for x in (r.get("proficiencies") or {}).get("race skills") or [] if isinstance(x, dict)]
        if breath:
            p.choices.append(Choice("ancestry", "Draconic ancestry", breath, 1, "variation", "race"))

        # fighting style, background variation, half-elf abilities
        if c.get("fighting style"):
            p.choices.append(Choice("fighting-style", "Fighting style", c["fighting style"], 1, "style", "class"))
        for vname, opts in (b.get("variation") or {}).items():
            p.choices.append(Choice(f"variation-{slug(vname)}", vname.title(), opts, 1, "variation", "background"))
        ac = r.get("ability choices")
        if ac:
            p.choices.append(Choice("ability-bonus", f"+{ac['amount']} to abilities",
                                    [a for a in ABILITIES if a not in ac.get("exclude", [])], ac["count"], "ability", "race"))
        return p

    def hp_per_level_bonus(self, race: str) -> int:
        traits = {str(t).lower() for t in (self.races[race].get("traits") or {})}
        return 1 if "dwarven toughness" in traits else 0

    def spell_count(self, cls: str, abilities: dict) -> int:
        """Level 1 spells known or prepared, from the class's formula (at least 1)."""
        c = self.classes[cls]
        formula = c.get("spell list")
        if not formula:
            return 0
        n = sum(v if k == "any" else v * modifier(abilities[k]) for k, v in formula.items())
        return max(1, n)

    def spell_name(self, name: str) -> str:
        """The spelling the class spell lists use, whatever case the subclass data used."""
        if not hasattr(self, "_spell_names"):
            self._spell_names = {}
            for c in self.classes.values():
                for lst in ((c.get("proficiencies") or {}).get("spells") or {}).values():
                    for n in lst or []:
                        self._spell_names.setdefault(str(n).lower(), n)
        return self._spell_names.get(str(name).lower(), str(name).title())

    def subclass_data(self, cls: str, pick: str | None) -> dict:
        return ((self.subclasses.get(cls) or {}).get("options") or {}).get(pick) or {} if pick else {}

    def subchoices(self, ch: Choice, picked: str, cls: str | None = None) -> list[Choice]:
        """Picks opened by another pick: the weapon in "martial weapon and shield", or a subclass's own choices."""
        if ch.kind == "subclass":
            cls = cls or next((c for c, d in self.subclasses.items() if picked in d["options"]), None)
            out = []
            for c in self.subclass_data(cls, picked).get("choices") or []:
                if c.get("from") == "languages":
                    opts = list(LANGUAGES)
                elif c.get("from") == "druid cantrips":
                    book = (self.classes["druid"].get("proficiencies") or {}).get("spells") or {}
                    opts = list(book.get(0) or book.get("0") or [])
                else:
                    opts = list(c["options"])
                out.append(Choice(f"subclass-{c['id']}", c["label"], opts, c["count"], c["kind"], "class"))
            return out
        if ch.kind != "equipment":
            return []
        _, slots = self.catalog.expand(picked)
        return [Choice(f"{ch.id}-{j}", f"{ch.label}: {sl.label.lower()}", sl.options, 1, "gear", ch.source)
                for j, sl in enumerate(slots, 1)]

    def choices(self, race: str, cls: str, background: str, abilities: dict | None = None,
                picks: dict | None = None) -> list[Choice]:
        """All choices to make, including level 1 spells (their count depends on ability scores).

        Picking a generic equipment option ("martial weapon and shield") adds the choices
        inside it right after it, so pass the picks made so far.
        """
        out = []
        for ch in self.plan(race, cls, background).choices:
            out.append(ch)
            got = (picks or {}).get(ch.id)
            if got:
                out += self.subchoices(ch, got[0] if isinstance(got, (list, tuple)) else got, cls)
        c = self.classes[cls]
        book = (c.get("proficiencies") or {}).get("spells") or {}
        level1 = book.get(1) or book.get("1")
        if c.get("spell list") and level1:
            n = self.spell_count(cls, abilities or {a: 10 for a in ABILITIES})
            sub = self.subclass_data(cls, ((picks or {}).get("subclass") or [None])[0])
            extra = [self.spell_name(x) for x in sub.get("extra_spell_options") or []]
            opts = list(level1) + [x for x in extra if x not in level1]
            out.append(Choice("spells", f"{c['name'].title()} level 1 spells", opts, n, "spell", "class"))
        return out

    # ---------- building ----------
    def final_scores(self, race: str, base: dict, bonus_picks: list[str] | None = None) -> dict:
        r = self.races[race]
        out = {a: base[a] + (r.get("abilities") or {}).get(a, 0) for a in ABILITIES}
        amount = (r.get("ability choices") or {}).get("amount", 0)
        for a in bonus_picks or []:
            out[a] += amount
        return out

    def build(self, spec: dict) -> dict:
        """spec: id?, name, player, race, class, background, alignment?, method, base (six scores), picks."""
        problems = []
        for k in ("name", "player", "race", "class", "background"):
            if not spec.get(k):
                problems.append(f"missing {k}")
        if problems:
            raise BuildError(problems)
        race, cls, bg = spec["race"], spec["class"], spec["background"]
        plan = self.plan(race, cls, bg)
        method = spec.get("method", DEFAULT_METHOD)
        base = spec.get("base") or {}
        problems += check_scores(method, base)
        picks = {k: list(v) if isinstance(v, (list, tuple)) else [v] for k, v in (spec.get("picks") or {}).items()}

        bonus = picks.get("ability-bonus", [])
        scores = self.final_scores(race, base, bonus) if not problems else {a: 10 for a in ABILITIES}
        all_choices = self.choices(race, cls, bg, scores, picks)
        known = {ch.id for ch in all_choices}
        for k in picks:
            if k not in known:
                problems.append(f"{k!r} isn't a choice for this race, class and background")
        for ch in all_choices:
            got = picks.get(ch.id, [])
            if len(got) != ch.count:
                problems.append(f"{ch.label}: pick {ch.count} (you picked {len(got)})")
            if len(set(got)) != len(got):
                problems.append(f"{ch.label}: the same option twice")
            bad = [g for g in got if g not in ch.options]
            if bad:
                problems.append(f"{ch.label}: {', '.join(map(str, bad))} isn't an option")

        sub_pick = (picks.get("subclass") or [None])[0]
        sub = self.subclass_data(cls, sub_pick)
        skills = list(plan.granted_skills)
        for ch in all_choices:
            if ch.kind == "skill":
                skills += picks.get(ch.id, [])
        dupes = sorted({s for s in skills if skills.count(s) > 1})
        if dupes:
            problems.append(f"skill chosen twice: {', '.join(d.title() for d in dupes)}. "
                            "Your background or race already gives it, so pick a different one")
        for kind, word in (("cantrip", "cantrip"), ("spell", "spell"), ("language", "language")):
            got = [x for ch in all_choices if ch.kind == kind for x in picks.get(ch.id, [])]
            twice = sorted({x for x in got if got.count(x) > 1})
            if twice:
                problems.append(f"{word} chosen twice: {', '.join(map(str, twice))}. Pick a different one")
        if problems:
            raise BuildError(problems)
        # expertise doubles a proficiency, so it may land on a skill you already have
        skills += [x for ch in all_choices if ch.kind == "expertise" for x in picks.get(ch.id, []) if x not in skills]

        def picked(kind):
            return [x for ch in all_choices if ch.kind == kind for x in picks.get(ch.id, [])]

        r, c, b = self.races[race], self.classes[cls], self.backgrounds[bg]
        items, class_items = list(plan.granted_items), list(plan.class_items)
        for ch in all_choices:
            for x in picks.get(ch.id, []):
                got = self.catalog.expand(x)[0] if ch.kind == "equipment" else [(x, 1)] if ch.kind == "gear" else []
                items += got
                if ch.source == "class":
                    class_items += got
        ac = self.catalog.armor_class([{"item": n} for n, _ in class_items], scores, cls, sub.get("unarmored_ac"))
        inventory = self.catalog.unpack(items)
        armors = [e for e in inventory if self.catalog.kind(e["item"]) == "armor" and e["item"] != "shield"]
        best = max(armors, key=lambda e: self.catalog.armor[self.catalog.canon(e["item"])]["ac"], default=None)
        for e in inventory:  # wear the best armor, carry the shield, have weapons ready
            k = self.catalog.kind(e["item"])
            if k == "weapon" or e["item"] == "shield" or e is best:
                e["equipped"] = True
        hp = sum(v if k == "any" else v * modifier(scores[k]) for k, v in c["hit points"].items())
        hp_bonus = self.hp_per_level_bonus(race) + int(sub.get("hp_per_level", 0))  # Dwarven Toughness, Draconic Resilience
        hp += hp_bonus
        speed = int((re.search(r"(\d+) feet", str(r.get("speed", ""))) or [0, 30])[1])
        traits = ([f"{r['name'].title()}: {t}" for t in (r.get("traits") or {})]
                  + [f"{c['name'].title()}: {sub['name'] if sub and t == (self.subclasses.get(cls) or {}).get('label') else t}"
                     for t in (c.get("traits") or [])]
                  + [f"{b['name'].title()}: {t}" for t in (b.get("traits") or [])]
                  + [f"Fighting style: {s}" for s in picked("style")]
                  + [f"{ch.label}: {picks[ch.id][0]}" for ch in all_choices if ch.kind == "variation"])
        cid = spec.get("id") or slug(spec["name"])
        sheet = {
            "id": cid, "name": spec["name"], "player": spec["player"], "class": c["name"], "level": 1, "xp": 0,
            **({"subclass": sub["name"]} if sub else {}),
            "race": r["name"], "background": b["name"], "alignment": spec.get("alignment") or "",
            "abilities": scores, "hp": {"max": max(1, hp), "current": max(1, hp), "temp": 0}, "ac": ac,
            "speed": speed,
            "proficiencies": {
                "saves": list(c.get("saving throw proficiencies") or []),
                "skills": sorted(set(skills), key=list(SKILLS).index),
                "armor": list((c.get("proficiencies") or {}).get("armor") or [])
                         + list((r.get("proficiencies") or {}).get("armor") or []) + list(sub.get("armor") or []),
                "weapons": list((c.get("proficiencies") or {}).get("weapons") or [])
                           + list((r.get("proficiencies") or {}).get("weapons") or []) + list(sub.get("weapons") or []),
                **({"expertise": picked("expertise")} if picked("expertise") else {}),
                "tools": plan.granted_tools + picked("tool"),
                "languages": list(dict.fromkeys(plan.granted_languages + picked("language") + list(sub.get("languages") or []))),
            },
            "inventory": inventory, "money": {k: plan.money.get(k, 0) for k in MONEY},
            "spells": list(dict.fromkeys(picked("cantrip") + [self.spell_name(x) for x in sub.get("cantrips") or []]
                                         + [self.spell_name(x) for x in sub.get("spells") or []]
                                         + picked("spell") + plan.granted_spells)),
            "features": [{"name": k, "text": v, "source": sub["name"]} for k, v in (sub.get("features") or {}).items()],
            "conditions": [], "notes": traits,
            "build": {"method": method, "base": {a: base[a] for a in ABILITIES}, "hp_per_level_bonus": hp_bonus,
                      "proficiency_bonus": proficiency_bonus(1)},
        }
        return sheet
