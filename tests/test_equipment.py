"""S30: the equipment catalog, real gear picks, attacks from the sheet, and inventory in play."""
import os

import pytest

from dmkit import cli
from dmkit.characters import Characters
from dmkit.data import Repo
from dmkit.equipment import Catalog, entries, pay, wallet_cp
from dmkit.paths import find_root
from dmkit.session import Session
from test_builder import RULES, spec

CAT = Catalog(find_root())


def dm(*args):
    assert cli.main([str(a) for a in args]) == 0


# ---------- Part A: catalog and builder ----------
def test_expand_generic_lines():
    fixed, slots = CAT.expand("martial weapon and shield")
    assert fixed == [("shield", 1)] and len(slots) == 1 and "longsword" in slots[0].options
    fixed, slots = CAT.expand({"martial weapons": 2})
    assert fixed == [] and [s.label for s in slots] == ["Martial weapon 1 of 2", "Martial weapon 2 of 2"]
    _, slots = CAT.expand("any simple melee weapon")
    assert "mace" in slots[0].options and "light crossbow" not in slots[0].options
    _, slots = CAT.expand("any martial melee weapon")
    assert "longbow" not in slots[0].options and "rapier" in slots[0].options
    _, slots = CAT.expand("musical instrument (one of your choice)")
    assert "lute" in slots[0].options
    _, slots = CAT.expand("artisan''s tools (one of your choice)")
    assert "smith's tools" in slots[0].options
    assert CAT.expand("light crossbow + bolts x20") == ([("light crossbow", 1), ("crossbow bolt", 20)], [])
    assert CAT.expand({"daggers": 2}) == ([("dagger", 2)], [])


def test_no_generic_gear_survives_any_build():
    for race in RULES.races:
        for cls in RULES.classes:
            for bg in RULES.backgrounds:
                for e in RULES.build(spec(race, cls, bg))["inventory"]:
                    n = e["item"]
                    assert "any " not in n and "one of your choice" not in n, (race, cls, bg, n)
                    assert not n.endswith(" weapon") and not n.endswith(" weapons") and n not in CAT.packs


def test_picking_generic_gear_opens_a_real_choice():
    ids = {c.id for c in RULES.choices("human", "fighter", "soldier")}
    assert "class-equip-1-1" not in ids
    opened = {c.id: c for c in RULES.choices("human", "fighter", "soldier",
                                             picks={"class-equip-1": ["martial weapon x2"]})}
    assert {"class-equip-1-1", "class-equip-1-2"} <= set(opened)
    s = spec("human", "fighter", "soldier")
    s["picks"]["class-equip-1"] = ["martial weapon x2"]
    s["picks"]["class-equip-1-1"] = ["rapier"]
    s["picks"]["class-equip-1-2"] = ["rapier"]          # two of the same weapon is allowed
    inv = {e["item"]: e["qty"] for e in RULES.build(s)["inventory"]}
    assert inv["rapier"] == 2 and "shield" not in inv
    s["picks"].pop("class-equip-1-2")
    with pytest.raises(Exception, match="pick 1"):
        RULES.build(s)


def test_fighter_bundles_and_armor_class():
    s = spec("human", "fighter", "soldier")            # DEX 16 (+3)
    s["picks"]["class-equip-0"] = ["leather armor + longbow + arrows x20"]
    s["picks"]["class-equip-2"] = ["handaxe x2"]
    sheet = RULES.build(s)
    inv = {e["item"]: e["qty"] for e in sheet["inventory"]}
    assert inv["longbow"] == 1 and inv["arrow"] == 20 and inv["handaxe"] == 2
    assert "crossbow bolt" not in inv and "light crossbow" not in inv
    assert sheet["ac"] == 11 + 3 + 2                     # leather + DEX + shield (martial weapon and shield)


def test_packs_are_unpacked():
    s = spec("human", "fighter", "soldier")
    s["picks"]["class-equip-3"] = ["explorer's pack"]
    inv = {e["item"]: e["qty"] for e in RULES.build(s)["inventory"]}
    assert inv["torch"] == 10 and inv["rations (1 day)"] == 10 and inv["bedroll"] == 1


