"""Spells for one character: DC and attack, slots, concentration, and each spell with Cast.

Shared by the player view and the DM view. Rules live in dmkit (spells.py, characters.py).
"""
from __future__ import annotations

import streamlit as st

from dmkit.characters import Characters
from dmkit.equipment import nice
from dmkit.spells import casting_numbers, clean_name, describe, spell
from dmkit.wording import ABILITY_NAMES, ordinal


def _flash(kind: str, text: str) -> None:
    st.session_state.setdefault("flash", []).append((kind, text))


def _do(fn, ok: str):
    try:
        result = fn()
        _flash("success", ok.format(result=result) if "{result" in ok else ok)
    except Exception as e:
        _flash("error", str(e))
    st.rerun()


def render(repo, cid: str, char_id: str, key: str, open_session: bool, compact: bool = False) -> None:
    chars = Characters(repo, cid)
    c = chars.get(char_id)
    known = c.get("spells") or []
    if not known:
        return
    nums = casting_numbers(c)
    if nums:
        st.markdown(f"Spell save DC **{nums['dc']}** · spell attack **{nums['attack']:+d}** · "
                    f"cast with {ABILITY_NAMES[nums['ability']]}")
    slots = chars.slots(char_id)
    for lv, (total, used) in slots.items():
        row = st.container(horizontal=True, vertical_alignment="center", key=f"{key}-slots-{lv}")
        with row:
            st.markdown(f"{ordinal(lv)}-level slots: " + "●" * (total - used) + "○" * used + f" · {total - used} of {total} left")
            if st.button("Use one", key=f"{key}-use-{lv}", disabled=used >= total):
                _do(lambda lv=lv: chars.use_slot(char_id, lv, 1), f"Used a {ordinal(lv)}-level slot")
            if st.button("Get one back", key=f"{key}-back-{lv}", disabled=used == 0):
                _do(lambda lv=lv: chars.use_slot(char_id, lv, -1), f"Got a {ordinal(lv)}-level slot back")
    if c.get("concentrating"):
        r = st.container(horizontal=True, vertical_alignment="center", key=f"{key}-conc")
        with r:
            st.warning(f"Concentrating on {c['concentrating']}")
            if st.button("Stop", key=f"{key}-endconc"):
                _do(lambda: chars.end_concentration(char_id), "Concentration ended")
    if compact:
        st.caption("Spells: " + ", ".join(nice(clean_name(s)) for s in known))
        return
    by_level: dict[int, list] = {}
    for s in known:
        sp = spell(repo.paths.root, s)
        by_level.setdefault(sp["level"] if sp else 99, []).append((s, sp))
    for lv in sorted(by_level):
        st.markdown("**Cantrips**" if lv == 0 else f"**{ordinal(lv)} level**" if lv != 99 else "**Other**")
        for s, sp in by_level[lv]:
            with st.expander(nice(clean_name(s)) + (f" · {describe(sp)}" if sp else "")):
                if not sp:
                    st.caption("No details for this spell yet.")
                    continue
                st.write(sp["summary"])
                st.caption(f"Takes {sp.get('time')} · range {sp.get('range')} · lasts {sp.get('duration')} · "
                           f"components {sp.get('components')}")
                b = st.container(horizontal=True, key=f"{key}-castrow-{clean_name(s)}")
                with b:
                    if st.button("Cast", key=f"{key}-cast-{clean_name(s)}", type="primary", disabled=not open_session):
                        _do(lambda s=s: "  \n".join(chars.cast(char_id, s)), f"**{nice(clean_name(s))}**  \n{{result}}")
                    if sp.get("ritual") and st.button("Cast as a ritual (no slot)", key=f"{key}-ritual-{clean_name(s)}",
                                                      disabled=not open_session):
                        _do(lambda s=s: "  \n".join(chars.cast(char_id, s, ritual=True)), f"**{nice(clean_name(s))}**  \n{{result}}")
