"""Headless tests of the player view, with a focus on what players must not see."""
import os

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
from dmkit import cli  # noqa: E402
from dmkit.combat import Encounter  # noqa: E402
from dmkit.data import Repo  # noqa: E402
from dmkit.session import Session  # noqa: E402

APP = os.path.join(os.path.dirname(__file__), "..", "app", "player.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


def everything(at) -> str:
    parts = [m.value for m in (*at.markdown, *at.success, *at.warning, *at.error, *at.caption, *at.title, *at.subheader)]
    parts += [f"{m.label} {m.value}" for m in at.metric]
    return "\n".join(str(p) for p in parts)


@pytest.fixture
def table(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    dm("character", "new", "t", "brandon", "--name", "Brandon", "--player", "Sam", "--class", "rogue",
       "--race", "human", "--abilities", "10,16,12,13,11,14", "--hp", 9, "--ac", 14)
    dm("character", "new", "t", "mira", "--name", "Mira", "--player", "Jo", "--class", "cleric",
       "--race", "dwarf", "--abilities", "12,10,14,10,16,11", "--hp", 10, "--ac", 16)
    return repo_copy


def open_as(char):
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    at.query_params["campaign"] = "t"
    at.query_params["char"] = char
    at.run()
    assert not at.exception, at.exception
    return at


def test_picker_when_no_character_chosen(table):
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert at.title[0].value == "Who are you playing?"
    assert {o.split(" · ")[0].strip("*") for o in at.radio[0].options} == {"Brandon", "Mira"}
    assert any("Human Rogue 1 · played by Sam" in o for o in at.radio[0].options)


def test_chat_campaign_never_offered(table):
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    at.query_params["campaign"] = "chat"
    at.run()
    assert not at.exception
    assert "Who are you playing?" in everything(at)  # fell back to the table campaign


def test_sheet_and_rolling(table):
    at = open_as("brandon")
    text = everything(at)
    assert "**Brandon**" in text and "HP **9** of 9 · AC **14**" in text
    at.query_params["view"] = "roll"
    at.session_state["roll-path"] = ["skill"]                                 # Roll › Skill check
    at.run()
    assert next(b for b in at.button if b.key == "chk-stealth").disabled     # no session yet
    dm("session", "start", "t", "--seed", "p")
    at.run()
    stealth = next(b for b in at.button if b.key == "chk-stealth")
    assert stealth.label.endswith("+3")                                       # one tap, bonus on the button
    stealth.click()
    at.run()
    assert not at.exception, at.exception
    roll = [e for e in Session(Repo(), "t").events() if e["type"] == "roll"][-1]
    assert roll["who"] == "Brandon" and roll["reason"] == "Stealth"
    assert any(s.value.startswith("Stealth check: **") and "Rolled" in s.value for s in at.success)
    assert at.session_state["roll-mode"] == "Normal"


def test_hidden_information(table):
    dm("session", "start", "t", "--seed", "p")
    dm("roll", "t", "d20", "--who", "DM", "--why", "secret perception for the guards")
    enc = Encounter(Repo(), "t")
    enc.start("Docks")
    enc.add_pc("brandon", init=15)
    enc.add_npc("kaelthorn", init=20)
    enc.add_template(1, "security", count=1, init=10)
    enc.apply("warehouse-guard", -15)                 # 3/18 left: bloodied
    at = open_as("mira")
    text = everything(at)
    assert "Kaelthorn" not in text and "Unknown orc" in text      # name hidden until revealed
    assert "55/55" not in text and "healthy" in text              # monster HP hidden
    assert "3/18" not in text and "bloodied" in text
    assert "Brandon · 9/9" in text                                # party HP visible
    assert "secret perception" not in text                        # DM rolls hidden
    enc.reveal("kaelthorn")
    at.run()
    assert "Kaelthorn" in everything(at)


def test_your_turn_banner(table):
    dm("session", "start", "t")
    enc = Encounter(Repo(), "t")
    enc.start()
    enc.add_pc("brandon", init=15)
    enc.next_turn()
    at = open_as("brandon")
    assert any("Your turn!" in s.value for s in at.success)
