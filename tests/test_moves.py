"""S44: players answer the DM in the app; the endpoint keeps the DM's clock."""
import os
from datetime import timedelta

import pytest

from dmkit import agent, cli, moves
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.presence import touch
from dmkit.story import Story
from test_builder import RULES, spec


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def table(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    for name, cid, race, cls in (("Dalsam", "dalsam", "half-orc", "monk"), ("Icarum", "icarum", "tiefling", "warlock")):
        s = spec(race, cls, "sage")
        s["name"], s["id"], s["player"] = name, cid, "x"
        Characters(Repo(), "t").add(RULES.build(s))
    dm("session", "start", "t", "--seed", "m")
    dm("campaign", "mode", "t", "ai")
    return repo_copy


def at(minutes, seconds=0):
    p = moves.prompt(Repo(), "t")
    return moves._t(p) + timedelta(minutes=minutes, seconds=seconds)


def post(**kw):
    return Story(Repo(), "t").post("You wake in a booth.", options=["Order stew", "Follow the fiddler"], **kw)


def test_nothing_posted_means_open_the_scene(table):
    assert moves.status(Repo(), "t")["decision"] == "act"


def test_one_player_on_screen_suggests(table):
    """Aevix's question: one player on screen who suggests. The DM acts once reading time is over."""
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    post()
    moves.suggest(Repo(), "t", "dalsam", "Order stew")
    assert moves.status(Repo(), "t", at(1))["decision"] == "wait"        # reading time still running
    st = moves.status(Repo(), "t", at(4, 1))
    assert st["decision"] == "act" and st["in_play"] == ["dalsam"]      # 1 of 1 is in


def test_two_on_screen_waits_for_both_then_standby(table):
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    touch(Repo(), "t", "icarum", "Icarum", "seat-b")
    post()
    moves.suggest(Repo(), "t", "dalsam", "Order stew")
    st = moves.status(Repo(), "t", at(9))
    assert st["decision"] == "wait" and st["waiting_on"] == ["icarum"] and st["stage"] == "every 30s"
    assert moves.status(Repo(), "t", at(12))["stage"] == "every minute"
    assert moves.status(Repo(), "t", at(20, 1))["decision"] == "standby"
    moves.suggest(Repo(), "t", "icarum", "Search the booth for my pack")    # typed, not an option
    assert moves.status(Repo(), "t", at(20, 2))["decision"] == "act"


def test_commit_waits_out_the_undo_then_decides(table):
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    touch(Repo(), "t", "icarum", "Icarum", "seat-b")
    post()
    e = moves.suggest(Repo(), "t", "icarum", "Follow the fiddler", commit=True)
    t0 = moves._t(e)
    assert moves.status(Repo(), "t", t0 + timedelta(seconds=1))["pending_commit"]["name"] == "Icarum"
    st = moves.status(Repo(), "t", t0 + timedelta(seconds=4))
    assert st["decision"] == "act" and st["committed"]["text"] == "Follow the fiddler"   # no reading time needed


def test_anyone_can_undo_a_commit(table):
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    touch(Repo(), "t", "icarum", "Icarum", "seat-b")
    post()
    moves.suggest(Repo(), "t", "icarum", "Follow the fiddler", commit=True)
    moves.undo(Repo(), "t", "dalsam")
    st = moves.status(Repo(), "t", at(1))
    assert "pending_commit" not in st and st["decision"] == "wait"
    m = next(m for m in st["moves"] if m["char"] == "icarum")
    assert m["commit"] is False and m["undone_by"] == "Dalsam"            # still counts as a suggestion


def test_wake_restarts_the_clock(table):
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    post()
    assert moves.status(Repo(), "t", at(25))["decision"] == "standby"
    out = agent.do(Repo(), {"campaign": "t", "do": [{"wake": True}], "state": True})
    assert out["results"][0]["ok"] and out["state"]["moves"]["stage"] == "reading"


def test_roll_request_counts_as_an_answer(table):
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    Story(Repo(), "t").post("Something creaks upstairs.", rolls=[{"char": "dalsam", "check": "perception"}])
    assert moves.status(Repo(), "t", at(5))["waiting_on"] == ["dalsam"]
    Characters(Repo(), "t").check("dalsam", "perception")
    st = moves.status(Repo(), "t", at(5))
    assert st["decision"] == "act" and st["rolled"]["dalsam"]["total"]


def test_new_post_is_a_new_prompt(table):
    touch(Repo(), "t", "dalsam", "Dalsam", "seat-a")
    post()
    moves.suggest(Repo(), "t", "dalsam", "Order stew")
    Story(Repo(), "t").post("The stew arrives.", options=["Eat"])
    st = moves.status(Repo(), "t")
    assert st["moves"] == [] and st["prompt"]["options"] == ["Eat"]


def test_agent_tell_with_options_and_wait(table):
    out = agent.do(Repo(), {"campaign": "t", "do": [{"tell": "A door.", "options": ["Open it", "Knock"]}]})
    assert out["results"][0]["text"] == "A door." and out["state"]["moves"]["prompt"]["options"] == ["Open it", "Knock"]
    w = agent.wait(Repo(), "t", timeout=0)
    assert w["decision"] == "wait" and w["check_again_in"] > 0


def test_console_suggest_and_commit(table):
    st_testing = pytest.importorskip("streamlit.testing.v1")
    post()
    at_ = st_testing.AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app", "player.py"),
                                       default_timeout=30)
    at_.query_params.update({"campaign": "t", "char": "dalsam", "seat": "s1"})
    at_.run()
    assert not at_.exception, at_.exception
    pid = moves.prompt(Repo(), "t")["id"]
    at_.radio(key=f"mv-pick-{pid}").set_value("Order stew").run()
    next(b for b in at_.button if b.key == f"mv-suggest-{pid}").click().run()
    assert not at_.exception, at_.exception
    st = moves.status(Repo(), "t")
    assert st["moves"][0]["text"] == "Order stew" and not st["moves"][0]["commit"]
    next(b for b in at_.button if b.key == f"mv-commit-{pid}").click().run()
    assert moves.status(Repo(), "t").get("pending_commit")
    assert any("committed" in w.value for w in at_.warning)


def test_dm_view_shows_moves(table):
    st_testing = pytest.importorskip("streamlit.testing.v1")
    post()
    moves.suggest(Repo(), "t", "icarum", "Follow the fiddler")
    at_ = st_testing.AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app", "dm.py"), default_timeout=30)
    at_.run()
    assert not at_.exception, at_.exception
    text = "\n".join(m.value for m in at_.markdown) + "\n".join(c.value for c in at_.caption)
    assert "Player moves" in text and "Icarum suggested: Follow the fiddler" in text


def test_post_without_options_shows_just_a_box(table):
    st_testing = pytest.importorskip("streamlit.testing.v1")
    Story(Repo(), "t").post("Rain on the shutters.")
    at_ = st_testing.AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app", "player.py"),
                                       default_timeout=30)
    at_.query_params.update({"campaign": "t", "char": "dalsam", "seat": "s1"})
    at_.run()
    pid = moves.prompt(Repo(), "t")["id"]
    assert not [r for r in at_.radio if r.key == f"mv-pick-{pid}"]
    at_.text_input(key=f"mv-text-{pid}").set_value("I listen at the door").run()
    next(b for b in at_.button if b.key == f"mv-suggest-{pid}").click().run()
    assert moves.status(Repo(), "t")["moves"][0]["text"] == "I listen at the door"
