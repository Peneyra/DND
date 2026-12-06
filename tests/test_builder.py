import pytest

from dmkit import cli
from dmkit.builder import BuildError, Rules, check_scores
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.paths import find_root

RULES = Rules(find_root())
BASE72 = {"str": 8, "dex": 16, "con": 14, "int": 12, "wis": 10, "cha": 12}   # adds to 72


def auto_picks(race, cls, bg, base=BASE72):
    """Valid picks for any combination: first options that don't repeat a granted skill."""
    bonus = []
    picks, taken = {}, set(RULES.plan(race, cls, bg).granted_skills)
    for ch in RULES.choices(race, cls, bg):
        if ch.kind == "ability":
            bonus = ch.options[:ch.count]
    scores = RULES.final_scores(race, base, bonus)
    while True:  # picking generic gear opens more choices, so go until nothing new appears
        fresh = [ch for ch in RULES.choices(race, cls, bg, scores, picks) if ch.id not in picks]
        if not fresh:
            return picks
        for ch in fresh:
            opts = [o for o in ch.options if not (ch.kind in ("skill", "cantrip", "spell", "language") and o in taken)]
            picks[ch.id] = opts[:ch.count]
            if ch.kind in ("skill", "cantrip", "spell", "language"):
                taken.update(picks[ch.id])


def spec(race, cls, bg, **kw):
    s = {"name": "Test", "player": "P", "race": race, "class": cls, "background": bg, "method": "house-72",
         "base": dict(BASE72), "picks": auto_picks(race, cls, bg)}
    s.update(kw)
    return s


def test_every_combination_builds():
    n = 0
    for race in RULES.races:
        for cls in RULES.classes:
            for bg in RULES.backgrounds:
                sheet = RULES.build(spec(race, cls, bg))
                assert sheet["hp"]["max"] >= 1 and sheet["ac"] >= 10
                n += 1
    assert n == 14 * 12 * 13


def test_dwarf_cleric_numbers():
    s = spec("dwarf (hill)", "cleric", "acolyte")
    s["picks"]["class-equip-1"] = ["chain mail"]
    sheet = RULES.build(s)
    assert sheet["abilities"]["con"] == 16 and sheet["abilities"]["wis"] == 11   # +2 CON, +1 WIS
    assert sheet["hp"]["max"] == 8 + 3 + 1                                       # d8 max + CON mod + Dwarven Toughness
    assert sheet["ac"] == 16 + 2                                                 # chain mail + shield
    assert sheet["speed"] == 25
    assert set(sheet["proficiencies"]["saves"]) == {"wis", "cha"}
    assert {"insight", "religion"} <= set(sheet["proficiencies"]["skills"])      # from acolyte


def test_half_elf_ability_choice():
    s = spec("half-elf", "rogue", "criminal")
    s["picks"]["ability-bonus"] = ["dex", "con"]
    sheet = RULES.build(s)
    assert sheet["abilities"]["cha"] == 14 and sheet["abilities"]["dex"] == 17 and sheet["abilities"]["con"] == 15
    s["picks"]["ability-bonus"] = ["cha", "dex"]                                # CHA is excluded
    with pytest.raises(BuildError, match="isn't an option"):
        RULES.build(s)


def test_duplicate_skill_is_caught():
    s = spec("human", "rogue", "criminal")                                      # criminal gives Stealth
    s["picks"]["class-skills"] = ["stealth", "acrobatics", "athletics", "insight"]
    with pytest.raises(BuildError, match="skill chosen twice: Stealth"):
        RULES.build(s)


def test_wrong_pick_counts_and_unknown_choices():
    s = spec("human", "fighter", "soldier")
    s["picks"]["class-skills"] = s["picks"]["class-skills"][:1]
    s["picks"]["made-up"] = ["x"]
    with pytest.raises(BuildError) as e:
        RULES.build(s)
    text = str(e.value)
    assert "pick 2 (you picked 1)" in text and "'made-up' isn't a choice" in text


def test_wizard_spell_count_follows_formula():
    s = spec("elf (high)", "wizard", "sage")
    sheet = RULES.build(s)
    assert len([x for x in sheet["spells"]]) == 3 + 1 + 6                      # cantrips, elf cantrip, spells


def test_cleric_prepared_spells_use_wisdom():
    base = {"str": 10, "dex": 10, "con": 12, "int": 8, "wis": 18, "cha": 14}    # 72
    ch = {c.id: c for c in RULES.choices("human", "cleric", "acolyte", RULES.final_scores("human", base))}
    assert ch["spells"].count == 1 + 4                                          # 1 + WIS 19 mod


def test_default_is_point_buy():
    from dmkit.builder import DEFAULT_METHOD
    assert DEFAULT_METHOD == "point-buy"
    s = spec("human", "fighter", "soldier")
    s.pop("method")
    with pytest.raises(BuildError, match="point-buy scores must be 8 to 15"):    # BASE72 has a 16
        RULES.build(s)


@pytest.mark.parametrize("method,base,ok", [
    ("house-72", BASE72, True),
    ("house-72", {**BASE72, "str": 9}, False),                                 # 73
    ("house-72", {"str": 18, "dex": 18, "con": 12, "int": 8, "wis": 8, "cha": 8}, True),
    ("point-buy", {"str": 15, "dex": 15, "con": 15, "int": 8, "wis": 8, "cha": 8}, True),
    ("point-buy", {"str": 16, "dex": 14, "con": 14, "int": 8, "wis": 8, "cha": 8}, False),
    ("standard-array", {"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8}, True),
    ("standard-array", {"str": 15, "dex": 15, "con": 13, "int": 12, "wis": 10, "cha": 8}, False),
    ("rolled", {"str": 3, "dex": 18, "con": 11, "int": 9, "wis": 14, "cha": 6}, True),
    ("bogus", BASE72, False),
])
def test_ability_methods(method, base, ok):
    assert (check_scores(method, base) == []) == ok


def test_cli_build_saves_to_party(repo_copy, tmp_path):
    import yaml
    cli.main(["campaign", "new", "t"])
    f = tmp_path / "mira.yaml"
    pb = {"str": 8, "dex": 15, "con": 14, "int": 12, "wis": 10, "cha": 13}         # 27 points
    s = spec("dwarf (hill)", "cleric", "acolyte", name="Mira", id="mira", base=pb)
    s.pop("method")                                                              # campaign default: point buy
    f.write_text(yaml.safe_dump(s))
    assert cli.main(["build", "character", "t", str(f)]) == 0
    assert Repo().campaign("t")["party"] == ["mira"]
    assert Characters(Repo(), "t").get("mira")["build"]["method"] == "point-buy"
    assert cli.main(["build", "character", "t", str(f)]) == 1                    # already exists
    assert cli.main(["validate"]) == 0
