"""UX review group G: campaign and character housekeeping, awards, passives, wrap-up, read-aloud, status, NPCs."""
import os

import pytest

from dmkit import campaigns, cli
from dmkit.characters import Characters, passive
from dmkit.data import Repo, load_yaml
from dmkit.story import Story, task_paragraphs
from test_builder import RULES, spec

st_testing = pytest.importorskip("streamlit.testing.v1")
DM = os.path.join(os.path.dirname(__file__), "..", "app", "dm.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def table(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    for n in ("Thym", "Vex"):
        s = spec("human", "fighter", "soldier")
        s["name"], s["id"] = n, n.lower()
        Characters(Repo(), "t").add(RULES.build(s))
    return repo_copy


def test_rename_archive_delete(table):
    dm("campaign", "new", "u")
    assert campaigns.rename(Repo(), "u", "Sunday-Group") == "sunday-group"
    assert Repo().campaign("sunday-group")["id"] == "sunday-group"
    campaigns.archive(Repo(), "sunday-group")
    assert "sunday-group" not in Repo().campaign_ids() and "sunday-group" in Repo().campaign_ids(archived=True)
    campaigns.delete(Repo(), "sunday-group")
    assert "sunday-group" not in Repo().campaign_ids(archived=True)
    with pytest.raises(Exception):
        campaigns.delete(Repo(), "chat")


def test_copy_edit_retire_delete(table):
    dm("campaign", "new", "u")
    ch = Characters(Repo(), "t")
    ch.adjust_hp("thym", -5)
    campaigns.copy_character(Repo(), "t", "thym", "u")
    copy = Characters(Repo(), "u").get("thym")
    assert copy["hp"]["current"] == copy["hp"]["max"] and "thym" in Repo().campaign("u")["party"]
    ch.edit("vex", name="Vex the Bold", player="Jo")
    assert ch.get("vex")["name"] == "Vex the Bold"
    ch.retire("vex")
    assert "vex" not in Repo().campaign("t")["party"] and "vex" in ch.ids()
    ch.retire("vex", False)
    ch.delete("vex")
    assert "vex" not in ch.ids() and "vex" not in Repo().campaign("t")["party"]


def test_award_splits(table):
    r = campaigns.award(Repo(), "t", 301, {"gp": 5})
    assert r == {"xp_each": 150, "xp_left": 1, "coins_left": {"gp": 1}}
    assert Characters(Repo(), "t").get("thym")["xp"] == 150


def test_passives():
    char = {"level": 1, "abilities": {"str": 10, "dex": 10, "con": 10, "int": 12, "wis": 14, "cha": 10},
            "proficiencies": {"skills": ["perception"]}}
    assert passive(char, "perception") == 10 + 2 + 2 and passive(char, "investigation") == 11


def test_wrap_up_writes_story_threads_and_lore(table):
    dm("session", "start", "t")
    from dmkit.session import Session
    path = Session(Repo(), "t").end("They woke in the Fiddle.", ["Who drugged them?"],
                                    [{"kind": "npc_note", "target": "elias-marrow", "summary": "Elias carried them in."}])
    text = path.read_text(encoding="utf-8")
    assert "They woke in the Fiddle." in text and "- Who drugged them?" in text
    delta = load_yaml(Repo().paths.campaign("t") / "lore-deltas" / "0001.yaml")
    assert delta["changes"][0]["target"] == "elias-marrow"
    dm("validate")


def test_read_aloud_is_pushed_when_present(table):
    task = {"events": ["DM note"], "read_aloud": ["You wake to fiddle music."]}
    assert task_paragraphs(task, "read_aloud") == ["You wake to fiddle music."]
    assert task_paragraphs({"events": "x"}, "read_aloud") == []


def test_status_file_tracks_the_table(table):
    dm("session", "start", "t")
    dm("tell", "t", "Rain on the shutters.")
    text = (Repo().paths.campaign("t") / "table-status.md").read_text(encoding="utf-8")
    assert "Session 1 open" in text and "Rain on the shutters." in text and "Thym (Fighter 1" in text


def test_dm_view_party_table_npcs_and_settings(table):
    dm("session", "start", "t")
    at = st_testing.AppTest.from_file(DM, default_timeout=30).run()
    assert not at.exception, at.exception
    party = at.dataframe[0].value
    assert list(party["Name"]) == ["Thym", "Vex"] and "Passive Perception" in party.columns
    assert any("hasn't met any canon NPCs" in i.value for i in at.info)
    at.toggle(key="npc-all").set_value(True).run()
    assert any(e.label.startswith("Elias") for e in at.expander)
    assert not at.exception, at.exception
