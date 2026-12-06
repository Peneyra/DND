"""UX review combat rework: creatures, the whole party, players joining, ammo, death saves."""
import os

import pytest

from dmkit import cli
from dmkit.characters import Characters
from dmkit.combat import Encounter, creatures
from dmkit.data import Repo
from dmkit.equipment import entries
from dmkit.session import Session
from test_builder import RULES, spec

st_testing = pytest.importorskip("streamlit.testing.v1")
PLAYER = os.path.join(os.path.dirname(__file__), "..", "app", "player.py")


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


@pytest.fixture
def fight(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    for name, opt in (("Thym", "leather armor + longbow + arrows x20"), ("Vex", "chain mail")):
        s = spec("human", "fighter", "soldier")
        s["picks"]["class-equip-0"] = [opt]
        s["name"], s["id"] = name, name.lower()
        Characters(Repo(), "t").add(RULES.build(s))
    dm("session", "start", "t", "--seed", "fixed")
    dm("encounter", "start", "t", "--name", "Test")
    return repo_copy


def test_creatures_come_with_attacks(fight):
    assert {"wolf", "goblin", "bandit"} <= set(creatures(Repo()))
    enc = Encounter(Repo(), "t")
    wolves = enc.add_creature("wolf", 2, init=12)
    assert [w["name"] for w in wolves] == ["Wolf 1", "Wolf 2"]
    w = next(c for c in enc.state()["combatants"] if c["key"] == wolves[0]["key"])
    assert w["ac"] == 13 and w["hp"]["max"] == 11
    assert enc.attacks_of(w)[0] == {"name": "Bite", "bonus": 4, "damage": "2d4+2", "type": "piercing",
                                    "notes": "DC 11 STR save or knocked prone"}


def test_npcs_and_templates_get_attacks_from_their_gear(fight):
    enc = Encounter(Repo(), "t")
    guards = enc.add_template(1, "security", 1, init=5)
    g = next(c for c in enc.state()["combatants"] if c["key"] == guards[0]["key"])
    assert isinstance(g.get("attacks"), list)
    for nid in Repo().npcs():
        n = enc.add_npc(nid, init=1)
        assert isinstance(enc.attacks_of(next(c for c in enc.state()["combatants"] if c["key"] == n["key"])), list)


def test_whole_party_and_no_doubles(fight):
    enc = Encounter(Repo(), "t")
    added = enc.add_party()
    assert {a["ref"] for a in added} == {"thym", "vex"}
    assert enc.add_party() == []
    with pytest.raises(Exception, match="already in the fight"):
        enc.add_pc("thym")
    pc = next(c for c in enc.state()["combatants"] if c["ref"] == "thym")
    assert enc.attacks_of(pc)[0]["name"] in ("Longbow", "Battleaxe", "Light Crossbow")


def test_ammo_is_used_and_runs_out(fight):
    chars = Characters(Repo(), "t")
    left = {e["item"]: e["qty"] for e in entries(chars.get("thym"))}["arrow"]
    chars.attack_roll("thym", "longbow")
    assert {e["item"]: e["qty"] for e in entries(chars.get("thym"))}["arrow"] == left - 1
    chars.take("thym", "arrow", left - 1)
    with pytest.raises(ValueError, match="out of arrows"):
        chars.attack_roll("thym", "longbow")
    assert any("0 arrows left" in n for a in chars.attacks("thym") if a["weapon"] == "longbow" for n in a["notes"])


def test_death_saves(fight):
    chars = Characters(Repo(), "t")
    with pytest.raises(ValueError, match="isn't at 0 HP"):
        chars.death_save("thym")
    chars.adjust_hp("thym", -100)
    chars.adjust_hp("thym", -3)                               # hit while down: one failure
    assert chars.get("thym")["death_saves"] == {"success": 0, "fail": 1}
    outcomes = set()
    for _ in range(8):
        if chars.get("thym")["hp"]["current"] > 0 or (chars.get("thym").get("death_saves") or {}).get("fail", 0) >= 3 \
                or (chars.get("thym").get("death_saves") or {}).get("success", 0) >= 3:
            break
        _, state = chars.death_save("thym")
        outcomes.add(state)
    assert outcomes
    chars.adjust_hp("thym", 5)
    assert "death_saves" not in chars.get("thym")             # healing clears them
    assert any(e["type"] == "death_save" for e in Session(Repo(), "t").events())


def test_player_rolls_into_the_fight(fight):
    at = st_testing.AppTest.from_file(PLAYER, default_timeout=30)
    at.query_params["campaign"] = "t"
    at.query_params["char"] = "thym"
    at.run()
    assert not at.exception, at.exception
    next(b for b in at.button if b.key == "join-fight").click()
    at.run()
    assert not at.exception, at.exception
    assert Encounter(Repo(), "t").in_fight("thym")
    last = [e for e in Session(Repo(), "t").events() if e["type"] == "roll"][-1]
    assert last["who"] == "Thym" and last["reason"] == "initiative"


def test_cli_party_creatures_and_deathsave(fight, capsys):
    dm("encounter", "add", "t", "party")
    dm("encounter", "add", "t", "creature", "goblin", "--count", 3)
    assert len(Encounter(Repo(), "t").state()["combatants"]) == 5
    Characters(Repo(), "t").adjust_hp("vex", -100)
    dm("deathsave", "t", "vex")
    out = capsys.readouterr().out
    assert "death save" in out or "saved" in out or "failed" in out or "1 HP" in out
