"""Headless tests of the Streamlit DM view, driving it like a user would."""
import os

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
from dmkit import cli  # noqa: E402
from dmkit.data import Repo  # noqa: E402

APP = os.path.join(os.path.dirname(__file__), "..", "app", "dm.py")


def dm(*args):
    return cli.main([str(a) for a in args])


@pytest.fixture
def app(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    dm("character", "new", "t", "brandon", "--name", "Brandon", "--player", "Sam", "--class", "rogue",
       "--race", "human", "--abilities", "10,16,12,13,11,14", "--hp", 9, "--ac", 14)
    at = st_testing.AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def click(at, label):
    for b in at.button:
        if b.label == label:
            b.click()
            at.run()
            assert not at.exception, at.exception
            return at
    raise AssertionError(f"no button {label!r}; have {[b.label for b in at.button]}")


def messages(at):
    return [m.value for m in (*at.success, *at.error, *at.warning, *at.toast)]


def test_loads_and_needs_a_session(app):
    assert app.title[0].value == "DM view"
    assert any("No session open" in w.value for w in app.warning)


def test_session_scenario_and_flags(app):
    click(app, "Start session")
    assert Repo().campaign("t")["current_session"] == 1
    click(app, "Start scenario")                           # scenario 0 is first
    click(app, "Complete task 1")
    assert Repo().campaign("t").get("flags") in (None, [])  # asks first
    click(app, "Yes, complete task 1")
    camp = Repo().campaign("t")
    assert "recovered_at_fiddle" in camp["flags"]
    click(app, "Complete task 3")                          # raid rumor starts scenario 2
    click(app, "Yes, complete task 3")
    assert Repo().campaign("t")["scenarios"]["2"]["status"] == "active"


def test_combat_from_the_browser(app):
    click(app, "Start session")
    click(app, "Start encounter")
    app.radio(key="add-kind").set_value("Scenario template").run()
    app.selectbox(key="add-tpl").set_value("1:security")
    app.number_input(key="add-tpl-n").set_value(2)
    press(app, "add-go-tpl")
    app.radio(key="add-kind").set_value("Party member").run()
    app.number_input(key="add-init").set_value(30)
    press(app, "add-go-pc")
    click(app, "Next turn ▶")
    assert any("Brandon's turn" in m for m in messages(app))
    assert any("Brandon's turn" in m.value for m in app.markdown)          # the turn banner
    att = next(s for s in app.selectbox if s.label == "Attacker")
    assert att.value == "brandon"                                          # follows the turn
    assert next(s for s in app.selectbox if s.label == "Target").value.startswith("warehouse-guard")
    press(app, "atk-go")
    assert any("vs AC" in m for m in messages(app))
    press(app, "end-enc")
    press(app, "end-enc-yes")
    assert (Repo().paths.campaign("t") / "encounters" / "0001.yaml").exists()


def test_errors_show_instead_of_crashing(app):
    click(app, "Start session")
    click(app, "Start encounter")
    app.radio(key="add-kind").set_value("Custom").run()
    press(app, "add-go-custom")                             # no name
    assert any("need a name" in e.value for e in app.error)


def press(at, key):
    next(b for b in at.button if b.key == key).click()
    at.run()
    assert not at.exception, at.exception


def test_dice_and_party_checks(app):
    click(app, "Start session")
    press(app, "roll-brandon")
    assert any("STR check: d20" in m for m in messages(app))
    press(app, "FormSubmitter:dice-Roll")
    assert any("d20:" in m and "STR" not in m for m in messages(app))
    from dmkit.session import Session
    rolls = [e for e in Session(Repo(), "t").events() if e["type"] == "roll"]
    assert len(rolls) == 2


def test_chat_campaign_hidden_by_default(app):
    box = next(s for s in app.selectbox if s.label == "Campaign")
    assert "chat" not in box.options
    next(c for c in app.checkbox if c.label == "Show chat campaigns").check()
    app.run()
    assert "chat" in next(s for s in app.selectbox if s.label == "Campaign").options
