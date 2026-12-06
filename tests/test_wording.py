"""S41: rolls and stats read as sentences, not dice notation."""
from dmkit import dice
from dmkit.wording import check_name, feed_line, how, reason_phrase, say


def test_check_names():
    assert check_name("dex save") == "Dexterity save"
    assert check_name("str") == "Strength check"
    assert check_name("sleight of hand") == "Sleight of Hand check"


def test_plain_roll():
    r = dice.roll("d20+3", "seed", 0)
    text = say("Stealth check", r)
    assert text.startswith(f"Stealth check: **{r.total}**")
    assert f"Rolled {r.kept[0][0]}, plus 3." in text and "[" not in text and "d20" not in text


def test_advantage_says_both_dice():
    for i in range(20):
        r = dice.roll("d20+2 adv", "seed", i)
        if r.dice[0][0] != r.dice[0][1]:
            break
    words = how(r)
    assert f"rolled {r.dice[0][0]} and {r.dice[0][1]} with advantage, kept {max(r.dice[0])}" in words


def test_several_dice_and_minus():
    r = dice.roll("3d6-1", "seed", 1)
    assert how(r) == f"rolled {r.dice[0][0]}, {r.dice[0][1]} and {r.dice[0][2]}, minus 1"


def test_feed_line_reads_like_a_sentence():
    e = {"who": "Thym", "reason": "DEX save", "expr": "d20+2 dis", "total": 9}
    assert feed_line(e) == "**Thym** · Dexterity save with disadvantage · **9**"
    assert reason_phrase("perception") == "Perception check"
    assert reason_phrase("longsword attack") == "Longsword attack"
