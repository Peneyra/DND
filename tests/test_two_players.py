"""Bug from the 2026-12-06 playtest: two players building at once, and picking a character that's in use."""
import os

import pytest

from dmkit import cli
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.presence import taken_by_others, touch
from test_builder import RULES, spec

st_testing = pytest.importorskip("streamlit.testing.v1")
APP = os.path.join(os.path.dirname(__file__), "..", "app", "player.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def camp(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    dm("session", "start", "t")
    return repo_copy


def add(name, player):
    s = spec("human", "fighter", "soldier")
    s["name"], s["id"], s["player"] = name, name.lower(), player
    Characters(Repo(), "t").add(RULES.build(s))


def screen(**params):
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    for k, v in params.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, at.exception
    return at


def test_building_survives_someone_else_finishing(camp):
    anthony = screen(seat="anthony")
    anthony.text_input(key="pbuild-name").set_value("Vex").run()
    add("Thym", "Aevix")                                   # Aevix finishes first, on his own screen
    anthony.run()                                          # Anthony's next tap
    assert anthony.text_input(key="pbuild-name").value == "Vex"
    box = next(e for e in anthony.expander if e.label == "Make a new character")
    assert box.proto.expanded                              # still open, not snapped shut


def test_a_character_in_play_is_not_offered(camp):
    add("Thym", "Aevix")
    add("Vex", "Anthony")
    aevix = screen(campaign="t", char="thym", seat="aevix")   # Aevix is playing Thym
    assert any("**Thym**" in m.value for m in aevix.markdown)
    assert "thym" in taken_by_others(Repo(), "t", "anthony")
    anthony = screen(seat="anthony")
    opts = anthony.radio[0].options
    assert len(opts) == 1 and opts[0].startswith("**Vex**")    # only his own is offered
    assert any("Being played on other screens: Thym" in c.value for c in anthony.caption)


def test_a_bookmark_to_someone_elses_character_is_refused(camp):
    add("Thym", "Aevix")
    touch(Repo(), "t", "thym", "Thym", "aevix")
    anthony = screen(campaign="t", char="thym", seat="anthony")
    assert any("already being played on another screen" in w.value for w in anthony.warning)
    assert anthony.title[0].value == "Who are you playing?"


def test_refresh_keeps_your_own_character(camp):
    add("Thym", "Aevix")
    touch(Repo(), "t", "thym", "Thym", "aevix")
    again = screen(campaign="t", char="thym", seat="aevix")    # same seat after a refresh
    assert any("**Thym**" in m.value for m in again.markdown)


def test_switch_character_frees_it(camp):
    add("Thym", "Aevix")
    aevix = screen(campaign="t", char="thym", seat="aevix")
    next(b for b in aevix.button if b.label == "Switch character").click()
    aevix.run()
    assert "thym" not in taken_by_others(Repo(), "t", "anthony")
