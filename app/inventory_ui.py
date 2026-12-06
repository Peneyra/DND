"""Attacks and inventory for one character, shared by the DM view and the player view.

All rules live in dmkit (characters.py and equipment.py); this file only lays them out.
"""
from __future__ import annotations

import streamlit as st

from dmkit.characters import Characters
from dmkit.equipment import COINS, CP, nice, catalog, cost_cp, entries, show_cp, wallet_cp

CUSTOM = "(something else)"


def _flash(kind: str, text: str) -> None:
    st.session_state.setdefault("flash", []).append((kind, text))


def _do(fn, ok: str):
    try:
        result = fn()
        _flash("success", ok.format(result=result) if "{result" in ok else ok)
    except Exception as e:  # dmkit raises readable errors
        _flash("error", str(e))
    st.rerun()


def attack_line(a: dict) -> str:
    two = f" ({a['two_handed']} with two hands)" if a["two_handed"] else ""
    notes = f" · {', '.join(a['notes'])}" if a["notes"] else ""
    count = f" ×{a['qty']}" if a["qty"] > 1 else ""
    return f"**{nice(a['weapon'])}{count}**: {a['bonus']:+d} to hit, {a['damage']} {a['damage_type']}{two}{notes}"


def attacks(repo, cid: str, char_id: str, key: str, open_session: bool, mode: str | None = None) -> None:
    """Weapon lines with Attack and Damage buttons. mode: 'adv', 'dis' or None for the attack roll."""
    chars = Characters(repo, cid)
    rows = chars.attacks(char_id)
    if not rows:
        st.caption("No weapons carried.")
        return
    for a in rows:
        st.markdown(attack_line(a))
    names = [a["weapon"] for a in rows]
    pick = st.selectbox("Weapon", names, key=f"{key}-weapon", format_func=str.title)
    a = rows[names.index(pick)]
    two = st.checkbox("Two hands", key=f"{key}-two", disabled=not a["two_handed"],
                      help="Versatile weapons hit harder held in two hands")
    b1, b2, b3 = st.columns(3)
    if b1.button("Attack", key=f"{key}-atk", disabled=not open_session, use_container_width=True, type="primary"):
        _do(lambda: str(chars.attack_roll(char_id, pick, mode)), "🎲 {result}")
    if b2.button("Damage", key=f"{key}-dmg", disabled=not open_session or a["damage"] == "0", use_container_width=True):
        _do(lambda: str(chars.damage_roll(char_id, pick, two_handed=two)), "🎲 {result}")
    if b3.button("Crit damage", key=f"{key}-crit", disabled=not open_session or a["damage"] == "0",
                 use_container_width=True):
        _do(lambda: str(chars.damage_roll(char_id, pick, crit=True, two_handed=two)), "🎲 {result}")


