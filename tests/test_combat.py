import pytest
import yaml

from dmkit import cli
from dmkit.combat import CombatError, Encounter, crit_expr, estimate_ac, estimate_hp
from dmkit.data import Repo


def dm(*args):
    return cli.main([str(a) for a in args])


@pytest.fixture
def table(repo_copy):
    dm("campaign", "new", "t")
    dm("character", "new", "t", "brandon", "--name", "Brandon", "--player", "Sam", "--class", "rogue",
       "--race", "human", "--abilities", "10,16,12,13,11,14", "--hp", 9, "--ac", 14)
    dm("session", "start", "t", "--seed", "fight")
    return Encounter(Repo(), "t")


@pytest.mark.parametrize("cls,lvl,con,hp", [("Barbarian", 5, 16, 55), ("Fighter", 2, 13, 18),
                                            ("wizard", 1, 8, 5), ("commoner", 1, 10, 8), ("wizard", 1, 1, 1)])
def test_estimate_hp(cls, lvl, con, hp):
    assert estimate_hp(cls, lvl, con) == hp


@pytest.mark.parametrize("equip,stats,cls,ac", [
    ({"armor": "Leather armor"}, {"dex": 12}, None, 12),
    ({"armor": "Studded leather"}, {"dex": 18}, None, 16),
    ({"armor": "Half plate"}, {"dex": 18}, None, 17),       # DEX capped at +2
    ({"armor": "Chain mail and shield"}, {"dex": 14}, None, 18),
    ({}, {"dex": 12, "con": 16}, "Barbarian", 14),           # Unarmored Defense
    ({}, {"dex": 16, "wis": 14}, "Monk", 15),
    (None, {"dex": 14}, None, 12),
])
def test_estimate_ac(equip, stats, cls, ac):
    assert estimate_ac(equip, stats, cls) == ac


def test_crit_doubles_dice_not_modifiers():
    assert crit_expr("1d8+3") == "2d8+3"
    assert crit_expr("d6+2d4-1") == "2d6+4d4-1"


def test_needs_open_session(repo_copy):
    dm("campaign", "new", "t")
    assert dm("encounter", "start", "t") == 1


def test_initiative_order_and_turns(table):
    table.start("Ambush")
    table.add_pc("brandon", init=15)
    table.add_group("Wolf", 2, dex=15, hp=11, ac=13, kind="custom", ref=None, init=18)
    table.add_npc("kaelthorn", init=15)          # ties Brandon; Brandon's DEX bonus is higher
    order = [c["key"] for c in table.state()["combatants"]]
    assert order == ["wolf-1", "wolf-2", "brandon", "kaelthorn"]
    turns = [table.next_turn()["combatant"]["key"] for _ in range(5)]
    assert turns == ["wolf-1", "wolf-2", "brandon", "kaelthorn", "wolf-1"]
    assert table.state()["round"] == 2


def test_downed_monsters_are_skipped_but_pcs_are_not(table):
    table.start()
    table.add_pc("brandon", init=10)
    table.add_group("Wolf", 2, 15, 11, 13, "custom", None, init=20)
    table.apply("wolf-1", -11)
    assert table.state()["combatants"][0]["status"] == "down"
    table.apply("brandon", -50)
    keys = [table.next_turn()["combatant"]["key"] for _ in range(3)]
    assert keys == ["wolf-2", "brandon", "wolf-2"]


def test_pc_hp_lives_on_the_sheet(table):
    table.start()
    table.add_pc("brandon", init=10)
    table.apply("brandon", -4)
    from dmkit.characters import Characters
    assert Characters(Repo(), "t").get("brandon")["hp"]["current"] == 5
    assert "hp" not in table.state()["combatants"][0]


def test_conditions_expire_at_start_of_turn(table):
    table.start()
    table.add_pc("brandon", init=10)
    table.condition("brandon", "poisoned", rounds=2)
    table.condition("brandon", "prone")
    assert table.next_turn()["expired"] == []
    assert table.next_turn()["expired"] == ["poisoned"]
    assert [c["name"] for c in table.state()["combatants"][0]["conditions"]] == ["prone"]


def test_attack_hits_and_applies_damage(table):
    table.start()
    table.add_pc("brandon", init=10)
    table.add_group("Dummy", 1, 10, 100, 5, "custom", None, init=5)
    results = [table.attack("brandon", "dummy", 5, "1d6+3") for _ in range(20)]
    for r in results:
        if r["natural"] == 1:
            assert not r["hit"]
        else:
            assert r["hit"]  # AC 5 is always hit by +5 except on a natural 1
    dealt = sum(r["damage"] for r in results)
    assert table.state()["combatants"][1]["hp"]["current"] == max(0, 100 - dealt)


def test_adding_mid_fight_keeps_whose_turn_it_is(table):
    table.start()
    table.add_pc("brandon", init=10)
    table.add_group("Wolf", 1, 15, 11, 13, "custom", None, init=5)
    table.next_turn()
    table.next_turn()                              # wolf's turn
    table.add_group("Bear", 1, 10, 30, 11, "custom", None, init=20)
    st = table.state()
    assert st["combatants"][st["turn"]]["key"] == "wolf"


def test_full_fight_through_cli_replays(table, capsys):
    assert dm("encounter", "start", "t", "--name", "Docks") == 0
    assert dm("encounter", "add", "t", "pc", "brandon", "--init", 17) == 0
    assert dm("encounter", "add", "t", "template", "1:security", "--count", 3) == 0
    assert dm("encounter", "add", "t", "template", "2:barren-jackal-raider") == 0
    assert dm("encounter", "add", "t", "template", "1:nope") == 1
    assert dm("encounter", "add", "t", "npc", "kaelthorn") == 0
    assert dm("encounter", "add", "t", "custom", "Wolf") == 1        # needs --hp and --ac
    for _ in range(6):
        assert dm("encounter", "next", "t") == 0
    assert dm("attack", "t", "brandon", "warehouse-guard-2", "--bonus", 5, "--damage", "1d6+3", "--adv") == 0
    assert dm("attack", "t", "brandon", "nobody", "--bonus", 5, "--damage", "1d6") == 1
    assert dm("damage", "t", "kaelthorn", 60) == 0
    assert dm("validate") == 0                                      # active encounter is valid
    capsys.readouterr()
    assert dm("encounter", "end", "t") == 0
    assert "dm npc t kaelthorn dead" in capsys.readouterr().out
    assert dm("encounter", "show", "t") == 1
    dm("session", "end", "t")
    assert dm("session", "replay", "t", 1) == 0
    assert dm("validate") == 0
    saved = yaml.safe_load(open("campaigns/t/encounters/0001.yaml"))
    assert saved["name"] == "Docks" and len(saved["combatants"]) == 6
    # canon untouched
    assert "status" not in Repo().npc("kaelthorn")


def test_only_one_encounter_at_a_time(table):
    table.start()
    with pytest.raises(CombatError):
        table.start()


def test_template_choices_are_resolved_per_creature_and_replay(table):
    table.start()
    raiders = table.add_template(2, "barren-jackal-raider", count=4)
    for r in raiders:
        assert r["class"] in ("Fighter", "Barbarian", "Druid")
        assert r["hp"]["max"] > 0
    assert len({r["init"] for r in raiders}) == 1          # one shared initiative roll
    from dmkit.session import Session
    s = Session(Repo(), "t")
    assert all(logged["total"] == again for logged, again in s.replay(s.current()))
