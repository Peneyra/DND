"""UX review quick fixes (2026-12-06): confirmations, start here, presence, log sentences, CLI."""
import os
import time

import pytest

from dmkit import cli
from dmkit.data import Repo
from dmkit.presence import touch, who_is_here
from dmkit.session import Session, describe
from test_builder import RULES

st_testing = pytest.importorskip("streamlit.testing.v1")
DM = os.path.join(os.path.dirname(__file__), "..", "app", "dm.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def camp(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    return repo_copy


def test_start_here_when_no_campaigns(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    at = st_testing.AppTest.from_file(DM, default_timeout=30).run()
    assert not at.exception, at.exception
    assert any("Start here" in m.value for m in at.markdown)


def test_end_session_asks_first(camp):
    at = st_testing.AppTest.from_file(DM, default_timeout=30).run()
    next(b for b in at.button if b.label == "Start session").click().run()
    next(b for b in at.button if b.key == "end-session").click().run()
    assert Repo().campaign("t")["current_session"] == 1
    assert any("End session 1?" in w.value for w in at.warning)
    next(b for b in at.button if b.key == "end-session-no").click().run()
    assert Repo().campaign("t")["current_session"] == 1
    next(b for b in at.button if b.key == "end-session").click().run()
    next(b for b in at.button if b.key == "end-session-yes").click().run()
    assert Repo().campaign("t")["current_session"] is None
    assert not at.exception, at.exception


def test_not_started_scenarios_have_a_visible_start(camp):
    dm("session", "start", "t")
    at = st_testing.AppTest.from_file(DM, default_timeout=30).run()
    starts = [b for b in at.button if b.label == "Start scenario"]
    assert len(starts) == len(Repo().scenarios())
    assert not any(e.label.startswith("Scenario 1") for e in at.expander)


def test_presence(camp):
    assert who_is_here(Repo(), "t") == []
    touch(Repo(), "t", "thym", "Thym", "seat-a")
    assert who_is_here(Repo(), "t") == ["Thym"]
    p = Repo().paths.campaign("t") / ".presence" / "thym"
    old = time.time() - 60
    os.utime(p, (old, old))
    assert who_is_here(Repo(), "t") == []


def test_log_sentences():
    assert describe({"type": "encounter_start", "encounter": 1, "name": "Bar brawl"}) == "⚔️ Started encounter: Bar brawl"
    assert describe({"type": "task_complete", "scenario": 0, "task": 1, "flags_set": ["recovered_at_fiddle"]}) \
        == "Completed scenario 0 task 1. Set: Recovered at fiddle"
    assert describe({"type": "money", "character": "thym", "spent_cp": 150}) == "thym paid 1 gp 5 sp"
    assert "{" not in describe({"type": "something_new", "a": 1})


def test_cli_help_and_unquoted_tell(camp, capsys):
    assert cli.main([]) == 0
    assert "Common commands" in capsys.readouterr().out
    dm("session", "start", "t")
    dm("tell", "t", "The", "door", "bangs", "open.")
    from dmkit.story import Story
    assert Story(Repo(), "t").entries()[-1]["text"] == "The door bangs open."


def test_granted_skills_not_offered_again():
    ch = next(c for c in RULES.choices("elf (high)", "rogue", "criminal") if c.id == "class-skills")
    assert not {"perception", "deception", "stealth"} & set(ch.options)