# ---------- Part B: attacks ----------
def test_attack_numbers():
    char = {"level": 1, "abilities": {"str": 8, "dex": 16, "con": 10, "int": 10, "wis": 10, "cha": 10},
            "proficiencies": {"weapons": ["simple weapons", "rapiers"]},
            "notes": ["Fighting style: archery"],
            "inventory": [{"item": "rapier", "qty": 1}, {"item": "shortbow", "qty": 1},
                          {"item": "longsword", "qty": 1}, "javelin x4", {"item": "torch", "qty": 5}]}
    a = {x["weapon"]: x for x in CAT.attacks(char)}
    assert set(a) == {"rapier", "shortbow", "longsword", "javelin"}
    assert (a["rapier"]["bonus"], a["rapier"]["damage"]) == (5, "1d8+3")          # finesse uses DEX, proficient
    assert (a["shortbow"]["bonus"], a["shortbow"]["damage"]) == (7, "1d6+3")      # ranged: DEX + prof + archery
    assert (a["longsword"]["bonus"], a["longsword"]["damage"]) == (-1, "1d8-1")   # STR, not proficient
    assert "not proficient" in a["longsword"]["notes"] and a["longsword"]["two_handed"] == "1d10-1"
    assert a["javelin"]["qty"] == 4 and a["javelin"]["bonus"] == 1                # thrown melee still uses STR


@pytest.fixture
def table(repo_copy, monkeypatch):
    monkeypatch.setenv("DM_ROOT", str(repo_copy))
    dm("campaign", "new", "t")
    s = spec("human", "fighter", "soldier")
    s["picks"]["class-equip-1"] = ["martial weapon and shield"]
    s["picks"]["class-equip-1-1"] = ["longsword"]
    s["name"], s["id"] = "Thym", "thym"
    Characters(Repo(), "t").add(RULES.build(s))
    dm("session", "start", "t", "--seed", "abc")
    return repo_copy


def test_attack_and_damage_rolls_are_logged(table):
    chars = Characters(Repo(), "t")
    r = chars.attack_roll("thym", "longsword", "adv")
    assert chars.attacks("thym")[0]["two_handed"] is None            # the shield takes a hand
    chars.equip("thym", "shield", False)
    assert chars.get("thym")["ac"] == 16                              # chain mail without the shield
    d = chars.damage_roll("thym", "longsword", crit=True, two_handed=True)
    assert len(r.dice[0]) == 2 and d.expr.startswith("2d10")   # advantage rolls two d20s
    rolls = [e for e in Session(Repo(), "t").events() if e["type"] == "roll"]
    assert [e["reason"] for e in rolls[-2:]] == ["longsword attack", "longsword damage (critical) (two hands)"]
    with pytest.raises(ValueError, match="isn't carrying"):
        chars.attack_roll("thym", "greataxe")


def test_cli_weapon_attack_and_show(table, capsys):
    dm("encounter", "start", "t", "--name", "Test")
    dm("encounter", "add", "t", "pc", "thym", "--init", 15)
    dm("encounter", "add", "t", "custom", "Wolf", "--hp", 11, "--ac", 13, "--dex", 15, "--init", 10)
    dm("attack", "t", "thym", "wolf", "--weapon", "longsword")
    last = [e for e in Session(Repo(), "t").events() if e["type"] == "roll"][-1]
    assert last["who"] == "Thym"
    capsys.readouterr()
    dm("character", "show", "t", "thym")
    out = capsys.readouterr().out
    assert "Attack: longsword +1 to hit, 1d8-1 slashing" in out and "two hands" not in out and "Purse:" in out   # STR 9, proficient
    assert cli.main(["attack", "t", "thym", "wolf"]) == 1     # no weapon and no numbers


# ---------- Part C: inventory and money in play ----------
def test_pay_makes_change():
    assert pay({"sp": 1, "gp": 1}, 15) == {"cp": 5, "sp": 9, "ep": 0, "gp": 0, "pp": 0}
    assert wallet_cp(pay({"gp": 20, "cp": 3}, 1505)) == 2003 - 1505
    assert pay({"pp": 1}, 1000) == {"cp": 0, "sp": 0, "ep": 0, "gp": 0, "pp": 0}
    with pytest.raises(ValueError, match="not enough"):
        pay({"gp": 1}, 101)


