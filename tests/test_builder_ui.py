"""Drive the character builder through the DM view and the player view."""
import os

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
from dmkit import cli  # noqa: E402
from dmkit.builder import slug, Rules  # noqa: E402
from dmkit.characters import Characters  # noqa: E402
from dmkit.data import Repo  # noqa: E402
from test_builder import auto_picks  # noqa: E402

HERE = os.path.dirname(__file__)
PB = {"str": 8, "dex": 15, "con": 14, "int": 12, "wis": 10, "cha": 13}   # 27 points


def fill(at, key, race, cls, bg, name, player=None):
    at.text_input(key=f"{key}-name").set_value(name)
    if player:
        at.text_input(key=f"{key}-player").set_value(player)
    at.selectbox(key=f"{key}-race").set_value(race)
    at.selectbox(key=f"{key}-class").set_value(cls)
    at.selectbox(key=f"{key}-bg").set_value(bg)
    at.run()
    for a, v in PB.items():
        at.number_input(key=f"{key}-ab-{a}-point-buy").set_value(v)
    at.run()
    sig = f"{race}|{cls}|{bg}"
    rules = Rules(Repo().paths.root)
    picks = auto_picks(race, cls, bg, base=PB)
    for ch in rules.choices(race, cls, bg):
        if ch.kind == "ability":
            at.multiselect(key=f"{key}-{sig}-{ch.id}").set_value(picks[ch.id])
    at.run()
    scores = rules.final_scores(race, PB, picks.get("ability-bonus"))
    parent = {}
    for ch in rules.choices(race, cls, bg, scores):
        for sub in rules.subchoices(ch, picks[ch.id][0]) if ch.kind == "equipment" else []:
            parent[sub.id] = slug(picks[ch.id][0])
    for second in (False, True):  # set parent picks first; then the picks they open appear
        for ch in rules.choices(race, cls, bg, scores, picks):
            if ch.kind == "ability" or (ch.id in parent) != second:
                continue
            wkey = f"{key}-{sig}-{ch.id}" + (f"-{parent[ch.id]}" if ch.id in parent else "")
            if ch.count == 1:
                at.selectbox(key=wkey).set_value(picks[ch.id][0])
            else:
                at.multiselect(key=f"{wkey}-{ch.count}").set_value(picks[ch.id])
        at.run()
    assert not at.exception, at.exception


@pytest.fixture
def camp(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    cli.main(["campaign", "new", "t"])
    return repo_copy


def test_dm_builds_a_character(camp):
    at = st_testing.AppTest.from_file(os.path.join(HERE, "..", "app", "dm.py"), default_timeout=30)
    at.run()
    btn = at.button(key="dmbuild-create")
    assert btn.disabled                                     # nothing filled in yet
    fill(at, "dmbuild", "half-elf", "rogue", "criminal", "Vex", player="Sam")
    assert any(s.value.startswith("Ready: Vex") for s in at.success)
    at.button(key="dmbuild-create").click()
    at.run()
    assert not at.exception, at.exception
    vex = Characters(Repo(), "t").get("vex")
    assert vex["class"] == "rogue" and len(vex["proficiencies"]["skills"]) == 2 + 2 + 4
    assert Repo().campaign("t")["party"] == ["vex"]


def test_player_builds_when_party_is_empty(camp):
    at = st_testing.AppTest.from_file(os.path.join(HERE, "..", "app", "player.py"), default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    assert any("Make one below" in i.value for i in at.info)
    fill(at, "pbuild", "dwarf (hill)", "cleric", "acolyte", "Mira", player="Jo")
    at.button(key="pbuild-create").click()
    at.run()
    assert not at.exception, at.exception
    assert "mira" in Characters(Repo(), "t").ids()
    assert any(r.options == ["Mira"] for r in at.radio)      # now offered in the picker


def test_ability_method_setting(camp):
    at = st_testing.AppTest.from_file(os.path.join(HERE, "..", "app", "dm.py"), default_timeout=30)
    at.run()
    assert at.selectbox(key="ability-method").value == "point-buy"             # the default
    at.selectbox(key="ability-method").set_value("standard-array")
    at.run()
    assert not at.exception, at.exception
    assert Repo().campaign("t")["rules"]["ability_method"] == "standard-array"
