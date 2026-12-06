"""S25: both views open on the campaign with a live session, and players are told when they're in the wrong one."""
import os

import pytest

from dmkit import cli
from dmkit.data import Repo

st_testing = pytest.importorskip("streamlit.testing.v1")
HERE = os.path.dirname(__file__)
DM_APP = os.path.join(HERE, "..", "app", "dm.py")
PLAYER_APP = os.path.join(HERE, "..", "app", "player.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def two(repo_copy, monkeypatch):
    """Campaign "a" comes first in the list but only "b" has a session open."""
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    for c in ("a", "b"):
        dm("campaign", "new", c)
        dm("character", "new", c, "pc", "--name", f"Hero {c}", "--player", "Sam", "--class", "rogue",
           "--race", "human", "--abilities", "10,16,12,13,11,14", "--hp", 9, "--ac", 14)
    dm("session", "start", "b")
    return repo_copy


def run(app, **params):
    at = st_testing.AppTest.from_file(app, default_timeout=30)
    for k, v in params.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, at.exception
    return at


def text(at):
    return "\n".join(str(m.value) for m in (*at.caption, *at.warning, *at.markdown, *at.title))


def test_live_campaign_ids(two):
    assert Repo().live_campaign_ids() == ["b"]
    assert Repo().live_campaign_ids(["a"]) == []


def test_player_defaults_to_live_campaign(two):
    at = run(PLAYER_APP)
    box = at.selectbox[0]
    assert box.value == "b"
    assert "b · live" in box.options and "a" in box.options
    assert "Campaign **b** · session 1 live" in text(at)


def test_player_in_wrong_campaign_gets_switch(two):
    at = run(PLAYER_APP, campaign="a", char="pc")
    assert "No game is running in **a**. Your DM's game is in **b**." in text(at)
    next(b for b in at.button if b.label == "Switch to b").click()
    at.run()
    assert not at.exception, at.exception
    assert at.query_params["campaign"] == "b"
    assert "char" not in at.query_params                    # pick a character in the new campaign
    assert at.title[0].value == "Who are you playing?"


def test_player_with_nothing_live(two):
    dm("session", "end", "b")
    at = run(PLAYER_APP, campaign="a", char="pc")
    assert "no session running yet" in text(at)
    assert not at.warning


def test_dm_view_opens_live_campaign(two):
    at = run(DM_APP)
    box = at.selectbox(key="campaign")
    assert box.value == "b"
    assert "b · live" in box.options
    box.set_value("a").run()                                # the DM can still pick another
    assert not at.exception, at.exception
    assert at.selectbox(key="campaign").value == "a"
