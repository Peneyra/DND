"""UX-61: level 1 subclasses and their effects."""
import pytest

from dmkit.characters import check_bonus
from test_builder import RULES, spec


def build(race, cls, bg, sub, **extra):
    s = spec(race, cls, bg)
    s["picks"] = {"subclass": [sub]}
    from test_builder import BASE72
    taken = set(RULES.plan(race, cls, bg).granted_skills)
    while True:
        fresh = [c for c in RULES.choices(race, cls, bg, RULES.final_scores(race, BASE72, s["picks"].get("ability-bonus")), s["picks"])
                 if c.id not in s["picks"]]
        if not fresh:
            break
        for c in fresh:
            if c.id in extra:
                s["picks"][c.id] = extra[c.id]
            else:
                s["picks"][c.id] = [o for o in c.options if o not in taken][:c.count]
            if c.kind in ("skill", "cantrip", "spell", "language"):
                taken.update(s["picks"][c.id])
    return RULES.build(s)


@pytest.mark.parametrize("cls,bg", [("cleric", "acolyte"), ("sorcerer", "sage"), ("warlock", "charlatan")])
def test_every_subclass_builds(cls, bg):
    for sub in RULES.subclasses[cls]["options"]:
        sheet = build("human", cls, bg, sub)
        assert sheet["subclass"] == RULES.subclasses[cls]["options"][sub]["name"]
        assert sheet["features"]
        assert not any(n.endswith(": " + RULES.subclasses[cls]["label"]) for n in sheet["notes"])


def test_subclass_is_required():
    s = spec("human", "cleric", "acolyte")
    s["picks"].pop("subclass", None)
    for k in [k for k in s["picks"] if k.startswith("subclass-")]:
        s["picks"].pop(k)
    with pytest.raises(Exception, match="Divine Domain: pick 1"):
        RULES.build(s)


def test_life_and_war_domains():
    life = build("human", "cleric", "acolyte", "life")
    assert "heavy armor" in life["proficiencies"]["armor"] and {"bless", "cure wounds"} <= {x.lower() for x in life["spells"]}
    war = build("human", "cleric", "acolyte", "war")
    assert "martial weapons" in war["proficiencies"]["weapons"]


def test_knowledge_expertise_doubles():
    sheet = build("human", "cleric", "acolyte", "knowledge", **{"subclass-skills": ["religion", "history"]})
    pb = 2
    assert check_bonus(sheet, "religion")[0] == (sheet["abilities"]["int"] - 10) // 2 + 2 * pb   # acolyte gives it; doubled
    assert len(sheet["proficiencies"]["languages"]) >= 4


def test_draconic_resilience():
    sheet = build("human", "sorcerer", "sage", "draconic bloodline")
    dex, con = (sheet["abilities"]["dex"] - 10) // 2, (sheet["abilities"]["con"] - 10) // 2
    assert sheet["ac"] == 13 + dex and sheet["hp"]["max"] == 6 + con + 1
    assert "Draconic" in sheet["proficiencies"]["languages"]


def test_warlock_patron_spells_are_offered():
    ch = {c.id: c for c in RULES.choices("human", "warlock", "sage", picks={"subclass": ["fiend"]})}
    assert {"burning hands", "command"} <= {o.lower() for o in ch["spells"].options}


def test_same_cantrip_twice_is_refused():
    s = spec("elf (high)", "wizard", "sage")
    s["picks"]["race-cantrip"] = [s["picks"]["cantrips"][0]]
    with pytest.raises(Exception, match="cantrip chosen twice"):
        RULES.build(s)
