"""Character builder screen, shared by the DM view and the player view.

All rules live in dmkit.builder; this file only lays out the choices and shows what
the builder says is still wrong.
"""
from __future__ import annotations

import re

import streamlit as st

from dmkit.builder import DEFAULT_METHOD, METHODS, POINT_COST, STANDARD_ARRAY, BuildError, Rules, slug
from dmkit.characters import ABILITIES, Characters, modifier
from dmkit.equipment import nice

ALIGNMENTS = ["lawful good", "neutral good", "chaotic good", "lawful neutral", "true neutral",
              "chaotic neutral", "lawful evil", "neutral evil", "chaotic evil"]
DEFAULTS = {
    "house-72": {"str": 12, "dex": 12, "con": 12, "int": 12, "wis": 12, "cha": 12},
    "point-buy": {"str": 8, "dex": 8, "con": 8, "int": 8, "wis": 8, "cha": 8},
    "standard-array": {"str": 15, "dex": 14, "con": 13, "int": 12, "wis": 10, "cha": 8},
    "rolled": {"str": 10, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10},
}
LIMITS = {"house-72": (8, 18), "point-buy": (8, 15), "rolled": (3, 18)}
ABILITY_NAMES = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
                 "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}


# ---------- the "about" panel ----------
def _text(x) -> str:
    s = " ".join(map(str, x)) if isinstance(x, list) else str(x)
    return re.sub(r"\s+", " ", s.replace("\\n", " ")).strip()  # the data holds some literal "\n"s


def _sections(desc) -> list[tuple[str | None, str]]:
    """Descriptions are a string, a list, or {section title: text}."""
    if isinstance(desc, dict):
        return [(nice(k), _text(v)) for k, v in desc.items()]
    return [(None, _text(desc))] if desc else []


def _traits(traits) -> None:
    items = traits.items() if isinstance(traits, dict) else [(t, "") for t in traits or []]
    for name, text in items:
        st.markdown(f"**{nice(name)}.** {_text(text)}" if text else f"**{nice(name)}**")


def _facts(rows: list[tuple[str, str]]) -> None:
    rows = [(k, v) for k, v in rows if v]
    if rows:
        st.markdown("\n".join(f"- **{k}:** {v}" for k, v in rows))


def _list(xs) -> str:
    return ", ".join(nice(str(x)) for x in xs or [])


def _skill_text(slots) -> str:
    fixed = [s[0] if isinstance(s, list) else s for s in slots or [] if not isinstance(s, list) or len(s) == 1]
    picks = [s for s in slots or [] if isinstance(s, list) and len(s) > 1]
    out = _list(fixed)
    if picks:
        out += ("; " if out else "") + f"choose {len(picks)} from {_list(sorted({o for p in picks for o in p}))}"
    return out


def about(rules: Rules, race: str, cls: str, bg: str) -> None:
    r, c, b = rules.races[race], rules.classes[cls], rules.backgrounds[bg]
    t_race, t_class, t_bg = st.tabs([nice(race), nice(cls), nice(bg)])
    with t_race:
        ab = r.get("abilities") or {}
        bonus = ", ".join(f"+{ab[k]} {k.upper()}" for k in ABILITIES if ab.get(k))
        if r.get("ability choices"):
            ac = r["ability choices"]
            bonus += f"{', ' if bonus else ''}+{ac['amount']} to {ac['count']} others of your choice"
        size = _text(r.get("size", "")).split(". ")[-1].rstrip(".")
        _facts([("Ability bonuses", bonus), ("Speed", _text(r.get("speed", "")).replace("Your base walking speed is ", "").rstrip(".")),
                ("Size", size.replace("Your size is ", "")),
                ("Languages", _list(l for l in (r.get("proficiencies") or {}).get("languages") or [] if l != "any"))])
        _traits(r.get("traits"))
        for head, text in _sections(r.get("description")):
            st.markdown(f"*{text}*")
    with t_class:
        hd = next(iter(c.get("hit dice") or {"?": 1}))
        p = c.get("proficiencies") or {}
        _facts([("Hit points at level 1", f"{c['hit points'].get('any', '?')} + CON modifier ({hd} hit die)"),
                ("Main ability", " and ".join(ABILITY_NAMES.get(a, a) for a in c.get("primary ability") or [])),
                ("Saving throws", " and ".join(ABILITY_NAMES.get(a, a) for a in c.get("saving throw proficiencies") or [])),
                ("Armor", _list(p.get("armor"))), ("Weapons", _list(p.get("weapons"))), ("Skills", _skill_text(p.get("skills")))])
        _traits(c.get("traits"))
        for head, text in _sections(c.get("description")):
            st.markdown((f"**{head}.** " if head else "") + text)
    with t_bg:
        p = b.get("proficiencies") or {}
        langs = p.get("languages") or []
        _facts([("Skills", _skill_text(p.get("skills"))),
                ("Languages", f"{langs.count('any')} of your choice" if "any" in langs else _list(langs)),
                ("Tools", _list(t if not isinstance(t, list) else " or ".join(t) for t in p.get("tools") or []))])
        _traits(b.get("traits"))
        for head, text in _sections(b.get("description")):
            st.markdown(text)


