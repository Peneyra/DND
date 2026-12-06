"""Character builder screen, shared by the DM view and the player view.

All rules live in dmkit.builder; this file only lays out the choices and shows what
the builder says is still wrong.
"""
from __future__ import annotations

import streamlit as st

from dmkit.builder import DEFAULT_METHOD, METHODS, POINT_COST, BuildError, Rules, slug
from dmkit.characters import ABILITIES, Characters, modifier

ALIGNMENTS = ["lawful good", "neutral good", "chaotic good", "lawful neutral", "true neutral",
              "chaotic neutral", "lawful evil", "neutral evil", "chaotic evil"]
DEFAULTS = {
    "house-72": {"str": 12, "dex": 12, "con": 12, "int": 12, "wis": 12, "cha": 12},
    "point-buy": {"str": 8, "dex": 8, "con": 8, "int": 8, "wis": 8, "cha": 8},
    "standard-array": {"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8},
    "rolled": {"str": 10, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10},
}


def _score_status(method: str, base: dict) -> str:
    vals = list(base.values())
    if method == "house-72":
        return f"Total {sum(vals)} of 72"
    if method == "point-buy":
        if any(v not in POINT_COST for v in vals):
            return "Point buy scores go from 8 to 15 (before race bonuses)"
        spent = sum(POINT_COST[v] for v in vals)
        return f"Points spent: {spent} of 27 · {27 - spent} left · costs: 9→1, 10→2, 11→3, 12→4, 13→5, 14→7, 15→9"
    if method == "standard-array":
        return "Use 15, 14, 13, 12, 10 and 8 once each"
    return "Scores rolled at the table"


def render(repo, cid: str, key: str = "build", fixed_player: str | None = None) -> None:
    rules = Rules(repo.paths.root)
    method = (repo.campaign(cid).get("rules") or {}).get("ability_method", DEFAULT_METHOD)
    k = lambda name: f"{key}-{name}"  # noqa: E731

    # one row per pair, so the fields stay in order when a phone stacks the columns
    r1 = st.columns(2)
    name = r1[0].text_input("Character name", key=k("name"))
    player = fixed_player or r1[1].text_input("Player", key=k("player"))
    r2 = st.columns(2)
    race = r2[0].selectbox("Race", list(rules.races), key=k("race"), format_func=str.title)
    cls = r2[1].selectbox("Class", list(rules.classes), key=k("class"), format_func=str.title)
    r3 = st.columns(2)
    bg = r3[0].selectbox("Background", list(rules.backgrounds), key=k("bg"), format_func=str.title)
    alignment = r3[1].selectbox("Alignment", ALIGNMENTS, index=4, key=k("align"))
    # A toggle, not an expander: the builder itself sits inside an expander on the player
    # view, and older Streamlit versions don't allow an expander inside an expander.
    if st.toggle(f"About {race.title()}, {cls.title()} and {bg.title()}", key=k("about")):
        for label, data in (("Race", rules.races[race]), ("Class", rules.classes[cls]),
                            ("Background", rules.backgrounds[bg])):
            desc = data.get("description")
            if desc:
                st.markdown(f"**{label}:** " + (" ".join(desc) if isinstance(desc, list) else str(desc))[:700])

    st.markdown(f"**Ability scores** · {METHODS[method]}")
    cols = st.columns(6)
    base = {}
    for i, a in enumerate(ABILITIES):
        base[a] = int(cols[i].number_input(a.upper(), min_value=3, max_value=18,
                                           value=DEFAULTS[method][a], key=k(f"ab-{a}-{method}")))
    st.caption(_score_status(method, base))

    sig = f"{race}|{cls}|{bg}"  # choice widgets reset when the combination changes
    plan_choices = rules.choices(race, cls, bg)
    bonus_choice = next((c for c in plan_choices if c.kind == "ability"), None)
    picks = {}
    if bonus_choice:
        picks[bonus_choice.id] = st.multiselect(
            bonus_choice.label, bonus_choice.options, max_selections=bonus_choice.count,
            key=k(f"{sig}-{bonus_choice.id}"), format_func=str.upper)
    scores = rules.final_scores(race, base, picks.get("ability-bonus"))
    st.caption("Final scores after race bonuses, with modifiers: "
               + "   ".join(f"{a.upper()} {v} (mod {modifier(v):+d})" for a, v in scores.items()))

    choices = [c for c in rules.choices(race, cls, bg, scores) if c.kind != "ability"]
    if choices:
        st.markdown("**Choices**")

    def gear_fmt(o):
        about = rules.catalog.describe(o)
        return f"{str(o).title()} · {about}" if about else str(o)

    def ask(ch, wkey):
        fmt = (lambda o: str(o).title()) if ch.kind == "skill" else gear_fmt if ch.kind in ("gear", "equipment") else str
        if ch.count == 1:
            v = st.selectbox(ch.label, [None] + list(ch.options), key=wkey,
                             format_func=lambda o, fmt=fmt: "Choose one" if o is None else fmt(o))
            picks[ch.id] = [v] if v is not None else []
        else:
            picks[ch.id] = st.multiselect(f"{ch.label} (pick {ch.count})", ch.options, max_selections=ch.count,
                                          key=f"{wkey}-{ch.count}", format_func=fmt)

    for ch in choices:
        ask(ch, k(f"{sig}-{ch.id}"))
        # "martial weapon and shield" and the like open a second pick right below
        if ch.kind == "equipment" and picks[ch.id]:
            for sub in rules.subchoices(ch, picks[ch.id][0]):
                ask(sub, k(f"{sig}-{sub.id}-{slug(picks[ch.id][0])}"))

    spec = {"name": name, "player": player, "race": race, "class": cls, "background": bg,
            "alignment": alignment, "method": method, "base": base, "picks": picks,
            "id": slug(name) if name else None}
    try:
        sheet = rules.build(spec)
        problems = []
    except BuildError as e:
        sheet, problems = None, e.problems

    if sheet:
        st.success(f"Ready: {sheet['name']}, {sheet['race']} {sheet['class']} · HP {sheet['hp']['max']} · "
                   f"AC {sheet['ac']} · speed {sheet['speed']} ft")
        st.caption("Skills: " + ", ".join(s.title() for s in sheet["proficiencies"]["skills"]))
    else:
        st.info("Still needed:\n" + "\n".join(f"- {p}" for p in problems))
    if st.button("Create character", type="primary", disabled=sheet is None, key=k("create")):
        try:
            Characters(repo, cid).add(sheet)
            st.session_state.setdefault("flash", []).append(("success", f"Created {sheet['name']}"))
            for wk in [x for x in st.session_state if str(x).startswith(f"{key}-")]:
                del st.session_state[wk]
        except Exception as e:
            st.session_state.setdefault("flash", []).append(("error", str(e)))
        st.rerun()
