"""S43: the agent endpoint an AI DM uses, and the AI / human mode switch."""
import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from dmkit import agent, cli
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.story import Story
from test_builder import RULES, spec


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def camp(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    s = spec("human", "fighter", "soldier")
    s["name"], s["id"], s["player"] = "Thym", "thym", "Aevix"
    Characters(Repo(), "t").add(RULES.build(s))
    dm("session", "start", "t", "--seed", "a")
    return repo_copy


def test_human_mode_refuses_writes(camp):
    out = agent.do(Repo(), {"campaign": "t", "do": [{"tell": "Hello"}]})
    assert "human mode" in out["error"] and Story(Repo(), "t").entries() == []


def test_tell_roll_and_cli_lines(camp):
    dm("campaign", "mode", "t", "ai")
    text = "The barkeep looks up.\n\nRain hammers the shutters."
    out = agent.do(Repo(), {"campaign": "t", "do": [
        {"tell": text},
        {"roll": "d20+2", "who": "Barkeep", "why": "insight"},
        "scenario start {c} 0",
        "check {c} thym perception",
        "lore apply {c} 0001",
    ]})
    ok = [r["ok"] for r in out["results"]]
    assert ok == [True, True, True, True, False]                   # canon changes stay with Aevix
    assert Story(Repo(), "t").entries()[-1]["text"] == text         # word for word, paragraphs kept
    st = out["state"]
    assert st["dm_mode"] == "ai" and st["party"][0]["name"] == "Thym"
    assert st["scenarios"][0]["id"] == 0 and st["story"][-1]["text"] == text
    assert any("Barkeep" in e["text"] for e in st["events"])


def test_state_since_and_encounter(camp):
    dm("campaign", "mode", "t", "ai")
    first = agent.state(Repo(), "t")
    out = agent.do(Repo(), {"campaign": "t", "since": first["next"], "do": [
        "encounter start {c} --name Docks", "encounter add {c} party", "encounter add {c} creature goblin --count 2",
        "encounter next {c}"]})
    assert all(r["ok"] for r in out["results"]), out["results"]
    enc = out["state"]["encounter"]
    assert len(enc["combatants"]) == 3 and enc["turn"] and enc["combatants"][0]["hp"]["max"] > 0
    assert all(e["i"] >= first["next"] for e in out["state"]["events"])


def test_bad_command_comes_back_as_text(camp):
    dm("campaign", "mode", "t", "ai")
    r = agent.do(Repo(), {"campaign": "t", "do": ["roll {c}", "nonsense"]})["results"]
    assert not r[0]["ok"] and not r[1]["ok"] and r[0]["out"]


def test_default_campaign_is_the_live_one(camp):
    dm("campaign", "mode", "t", "ai")
    assert agent.do(Repo(), {"do": [{"tell": "Hi"}]})["campaign"] == "t"


def test_http_localhost_json_only(camp):
    dm("campaign", "mode", "t", "ai")
    srv = agent.serve(0)
    port = srv.server_address[1]
    srv.RequestHandlerClass = agent.make_handler(Repo(), port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        st = json.load(urllib.request.urlopen(f"{base}/state?campaign=t"))
        assert st["campaign"] == "t"
        req = urllib.request.Request(f"{base}/do", json.dumps({"campaign": "t", "do": [{"tell": "Door."}]}).encode(),
                                     {"Content-Type": "application/json"})
        assert json.load(urllib.request.urlopen(req))["results"][0]["ok"]
        form = urllib.request.Request(f"{base}/do", b"x=1", {"Content-Type": "application/x-www-form-urlencoded"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(form)
        assert e.value.code == 415                                      # a web page's form can't post here
        evil = urllib.request.Request(f"{base}/state?campaign=t", headers={"Host": "evil.example:80"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(evil)
        assert e.value.code == 403
    finally:
        srv.shutdown()


def test_dm_view_switch(camp):
    st_testing = pytest.importorskip("streamlit.testing.v1")
    at = st_testing.AppTest.from_file(os.path.join(os.path.dirname(__file__), "..", "app", "dm.py"), default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    at.segmented_control(key="dm-mode-t").set_value("Claude").run()
    assert Repo().campaign("t")["dm_mode"] == "ai"
    at.run()
    assert any("Claude is running this game" in i.value for i in at.info)