def test_give_take_buy_earn_and_recalc(table):
    chars = Characters(Repo(), "t")
    start = wallet_cp(chars.get("thym")["money"])
    chars.give("thym", "Daggers", 2)
    chars.give("thym", "dagger", 1)
    assert {e["item"]: e["qty"] for e in entries(chars.get("thym"))}["dagger"] == 3
    chars.take("thym", "dagger", 3)
    assert "dagger" not in {e["item"] for e in entries(chars.get("thym"))}
    with pytest.raises(ValueError, match="has no"):
        chars.take("thym", "dagger")
    chars.earn("thym", {"gp": 100})
    paid, _ = chars.buy("thym", "arrow", 30)                  # 1 gp per 20, so 30 cost 1.5 gp
    assert paid == 150
    paid, _ = chars.buy("thym", "silver locket", 1, 2500)     # not in the catalog: price given
    assert wallet_cp(chars.get("thym")["money"]) == start + 10000 - 150 - 2500
    with pytest.raises(ValueError, match="no listed price"):
        chars.buy("thym", "silver locket")
    with pytest.raises(ValueError, match="not enough"):
        chars.buy("thym", "plate armor")                      # 1,500 gp
    chars.earn("thym", {"pp": 200})
    chars.buy("thym", "plate armor")
    assert chars.recalc_ac("thym") == 18 + 2                  # plate beats chain mail, plus shield
    kinds = {e["type"] for e in Session(Repo(), "t").events()}
    assert {"item", "money", "ac"} <= kinds
    dm("validate")


def test_cli_items_and_money(table, capsys):
    dm("earn", "t", "thym", "10 gp 5 sp")
    dm("buy", "t", "thym", "hempen rope (50 feet)")
    dm("buy", "t", "thym", "pie", "--qty", 2, "--price", "4 cp")
    dm("give", "t", "thym", "potion of healing", "--qty", 2)
    dm("take", "t", "thym", "potion of healing")
    dm("pay", "t", "thym", "2 gp", "--why", "room")
    inv = {e["item"]: e["qty"] for e in entries(Characters(Repo(), "t").get("thym"))}
    assert inv["pie"] == 2 and inv["potion of healing"] == 1 and inv["hempen rope (50 feet)"] >= 1
    assert cli.main(["pay", "t", "thym", "5 bananas"]) == 1


# ---------- the screens ----------
st_testing = pytest.importorskip("streamlit.testing.v1")
HERE = os.path.dirname(__file__)


def test_player_console_attacks_and_buys(table):
    at = st_testing.AppTest.from_file(os.path.join(HERE, "..", "app", "player.py"), default_timeout=30)
    at.query_params["campaign"] = "t"
    at.query_params["char"] = "thym"
    at.query_params["view"] = "gear"
    at.run()
    assert not at.exception, at.exception
    assert any("Longsword" in m.value and "to hit" in m.value for m in at.markdown)
    at.query_params["view"] = "roll"
    at.run()
    next(b for b in at.button if b.key == "rcat-attack").click()
    at.run()
    next(b for b in at.button if b.key == "rw-longsword").click()
    at.run()
    next(b for b in at.button if b.key == "patk-atk").click()
    at.run()
    assert not at.exception, at.exception
    assert [e for e in Session(Repo(), "t").events() if e["type"] == "roll"][-1]["reason"] == "longsword attack"
    assert any("Longsword attack: **" in s.value for s in at.success)
    at.query_params["view"] = "gear"
    at.run()
    Characters(Repo(), "t").earn("thym", {"gp": 5})
    at.selectbox(key="pinv-additem").set_value("torch")
    at.number_input(key="pinv-addqty").set_value(3)
    at.run()
    next(b for b in at.button if b.key == "pinv-buy").click()
    at.run()
    assert not at.exception, at.exception
    inv = {e["item"]: e["qty"] for e in entries(Characters(Repo(), "t").get("thym"))}
    assert inv["torch"] >= 3


def test_dm_weapon_attack_form(table):
    dm("encounter", "start", "t", "--name", "Test")
    dm("encounter", "add", "t", "pc", "thym", "--init", 15)
    dm("encounter", "add", "t", "custom", "Wolf", "--hp", 11, "--ac", 13, "--dex", 15, "--init", 10)
    dm("encounter", "next", "t")
    at = st_testing.AppTest.from_file(os.path.join(HERE, "..", "app", "dm.py"), default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    withs = next(s for s in at.selectbox if s.label == "With")
    assert withs.options[0].startswith("Longsword (+1, 1d8-1")             # Thym's own weapon, first
    next(b for b in at.button if b.key == "atk-go").click()
    at.run()
    assert not at.exception, at.exception
    assert any("Thym (Longsword) → Wolf" in m.value for m in (*at.success, *at.error, *at.toast))
    at.toggle(key="invt-thym").set_value(True).run()
    assert not at.exception, at.exception
    assert any("Purse" in m.value for m in at.markdown)
