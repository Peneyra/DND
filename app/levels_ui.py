"""Features with uses, rests, and level up for one character (player view and DM view).

Rules live in dmkit/levelling.py; this file lays them out.
"""
from __future__ import annotations

import streamlit as st

from dmkit.builder import Rules
from dmkit.characters import ABILITIES, Characters
from dmkit.equipment import nice
from dmkit import levelling as L


def _flash(kind: str, text: str) -> None:
    st.session_state.setdefault("flash", []).append((kind, text))


def _do(fn, ok: str):
    try:
        result = fn()
        _flash("success", ok.format(result=result) if "{result" in ok else ok)
    except Exception as e:
        _flash("error", str(e))
    st.rerun()


def features(repo, cid: str, char_id: str, key: str) -> None:
    chars = Characters(repo, cid)
    c = chars.get(char_id)
    for f in L.features(Rules(repo.paths.root), c):
        u = f.get("uses")
        head = f"**{nice(f['name'])}**" + (f" · {f['source']}" if f.get("source") else "")
        if u:
            left = u["max"] - u["used"]
            pips = "●" * left + "○" * u["used"] if u["max"] <= 12 else ""
            row = st.container(horizontal=True, vertical_alignment="center", key=f"{key}-f-{f['name']}")
            with row:
                st.markdown(f"{head} · {pips} · {left} of {u['max']} left, back after a {u['rest']} rest")
                if st.button("Use", key=f"{key}-use-{f['name']}", disabled=left <= 0):
                    _do(lambda n=f["name"]: L.use_feature(chars, char_id, n, 1), f"Used {nice(f['name'])}")
                if st.button("Undo", key=f"{key}-undo-{f['name']}", type="tertiary", disabled=u["used"] == 0):
                    _do(lambda n=f["name"]: L.use_feature(chars, char_id, n, -1), f"{nice(f['name'])}: one back")
        else:
            st.markdown(head)
        if f.get("text"):
            st.caption(f["text"])


def rests(repo, cid: str, char_id: str, key: str) -> None:
    chars = Characters(repo, cid)
    c = chars.get(char_id)
    lv = int(c.get("level", 1))
    left = lv - int(c.get("hit_dice_used", 0))
    st.caption(f"Hit dice: {left} of {lv} left (d{L.hit_die(c)} each)")
    r = st.container(horizontal=True, vertical_alignment="bottom", key=f"{key}-rests")
    with r:
        n = st.number_input("Hit dice to spend", min_value=0, max_value=max(0, left), value=min(1, left), step=1,
                            key=f"{key}-hd", width=150)
        if st.button("Short rest", key=f"{key}-short"):
            _do(lambda: L.short_rest(chars, char_id, int(n)), "Short rest: healed {result}")
        if st.button("Long rest", key=f"{key}-long", type="primary"):
            _do(lambda: L.long_rest(chars, char_id), "Long rest: hit points, slots and features are back")


def level_up(repo, cid: str, char_id: str, key: str) -> None:
    chars = Characters(repo, cid)
    c = chars.get(char_id)
    rules = Rules(repo.paths.root)
    try:
        p = L.plan(rules, c)
    except ValueError as e:
        st.caption(str(e))
        return
    xp, need = int(c.get("xp", 0)), p["xp_needed"]
    st.caption(f"{xp} XP" + (f" · level {p['level']} at {need} XP" if need else "")
               + (" · ready to level up" if need and xp >= need else ""))
    if not st.toggle(f"Level up to {p['level']}", key=f"{key}-open"):
        return
    with st.container(border=True):
        st.markdown(f"**Level {p['level']}** brings: " + (", ".join(p["features"]) or "more hit points"))
        roll = st.radio("Hit points", [f"Take the average ({p['hp_average']})", f"Roll d{p['hit_die']}"],
                        key=f"{key}-hp", horizontal=True) != f"Take the average ({p['hp_average']})"
        asi = {}
        if p["asi"]:
            how = st.radio("Ability score increase", ["+2 to one score", "+1 to two scores"], key=f"{key}-asi-how",
                           horizontal=True)
            if how == "+2 to one score":
                a = st.selectbox("Score", ABILITIES, key=f"{key}-asi-1", format_func=str.upper)
                asi = {a: 2}
            else:
                two = st.multiselect("Scores", ABILITIES, key=f"{key}-asi-2", format_func=str.upper, max_selections=2)
                asi = {a: 1 for a in two}
        sub = None
        if p["subclass"]:
            sub = st.selectbox(p["subclass"]["label"], list(p["subclass"]["options"]), key=f"{key}-sub")
            st.caption(p["subclass"]["options"][sub])
        exp = st.multiselect("Expertise (pick 2)", p["expertise_options"], key=f"{key}-exp",
                             format_func=nice) if p["expertise"] else []
        cantrips = st.multiselect(f"New cantrips (pick {p['new_cantrips']})", p["cantrip_options"], key=f"{key}-can") \
            if p["new_cantrips"] else []
        spells = st.multiselect(f"New spells (pick {p['new_spells']}, up to level {p['max_slot']})", p["spell_options"],
                                key=f"{key}-spl") if p["new_spells"] else []
        if st.button(f"Level up to {p['level']}", type="primary", key=f"{key}-go"):
            _do(lambda: L.level_up(chars, char_id, roll, asi, sub, cantrips, spells, exp)["hp_gain"],
                f"Now level {p['level']}, +{{result}} hit points")