# ---------- ability scores ----------
def _cost_left(method: str, base: dict) -> int | None:
    if method != "point-buy" or any(v not in POINT_COST for v in base.values()):
        return None
    return 27 - sum(POINT_COST[v] for v in base.values())


def _step(skey: str, delta: int) -> None:
    st.session_state[skey] += delta


def scores_editor(method: str, key, race_bonus: dict) -> dict:
    """One row per ability with − and + buttons (a dropdown for the standard array)."""
    base = {}
    for a in ABILITIES:
        skey = key(f"score-{method}-{a}")
        st.session_state.setdefault(skey, DEFAULTS[method][a])
        base[a] = st.session_state[skey]
    left = _cost_left(method, base)
    if method == "point-buy":
        st.markdown(f"#### {left} of 27 points left" if left is not None else "#### Scores out of range")
        st.progress(max(0, min(1, (27 - (left or 0)) / 27)))
    elif method == "house-72":
        st.markdown(f"#### Total {sum(base.values())} of 72")
    elif method == "standard-array":
        st.caption("Give each of 15, 14, 13, 12, 10 and 8 to one ability.")

    if any(race_bonus.values()):
        st.caption("Race bonuses: " + ", ".join(f"+{race_bonus[a]} {a.upper()}" for a in ABILITIES if race_bonus.get(a))
                   + ". The number after the arrow includes them, with the modifier in brackets.")
    lo, hi = LIMITS.get(method, (3, 18))
    for a in ABILITIES:
        skey = key(f"score-{method}-{a}")
        v = base[a]
        bonus = race_bonus.get(a, 0)
        final = v + bonus
        row = st.container(horizontal=True, vertical_alignment="center", gap="small", key=key(f"row-{a}"))
        with row:
            st.markdown(f"**{a.upper()}**", width=40)
            if method == "standard-array":
                st.selectbox(a.upper(), STANDARD_ARRAY, key=skey, label_visibility="collapsed", width=90)
                v = st.session_state[skey]
                final = v + bonus
            else:
                step_up = POINT_COST.get(v + 1, 99) - POINT_COST.get(v, 0) if method == "point-buy" else 0
                can_up = v < hi and (left is None or step_up <= left) and not (method == "house-72" and sum(base.values()) >= 72)
                st.button("−", key=key(f"dn-{a}"), on_click=_step, args=(skey, -1), disabled=v <= lo, width=40)
                # a flat, disabled button lines up with the − and + beside it
                st.button(f"**{v}**", key=key(f"val-{a}"), type="tertiary", width=40)  # does nothing when tapped
                st.button("+", key=key(f"up-{a}"), on_click=_step, args=(skey, 1), disabled=not can_up, width=40)
            st.markdown(f"→ **{final}** ({modifier(final):+d})", width="content")
    if method == "point-buy":
        st.caption("Each score starts at 8. Raising it to 14 or 15 costs 2 points a step; below that, 1.")
    return {a: st.session_state[key(f"score-{method}-{a}")] for a in ABILITIES}


