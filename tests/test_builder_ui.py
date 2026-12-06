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
PLAYER = os.path.join(HERE, "..", "app", "player.py")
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
        at.session_state[f"{key}-score-point-buy-{a}"] = v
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
        for sub in rules.subchoices(ch, picks[ch.id][0], cls) if ch.kind in ("equipment", "subclass") else []:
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
    assert any(len(r.options) == 1 and r.options[0].startswith("**Mira**") for r in at.radio)  # now offered in the picker


def test_ability_method_setting(camp):
    at = st_testing.AppTest.from_file(os.path.join(HERE, "..", "app", "dm.py"), default_timeout=30)
    at.run()
    assert at.selectbox(key="ability-method").value == "point-buy"             # the default
    at.selectbox(key="ability-method").set_value("standard-array")
    at.run()
    assert not at.exception, at.exception
    assert Repo().campaign("t")["rules"]["ability_method"] == "standard-array"


# ---------- playtest polish (S11, 2026-12-06) ----------
def test_plus_minus_buttons_follow_point_buy(camp):
    at = st_testing.AppTest.from_file(PLAYER, default_timeout=30)
    at.query_params["campaign"] = "t"
    at.run()
    key = "pbuild"
    up = lambda a: next(b for b in at.button if b.key == f"{key}-up-{a}")  # noqa: E731
    for _ in range(7):                       # 8 -> 15 costs 9
        up("str").click()
        at.run()
    assert at.session_state[f"{key}-score-point-buy-str"] == 15
    assert up("str").disabled                # 15 is the point-buy cap
    for a in ("dex", "con"):
        for _ in range(7):
            up(a).click()
            at.run()
    assert at.session_state[f"{key}-score-point-buy-con"] == 15   # 27 points spent
    assert up("int").disabled                                      # nothing left
    assert any("0 of 27 points left" in m.value for m in at.markdown)
    next(b for b in at.button if b.key == f"{key}-dn-con").click()
    at.run()
    assert at.session_state[f"{key}-score-point-buy-con"] == 14 and not up("int").disabled
    assert not at.exception, at.exception


def test_multi_pick_counter_and_labels(camp):
    at = st_testing.AppTest.from_file(PLAYER, default_timeout=30)
    at.query_params["campaign"] = "t"
    at.run()
    at.selectbox(key="pbuild-race").set_value("human")
    at.selectbox(key="pbuild-class").set_value("fighter")
    at.selectbox(key="pbuild-bg").set_value("acolyte")
    at.run()
    sig = "human|fighter|acolyte"
    langs = next(m for m in at.multiselect if m.key.startswith(f"pbuild-{sig}-languages"))
    need = int(langs.label.split("(pick ")[1].rstrip(")"))           # human 1 + acolyte 2
    langs.set_value(langs.options[:need]).run()
    assert any(c.value == f"✓ {need} of {need} picked" for c in at.caption)
    langs = next(m for m in at.multiselect if m.key.startswith(f"pbuild-{sig}-languages"))
    langs.set_value(langs.options[:need + 1]).run()                  # one too many: told, not blocked
    assert any(f"only {need} allowed. Remove 1" in c.value for c in at.caption)
    gear = at.selectbox(key=f"pbuild-{sig}-class-equip-1")
    assert any("Martial Weapon and Shield (pick one of" in str(o) for o in gear.options), gear.options
    assert any("Handaxe x2 (1d6 slashing" in str(o) for o in at.selectbox(key=f"pbuild-{sig}-class-equip-2").options)
    assert not at.exception, at.exception


def test_about_panel_and_title_case(camp):
    at = st_testing.AppTest.from_file(PLAYER, default_timeout=30)
    at.query_params["campaign"] = "t"
    at.run()
    at.selectbox(key="pbuild-race").set_value("dragonborn")
    at.selectbox(key="pbuild-class").set_value("barbarian")
    at.run()
    at.toggle(key="pbuild-about").set_value(True).run()
    assert not at.exception, at.exception
    text = "\n".join(m.value for m in at.markdown)
    assert "**Ability bonuses:** +2 STR, +1 CHA" in text and "**Breath Weapon.**" in text
    assert "**Hit points at level 1:** 12 + CON modifier (d12 hit die)" in text
    anc = next(s for s in at.selectbox if s.label == "Draconic ancestry")
    assert "Black Dragon Breath" in anc.options
