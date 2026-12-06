"""UX review group F: equipped gear, the check grid, self healing, and attention toasts."""
import os

import pytest

from dmkit import cli
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.equipment import entries
from test_builder import RULES, spec

st_testing = pytest.importorskip("streamlit.testing.v1")
PLAYER = os.path.join(os.path.dirname(__file__), "..", "app", "player.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def thym(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    s = spec("human", "fighter", "soldier")                        # chain mail, martial weapon and shield
    s["picks"]["class-equip-1-1"] = ["longsword"]
    s["name"], s["id"] = "Thym", "thym"
    Characters(Repo(), "t").add(RULES.build(s))
    return repo_copy


def test_builder_equips_armor_shield_and_weapons(thym):
    inv = {e["item"]: e.get("equipped") for e in entries(Characters(Repo(), "t").get("thym"))}
    assert inv["chain mail"] and inv["shield"] and inv["longsword"]
    assert inv.get("torch") is None


def test_wearing_armor_changes_ac(thym):
    ch = Characters(Repo(), "t")
    assert ch.get("thym")["ac"] == 18
    ch.give("thym", "leather armor")
    assert ch.equip("thym", "leather armor") == 11 + 3 + 2          # leather replaces chain mail
    inv = {e["item"]: e.get("equipped") for e in entries(ch.get("thym"))}
    assert inv["chain mail"] is False and inv["leather armor"] is True
    ch.equip("thym", "longsword", False)
    assert all(a["weapon"] != "longsword" for a in ch.attacks("thym"))   # stowed weapons aren't to hand


def test_temp_hp_keeps_the_higher(thym):
    ch = Characters(Repo(), "t")
    ch.set_temp_hp("thym", 5)
    ch.set_temp_hp("thym", 3)
    assert ch.get("thym")["hp"]["temp"] == 5


def test_console_grid_heal_and_toasts(thym):
    dm("session", "start", "t")
    Characters(Repo(), "t").adjust_hp("thym", -5)
    at = st_testing.AppTest.from_file(PLAYER, default_timeout=30)
    at.query_params["campaign"] = "t"
    at.query_params["char"] = "thym"
    at.query_params["view"] = "roll"
    labels = {}
    for path in ("skill", "ability", "save"):
        at.session_state["roll-path"] = [path]
        at.run()
        assert not at.exception, at.exception
        labels |= {b.key: b.label for b in at.button if str(b.key).startswith("chk-")}
    assert len(labels) == 18 + 6 + 6 and labels["chk-athletics"].startswith("Athletics +")
    at.query_params["view"] = "sheet"
    at.run()
    at.number_input(key="hp-amt").set_value(3).run()
    next(b for b in at.button if b.key == "hp-heal").click()
    at.run()
    assert Characters(Repo(), "t").get("thym")["hp"]["current"] == Characters(Repo(), "t").get("thym")["hp"]["max"] - 2
    dm("tell", "t", "First")
    at.run()
    dm("tell", "t", "Second")
    at.run()
    assert any("New story" in t.value for t in at.toast)