# ---------- the builder ----------
def render(repo, cid: str, key: str = "build", fixed_player: str | None = None) -> None:
    rules = Rules(repo.paths.root)
    cat = rules.catalog
    method = (repo.campaign(cid).get("rules") or {}).get("ability_method", DEFAULT_METHOD)
    k = lambda name: f"{key}-{name}"  # noqa: E731

    # four steps as tabs: everything stays filled in while you move between them
    t_who, t_scores, t_choices, t_review = st.tabs(["1 · Who", "2 · Ability scores", "3 · Choices and gear",
                                                     "4 · Review and create"], key=k("steps"))
    with t_who:
        # one row per pair, so the fields stay in order when a phone stacks the columns
        r1 = st.columns(2)
        name = r1[0].text_input("Character name", key=k("name"))
        player = fixed_player or r1[1].text_input("Player", key=k("player"))
        r2 = st.columns(2)
        race = r2[0].selectbox("Race", list(rules.races), key=k("race"), format_func=nice)
        cls = r2[1].selectbox("Class", list(rules.classes), key=k("class"), format_func=nice)
        r3 = st.columns(2)
        bg = r3[0].selectbox("Background", list(rules.backgrounds), key=k("bg"), format_func=nice)
        alignment = r3[1].selectbox("Alignment", ALIGNMENTS, index=4, key=k("align"), format_func=nice)
        # A toggle, not an expander: the builder itself sits inside an expander on the player
        # view, and older Streamlit versions don't allow an expander inside an expander.
        if st.toggle(f"Read about {nice(race)}, {nice(cls)} and {nice(bg)}", key=k("about")):
            with st.container(border=True):
                about(rules, race, cls, bg)

        st.caption("Next: the Ability scores tab.")
    with t_scores:
        st.markdown(f"**Ability scores** · {METHODS[method]}")
        sig = f"{race}|{cls}|{bg}"  # choice widgets reset when the combination changes
        plan_choices = rules.choices(race, cls, bg)
        bonus_choice = next((c for c in plan_choices if c.kind == "ability"), None)
        picks = {}
        if bonus_choice:
            picks[bonus_choice.id] = _multi(bonus_choice, k(f"{sig}-{bonus_choice.id}"), str.upper)
        race_bonus = dict((rules.races[race].get("abilities") or {}))
        for a in picks.get("ability-bonus", []):
            race_bonus[a] = race_bonus.get(a, 0) + (rules.races[race].get("ability choices") or {}).get("amount", 0)
        base = scores_editor(method, k, race_bonus)
        scores = rules.final_scores(race, base, picks.get("ability-bonus"))

        st.caption("Next: the Choices and gear tab.")
    with t_choices:
        choices = [c for c in rules.choices(race, cls, bg, scores) if c.kind != "ability"]
        if choices:
            st.markdown("**Choices**")

        def fmt_for(ch):
            if ch.kind in ("gear", "equipment"):
                return cat.label
            if ch.kind == "language":
                return str
            return nice

        def ask(ch, wkey):
            fmt = fmt_for(ch)
            if ch.count == 1:
                v = st.selectbox(ch.label, [None] + list(ch.options), key=wkey,
                                 format_func=lambda o, fmt=fmt: "Choose one" if o is None else fmt(o))
                picks[ch.id] = [v] if v is not None else []
            else:
                picks[ch.id] = _multi(ch, f"{wkey}-{ch.count}", fmt)

        for ch in choices:
            ask(ch, k(f"{sig}-{ch.id}"))
            # "martial weapon and shield" and the like open a second pick right below
            if ch.kind in ("equipment", "subclass") and picks[ch.id]:
                if ch.kind == "subclass":
                    about_sub = rules.subclass_data(cls, picks[ch.id][0])
                    for fname, ftext in (about_sub.get("features") or {}).items():
                        st.caption(f"**{fname}.** {ftext}")
                for sub in rules.subchoices(ch, picks[ch.id][0], cls):
                    ask(sub, k(f"{sig}-{sub.id}-{slug(picks[ch.id][0])}"))

        st.caption("Next: the Review and create tab.")
    with t_review:
        spec = {"name": name, "player": player, "race": race, "class": cls, "background": bg,
                "alignment": alignment, "method": method, "base": base, "picks": picks,
                "id": slug(name) if name else None}
        try:
            sheet = rules.build(spec)
            problems = []
        except BuildError as e:
            sheet, problems = None, e.problems

        if sheet:
            st.success(f"Ready: {sheet['name']}, {nice(sheet['race'])} {nice(sheet['class'])} · HP {sheet['hp']['max']} · "
                       f"AC {sheet['ac']} · speed {sheet['speed']} ft")
            with st.container(border=True):  # a preview of the sheet before it's saved
                st.markdown("   ".join(f"**{a.upper()}** {v} ({modifier(v):+d})" for a, v in sheet["abilities"].items()))
                st.caption("Skills: " + ", ".join(nice(s) for s in sheet["proficiencies"]["skills"]))
                for a in cat.attacks(sheet):
                    st.caption(f"{nice(a['weapon'])}: {a['bonus']:+d} to hit, {a['damage']} {a['damage_type']}")
                gear = [e["item"] + (f" x{e['qty']}" if e["qty"] > 1 else "") for e in sheet["inventory"]]
                st.caption("Gear: " + ", ".join(gear))
                if sheet.get("spells"):
                    st.caption("Spells: " + ", ".join(nice(x) for x in sheet["spells"]))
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


def _multi(ch, wkey: str, fmt) -> list:
    """Pick several. No hard cap in the widget (it flashes a warning at the limit); a counter says where you are."""
    got = st.multiselect(f"{ch.label} (pick {ch.count})", ch.options, key=wkey, format_func=fmt,
                         placeholder=f"Choose {ch.count}")
    n = len(got)
    if n == ch.count:
        st.caption(f"✓ {n} of {ch.count} picked")
    elif n < ch.count:
        st.caption(f"{n} of {ch.count} picked")
    else:
        st.caption(f"⚠ {n} picked, only {ch.count} allowed. Remove {n - ch.count}.")
    return got
