"""The story feed: dmkit, the command line, the DM view's push buttons, and the player view."""
import os

import pytest

from dmkit import cli
from dmkit.data import Repo
from dmkit.session import Session
from dmkit.story import Story, task_paragraphs

st_testing = pytest.importorskip("streamlit.testing.v1")
HERE = os.path.dirname(__file__)
DM_APP = os.path.join(HERE, "..", "app", "dm.py")
PLAYER_APP = os.path.join(HERE, "..", "app", "player.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def table(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    dm("character", "new", "t", "brandon", "--name", "Brandon", "--player", "Sam", "--class", "rogue",
       "--race", "human", "--abilities", "10,16,12,13,11,14", "--hp", 9, "--ac", 14)
    return repo_copy


def task(sid, tid):
    return next(t for t in Repo().scenarios()[sid]["tasks"] if t["taskId"] == tid)


def test_paragraphs_are_verbatim():
    t = task(0, 1)
    assert task_paragraphs(t, "events") == t["events"]
    results = task_paragraphs(t, "results")
    assert results[0] == "The adventurer can now focus on his surroundings"
    door = t["completionInstructions"]["results"][1]["twoConversationsWithinEarshot"][0]
    assert results[1] == f"{door['group']}: {door['discussion']}"
    assert task_paragraphs(task(0, 2), "events") == ["Initiate scenario with id_scene 1."]


def test_post_retract_and_needs_a_session(table):
    story = Story(Repo(), "t")
    assert story.entries() == []
    with pytest.raises(Exception, match="no open session"):
        story.post("hello")
    Session(Repo(), "t").start("seed")
    with pytest.raises(ValueError):
        story.post("   ")
    a = story.post("The door creaks.")
    posts = story.post_task(0, 1)
    assert [e["id"] for e in [a, *posts]] == [0, 1, 2, 3, 4]
    assert posts[0]["source"] == {"scenario": 0, "task": 1, "part": "events", "line": 0}
    assert posts[0]["text"] == task(0, 1)["events"][0]
    story.retract(0)
    assert [e["id"] for e in story.entries()] == [1, 2, 3, 4]
    with pytest.raises(ValueError):
        story.retract(0)
    one = story.post_task(0, 1, "results", 2)
    assert len(one) == 1 and one[0]["text"].startswith("By the stage: ")
    with pytest.raises(ValueError):
        story.post_task(0, 1, "events", 99)


def test_summary_lists_what_was_told(table):
    s = Session(Repo(), "t")
    s.start("seed")
    story = Story(Repo(), "t")
    story.post("Kept line")
    story.post("Retracted line")
    story.retract(1)
    summary = s.end().read_text(encoding="utf-8")
    assert "## Told to the table\n- Kept line\n" in summary
    assert "Retracted line" not in summary


def test_cli(table, capsys):
    dm("session", "start", "t")
    dm("tell", "t", "Rain on the shutters.")
    dm("tell", "t", "--scenario", 0, "--task", 1, "--line", 1)
    dm("story", "t", "--retract", 0)
    capsys.readouterr()
    dm("story", "t")
    out = capsys.readouterr().out
    assert "Rain" not in out and task(0, 1)["events"][1] in out
    assert cli.main(["tell", "t"]) == 1  # no text and no task is refused


def click(at, label=None, key=None):
    for b in at.button:
        if (label is not None and b.label == label) or (key is not None and b.key == key):
            b.click()
            at.run()
            assert not at.exception, at.exception
            return at
    raise AssertionError(f"no button {label or key!r}; have {[b.label for b in at.button]}")


def test_dm_view_pushes_and_player_sees(table):
    at = st_testing.AppTest.from_file(DM_APP, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    click(at, "Start session")
    click(at, "Start scenario")
    at.toggle(key="read-0-1").set_value(True).run()             # open the task's text
    click(at, label="📣 Push all events")
    click(at, key="push-0-1-results-1")
    at.text_area[0].input("A cold wind.")
    click(at, "📣 Post to players")
    texts = [e["text"] for e in Story(Repo(), "t").entries()]
    t1 = task(0, 1)
    assert texts[:4] == t1["events"]
    assert texts[4].startswith("By the door: ")
    assert texts[5] == "A cold wind."

    click(at, key="retract-0")
    assert len(Story(Repo(), "t").entries()) == 6                 # asks first
    click(at, key="retract-0-yes")
    assert [e["id"] for e in Story(Repo(), "t").entries()][0] == 1

    pv = st_testing.AppTest.from_file(PLAYER_APP, default_timeout=30)
    pv.query_params["campaign"] = "t"
    pv.query_params["char"] = "brandon"
    pv.run()
    assert not pv.exception, pv.exception
    texts = [m.value for m in pv.markdown]
    shown = "\n".join(texts)
    assert texts.index("A cold wind.") < texts.index(t1["events"][1])   # newest on top
    assert t1["events"][1] in shown
    assert t1["events"][0] not in shown                     # retracted
    assert any(e.label.startswith("Earlier") for e in pv.expander)


def test_player_view_quiet_without_posts(table):
    dm("session", "start", "t")
    pv = st_testing.AppTest.from_file(PLAYER_APP, default_timeout=30)
    pv.query_params["campaign"] = "t"
    pv.query_params["char"] = "brandon"
    pv.run()
    assert not pv.exception, pv.exception
    assert not any("Story" in s.value for s in pv.subheader)
