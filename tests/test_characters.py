import pytest

from dmkit import cli
from dmkit.characters import Characters, check_bonus, modifier, proficiency_bonus
from dmkit.data import Repo


def dm(*args):
    return cli.main([str(a) for a in args])


SHEET = {"id": "x", "level": 5, "abilities": {"str": 8, "dex": 16, "con": 12, "int": 10, "wis": 13, "cha": 15},
         "proficiencies": {"saves": ["dex", "int"], "skills": ["Stealth", "perception"], "expertise": ["stealth"]}}


@pytest.mark.parametrize("score,mod", [(1, -5), (8, -1), (9, -1), (10, 0), (11, 0), (15, 2), (20, 5), (30, 10)])
def test_modifier(score, mod):
    assert modifier(score) == mod


@pytest.mark.parametrize("level,pb", [(1, 2), (4, 2), (5, 3), (9, 4), (13, 5), (17, 6), (20, 6)])
def test_proficiency_bonus(level, pb):
    assert proficiency_bonus(level) == pb


def test_check_bonuses():
    assert check_bonus(SHEET, "dex")[0] == 3
    assert check_bonus(SHEET, "stealth")[0] == 3 + 2 * 3      # expertise
    assert check_bonus(SHEET, "perception")[0] == 1 + 3       # proficient
    assert check_bonus(SHEET, "athletics")[0] == -1           # untrained
    assert check_bonus(SHEET, "dex save")[0] == 6
    assert check_bonus(SHEET, "str save")[0] == -1
    assert check_bonus(SHEET, "Sleight_of_Hand")[0] == 3
    with pytest.raises(ValueError):
        check_bonus(SHEET, "flying")


def test_character_flow(repo_copy):
    dm("campaign", "new", "t")
    assert dm("character", "new", "t", "brandon", "--name", "Brandon", "--player", "Sam", "--class", "rogue",
              "--race", "human", "--abilities", "10,16,12,13,11,14", "--hp", 9, "--ac", 14) == 0
    assert dm("character", "new", "t", "bad", "--name", "B", "--abilities", "1,2,3") == 1
    repo = Repo()
    assert repo.campaign("t")["party"] == ["brandon"]
    chars = Characters(repo, "t")
    assert dm("check", "t", "brandon", "stealth") == 1      # no open session
    assert dm("hp", "t", "brandon", -3) == 0                # allowed between sessions
    dm("session", "start", "t", "--seed", "s")
    assert dm("check", "t", "brandon", "dex save", "--adv") == 0
    assert dm("hp", "t", "brandon", 10) == 0
    assert chars.get("brandon")["hp"]["current"] == 9       # capped at max
    c = chars.get("brandon"); c["hp"]["temp"] = 5; chars.save(c)
    assert dm("hp", "t", "brandon", -7) == 0
    hp = chars.get("brandon")["hp"]
    assert (hp["temp"], hp["current"]) == (0, 7)
    assert dm("character", "show", "t", "brandon") == 0
    dm("session", "end", "t")
    assert dm("session", "replay", "t", 1) == 0
    assert dm("validate") == 0


def test_party_member_without_sheet_fails_validation(repo_copy):
    dm("campaign", "new", "t")
    repo = Repo()
    camp = repo.campaign("t"); camp["party"] = ["ghost"]; repo.save_campaign(camp)
    assert dm("validate") == 1
