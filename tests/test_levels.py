"""UX-72 and UX-73: features with uses, rests, hit dice and levelling up."""
import os

import pytest

from dmkit import cli, levelling as L
from dmkit.builder import Rules
from dmkit.characters import Characters
from dmkit.data import Repo
from test_builder import RULES, spec

st_testing = pytest.importorskip("streamlit.testing.v1")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def party(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    for cls, bg in (("barbarian", "soldier"), ("bard", "entertainer"), ("wizard", "sage"), ("fighter", "soldier")):
        s = spec("human", cls, bg)
        s["name"], s["id"] = cls.title(), cls
        Characters(Repo(), "t").add(RULES.build(s))
    dm("session", "start", "t", "--seed", "lv")
    return repo_copy


def feats(cid):
    return {f["name"]: f for f in L.features(Rules(Repo().paths.root), Characters(Repo(), "t").get(cid))}


def test_features_have_text_and_uses(party):
    f = feats("barbarian")
    assert f["Rage"]["text"] and f["Rage"]["uses"] == {"max": 2, "used": 0, "rest": "long"}
    assert feats("fighter")["second wind"]["uses"]["rest"] == "short"
    assert "Arcane Recovery" in feats("wizard")


def test_uses_and_rests(party):
    ch = Characters(Repo(), "t")
    L.use_feature(ch, "barbarian", "rage", 2)
    with pytest.raises(ValueError, match="only 0 left"):
        L.use_feature(ch, "barbarian", "Rage")
    L.use_feature(ch, "fighter", "Second Wind")
    ch.adjust_hp("fighter", -6)
    out = L.short_rest(ch, "fighter", 1)
    assert out["hit_dice_left"] == 0 and feats("fighter")["second wind"]["uses"]["used"] == 0
    assert feats("barbarian")["Rage"]["uses"]["used"] == 2                 # rage needs a long rest
    with pytest.raises(ValueError, match="only 0 hit dice"):
        L.short_rest(ch, "fighter", 1)
    ch.use_slot("wizard", 1)
    L.long_rest(ch, "barbarian")
    L.long_rest(ch, "wizard")
    assert feats("barbarian")["Rage"]["uses"]["used"] == 0 and ch.slots("wizard") == {1: (2, 0)}


def test_level_up_one_to_five(party):
    ch = Characters(Repo(), "t")
    rules = Rules(Repo().paths.root)
    hp0 = ch.get("fighter")["hp"]["max"]
    for _ in range(4):
        p = L.plan(rules, ch.get("fighter"))
        L.level_up(ch, "fighter", asi={"str": 2} if p["asi"] else None,
                   subclass="Champion" if p["subclass"] else None)
    c = ch.get("fighter")
    assert c["level"] == 5 and c["subclass"] == "Champion" and c["hp"]["max"] > hp0
    assert {"Action Surge", "Champion", "Extra Attack"} <= set(feats("fighter"))


def test_level_up_checks_choices(party):
    ch = Characters(Repo(), "t")
    with pytest.raises(ValueError, match="pick 1 new spell"):
        L.level_up(ch, "bard")
    p = L.plan(Rules(Repo().paths.root), ch.get("bard"))
    L.level_up(ch, "bard", spells=p["spell_options"][:1])
    p = L.plan(Rules(Repo().paths.root), ch.get("bard"))
    assert p["subclass"]["label"] == "Bard College" and p["expertise"] == 2
    with pytest.raises(ValueError, match="Bard College"):
        L.level_up(ch, "bard", spells=p["spell_options"][:1], expertise=p["expertise_options"][:2])
    L.level_up(ch, "bard", subclass="College of Lore", spells=p["spell_options"][:1], expertise=p["expertise_options"][:2])
    assert len(ch.get("bard")["proficiencies"]["expertise"]) == 2
    assert ch.slots("bard") == {1: (4, 0), 2: (2, 0)}


def test_con_increase_counts_for_earlier_levels(party):
    ch = Characters(Repo(), "t")
    for _ in range(2):                                               # to level 3; level 4 brings the increase
        L.level_up(ch, "barbarian", subclass="Path of the Berserker" if ch.get("barbarian")["level"] == 2 else None)
    before = ch.get("barbarian")
    con = before["abilities"]["con"]
    assert con % 2 == 1                                              # odd: +1 raises the modifier
    L.level_up(ch, "barbarian", asi={"con": 1, "str": 1})
    after = ch.get("barbarian")
    assert after["hp"]["max"] - before["hp"]["max"] == 7 + (con + 1 - 10) // 2 + 3   # new level + one for each earlier level


def test_cli(party, capsys):
    dm("use", "t", "barbarian", "Rage")
    dm("rest", "t", "barbarian", "long")
    dm("levelup", "t", "barbarian")
    assert "now level 2" in capsys.readouterr().out
    dm("validate")


def test_console_features_and_level_up(party):
    at = st_testing.AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app", "player.py"), default_timeout=30)
    at.query_params["campaign"] = "t"
    at.query_params["char"] = "barbarian"
    at.query_params["view"] = "features"
    at.run()
    assert not at.exception, at.exception
    next(b for b in at.button if b.key == "pfeat-use-Rage").click()
    at.run()
    assert feats("barbarian")["Rage"]["uses"]["used"] == 1
    at.query_params["view"] = "sheet"
    at.run()
    at.toggle(key="plvl-open").set_value(True).run()
    next(b for b in at.button if b.key == "plvl-go").click()
    at.run()
    assert not at.exception, at.exception
    assert Characters(Repo(), "t").get("barbarian")["level"] == 2