def inventory(repo, cid: str, char_id: str, key: str) -> None:
    """The item list and purse, with add, buy, remove and coin controls."""
    chars = Characters(repo, cid)
    cat = catalog(str(repo.paths.root))
    c = chars.get(char_id)
    items = entries(c)
    flagged = any("equipped" in e for e in items)
    groups = {"gear": [], "pack": [], "keepsakes": []}
    for e in items:
        groups[cat.section(e["item"])].append(e)
    if groups["gear"]:
        st.markdown("**Worn and in hand**")
    for e in groups["gear"]:
        on = e.get("equipped", True) if flagged else True
        about = cat.describe(e["item"])
        label = f"{nice(e['item'])}{' x' + str(e['qty']) if e['qty'] > 1 else ''}" + (f" · {about}" if about else "")
        if st.toggle(label, value=on, key=f"{key}-eq-{e['item']}-{on}") != on:
            _do(lambda n=e["item"], v=not on: chars.equip(char_id, n, v), "AC is now {result}")
    for title, grp in (("Pack", groups["pack"]), ("Keepsakes and other things", groups["keepsakes"])):
        if grp:
            st.markdown(f"**{title}**")
            st.markdown("\n".join(f"- {nice(e['item'])}{' x' + str(e['qty']) if e['qty'] > 1 else ''}"
                                   + (f" ({e['note']})" if e.get("note") else "") for e in grp))
    if not items:
        st.caption("Nothing carried.")
    known = [(cat.weight(e["item"]) or 0) * e["qty"] for e in items]
    st.caption(f"Weapons and armor weigh {sum(known):g} lb. Carrying capacity {15 * c['abilities']['str']} lb "
               "(other gear isn't weighed yet).")
    money = c.get("money") or {}
    st.markdown("**Purse** " + ("   ".join(f"{money.get(k, 0)} {k}" for k in COINS if money.get(k))
                                or "empty") + f" · worth {show_cp(wallet_cp(money))}")

    t_add, t_remove, t_coins = st.tabs(["Add or buy", "Remove", "Coins"])
    with t_add:
        choice = st.selectbox("Item", [CUSTOM] + cat.names(), key=f"{key}-additem",
                              format_func=lambda n: n if n == CUSTOM else f"{n} · {cat.describe(n)}".rstrip(" ·"))
        typed = st.text_input("Name it", key=f"{key}-addname", placeholder="Silver locket",
                              disabled=choice != CUSTOM)
        name = typed.strip() if choice == CUSTOM else choice
        q1, q2 = st.columns(2)
        qty = int(q1.number_input("How many", min_value=1, value=1, step=1, key=f"{key}-addqty"))
        listed = cat.price(name) if name else None
        default = -(-listed[0] * qty // listed[1]) if listed else 0
        price = q2.text_input("Price for all", key=f"{key}-price-{name}-{qty}",
                              value=show_cp(default) if listed else "", placeholder="5 gp",
                              help="Player's Handbook price when listed. Change it to haggle.")
        a1, a2 = st.columns(2)
        if a1.button("Add (free)", key=f"{key}-add", disabled=not name, use_container_width=True):
            _do(lambda: chars.give(char_id, name, qty), f"Added {name} x{qty}")
        if a2.button("Buy", key=f"{key}-buy", disabled=not name, use_container_width=True, type="primary"):
            def _buy():
                paid, _ = chars.buy(char_id, name, qty, _parse_price(price))
                return show_cp(paid)
            _do(_buy, f"Bought {name} x{qty} for {{result}}")
    with t_remove:
        if items:
            names = [e["item"] for e in items]
            gone = st.selectbox("Item", names, key=f"{key}-rmitem")
            have = next(e["qty"] for e in items if e["item"] == gone)
            n = int(st.number_input("How many", min_value=1, max_value=have, value=1, step=1,
                                    key=f"{key}-rmqty-{gone}"))
            if st.button("Remove", key=f"{key}-rm", use_container_width=True):
                _do(lambda: chars.take(char_id, gone, n), f"Removed {gone} x{n}")
        else:
            st.caption("Nothing to remove.")
    with t_coins:
        cols = st.columns(len(COINS))
        amounts = {k: int(cols[i].number_input(k, min_value=0, value=0, step=1, key=f"{key}-coin-{k}"))
                   for i, k in enumerate(COINS)}
        m1, m2 = st.columns(2)
        total = sum(n * CP[k] for k, n in amounts.items())
        if m1.button("Receive", key=f"{key}-earn", disabled=total == 0, use_container_width=True):
            _do(lambda: chars.earn(char_id, amounts), "Coins added")
        if m2.button("Pay", key=f"{key}-spend", disabled=total == 0, use_container_width=True,
                     help="Pays this much, making change from bigger coins"):
            _do(lambda: chars.spend(char_id, total), f"Paid {show_cp(total)}")


def _parse_price(text: str) -> int | None:
    """'1 gp 5 sp' -> 105. Blank means use the listed price."""
    text = (text or "").strip()
    if not text:
        return None
    parts = text.split()
    if len(parts) % 2:
        raise ValueError("write a price like 5 gp or 1 gp 5 sp")
    total = 0
    for i in range(0, len(parts), 2):
        cp = cost_cp(f"{parts[i]} {parts[i + 1]}")
        if cp is None:
            raise ValueError("write a price like 5 gp or 1 gp 5 sp")
        total += cp
    return total
