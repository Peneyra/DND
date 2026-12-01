import pytest

from dmkit import dice


def test_same_seed_and_index_is_deterministic():
    assert dice.roll("3d6+2", "seed", 4).total == dice.roll("3d6+2", "seed", 4).total


def test_different_index_changes_results():
    totals = {dice.roll("d1000", "seed", i).total for i in range(20)}
    assert len(totals) > 15


def test_modifiers_and_bounds():
    for i in range(200):
        r = dice.roll("2d6-1", "s", i)
        assert 1 <= r.total <= 11
        assert r.modifier == -1


def test_advantage_keeps_highest():
    for i in range(100):
        r = dice.roll("d20+3 adv", "s", i)
        assert len(r.dice[0]) == 2
        assert r.kept[0] == [max(r.dice[0])]
        assert r.total == max(r.dice[0]) + 3


def test_disadvantage_keeps_lowest():
    r = dice.roll("d20 dis", "s", 7)
    assert r.kept[0] == [min(r.dice[0])]


def test_keep_highest_three_of_four():
    r = dice.roll("4d6kh3", "s", 0)
    assert len(r.kept[0]) == 3 and r.total == sum(sorted(r.dice[0])[1:])


@pytest.mark.parametrize("bad", ["", "d", "2x6", "d20+banana", "0d6", "1d1"])
def test_bad_expressions(bad):
    with pytest.raises(ValueError):
        dice.roll(bad, "s", 0)
