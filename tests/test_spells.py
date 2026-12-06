"""UX-70: spell details, DC and attack, slots, casting, concentration."""
import os

import pytest

from dmkit import cli
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.paths import find_root
from dmkit.session import Session
from dmkit.spells import cantrip_dice, casting_numbers, slot_totals, spell
from test_builder import RULES, spec

st_testing = pytest.importorskip("streamlit.testing.v1")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


def test_every_listed_cantrip_and_first_level_spell_has_details():
    for c in RULES.classes.values():
        book = (c.get("proficiencies") or {}).get("spells") or {}
        for lv in (0, 1):
            for name in book.get(lv) or []:
                sp = spell(find_root(), name)
                assert sp and sp["level"] == lv and sp["summary"], name


def test_slot_tables():
    assert slot_totals("wizard", 1) == {1: 2} and slot_totals("wizard", 5) == {1: 4, 2: 3, 3: 2}
    assert slot_totals("paladin", 1) == {} and slot_totals("paladin", 2) == {1: 2} and slot_totals("ranger", 5) == {1: 4, 2: 2}
    assert slot_totals("warlock", 1) == {1: 1} and slot_totals("warlock", 5) == {3: 2}
    assert slot_totals("fighter", 5) == {}


def test_dc_and_cantrip_scaling():
    char = {"class": "Wizard", "level": 1, "abilities": {"str": 8, "dex": 14, "con": 12, "int": 16, "wis": 10, "cha": 10}}
    assert casting_numbers(char) == {"ability": "int", "mod": 3, "dc": 13, "attack": 5}
    assert casting_numbers({**char, "class": "Fighter"}) is None
    assert [cantrip_dice("1d10", lv) for lv in (1, 5, 11, 17)] == ["1d10", "2d10", "3d10", "4d10"]


@pytest.fixture
def wiz(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    s = spec("human", "wizard", "sage")
    s["name"], s["id"] = "Ola", "ola"
    s["picks"]["spells"] = ["Burning Hands", "Magic Missile", "Detect Magic", "Shield", "Sleep", "Mage Armor"]
    s["picks"]["cantrips"] = ["Fire Bolt", "Light", "Mage Hand"]
    Characters(Repo(), "t").add(RULES.build(s))
    dm("session", "start", "t", "--seed", "w")
    return repo_copy


def test_casting_spends_slots_and_rolls(wiz):
    ch = Characters(Repo(), "t")
    lines = ch.cast("ola", "Fire Bolt")
    assert lines[0].startswith("Spell attack") and lines[1].startswith("Fire damage")
    assert ch.slots("ola") == {1: (2, 0)}                          # cantrips are free
    ch.cast("ola", "Magic Missile")
    assert ch.slots("ola") == {1: (2, 1)}
    ch.cast("ola", "Detect Magic", ritual=True)                     # rituals are free too
    assert ch.slots("ola") == {1: (2, 1)} and ch.get("ola")["concentrating"] == "Detect Magic"
    ch.cast("ola", "Sleep")
    with pytest.raises(ValueError, match="no spell slots left"):
        ch.cast("ola", "Shield")
    with pytest.raises(ValueError, match="isn't a ritual"):
        ch.cast("ola", "Burning Hands", ritual=True)
    with pytest.raises(ValueError, match="doesn't know"):
        ch.cast("ola", "Cure Wounds")
    ch.use_slot("ola", 1, -1)
    assert ch.slots("ola") == {1: (2, 1)}
    kinds = [e["type"] for e in Session(Repo(), "t").events()]
    assert "cast" in kinds and "slot" in kinds
    dm("validate")


def test_cli_cast(wiz, capsys):
    dm("cast", "t", "ola", "Burning", "Hands")
    assert "Dexterity save against DC" in capsys.readouterr().out


def test_console_spells(wiz):
    at = st_testing.AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app", "player.py"), default_timeout=30)
    at.query_params["campaign"] = "t"
    at.query_params["char"] = "ola"
    at.query_params["view"] = "spells"
    at.run()
    assert not at.exception, at.exception
    text = "\n".join(m.value for m in at.markdown)
    assert "Spell save DC" in text and "1st-level slots: ●●" in text
    next(b for b in at.button if b.key == "psp-cast-Magic Missile").click()
    at.run()
    assert not at.exception, at.exception
    assert Characters(Repo(), "t").slots("ola") == {1: (2, 1)}
