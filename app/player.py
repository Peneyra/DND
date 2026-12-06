"""Player view: a phone-sized page for one character.

Served on the home network by `dm app --players`. Players see their own sheet, the
story the DM has posted, the public side of the initiative order, and the party's rolls.
They can roll checks, saves, weapon attacks, damage and dice for their own character, and
manage their own inventory and coins. They can't see scenarios, the DM's rolls, monster
hit points or unrevealed NPC names, and they can't change anything else.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(os.environ.get("DM_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dmkit.characters import ABILITIES, SKILLS, Characters, check_bonus, modifier, proficiency_bonus  # noqa: E402
from dmkit.combat import Encounter  # noqa: E402
from dmkit.data import Repo  # noqa: E402
from dmkit.paths import Paths  # noqa: E402
from dmkit.session import Session  # noqa: E402
from dmkit.story import Story  # noqa: E402
from dmkit.presence import new_seat, release, taken_by_others, touch  # noqa: E402
from dmkit.equipment import nice  # noqa: E402

REFRESH_SECONDS = 3

st.set_page_config(page_title="Player", page_icon="🛡️", layout="centered")
repo = Repo(Paths(ROOT))


def table_campaigns() -> list[str]:
    return [c for c in repo.campaign_ids() if repo.campaign(c).get("mode") != "chat"]


# ---------- who am I? (kept in the URL so a phone can bookmark it) ----------
qp = st.query_params
campaigns = table_campaigns()
if not campaigns:
    st.info("No campaigns yet. Ask your DM to create one.")
    st.stop()
live = repo.live_campaign_ids(campaigns)
cid = qp.get("campaign") if qp.get("campaign") in campaigns else None
if cid is None:
    # Default to the game that's actually running, so players land where the DM is.
    default = campaigns.index(live[0]) if live else 0
    cid = campaigns[0] if len(campaigns) == 1 else st.selectbox(
        "Campaign", campaigns, index=default, format_func=lambda c: f"{c} · live" if c in live else c)


@st.fragment(run_every=REFRESH_SECONDS)
def live_campaign_banner():
    """Say which campaign is live, and offer a switch when this one isn't."""
    now_live = repo.live_campaign_ids(table_campaigns())
    n = repo.campaign(cid).get("current_session")
    if n is not None:
        st.caption(f"Campaign **{cid}** · session {n} live")
        return
    others = [c for c in now_live if c != cid]
    if not others:
        st.caption(f"Campaign **{cid}** · no session running yet")
        return
    st.warning(f"No game is running in **{cid}**. Your DM's game is in **{others[0]}**.")
    if st.button(f"Switch to {others[0]}", key="switch-live"):
        keep = st.query_params.get("seat")
        st.query_params.clear()
        st.query_params["campaign"] = others[0]
        if keep:
            st.query_params["seat"] = keep
        st.rerun()


live_campaign_banner()
chars = Characters(repo, cid)
party = [c for c in (repo.campaign(cid).get("party") or []) if c in chars.ids()]
# this screen's seat: kept in the URL so a refresh still counts as the same screen
if not qp.get("seat"):
    st.query_params["seat"] = new_seat()
seat = st.query_params["seat"]
taken = taken_by_others(repo, cid, seat)
char_id = qp.get("char") if qp.get("char") in party else None
if char_id and char_id in taken:
    st.warning(f"{chars.get(char_id)['name']} is already being played on another screen. Pick your own character.")
    char_id = None
if char_id is None:
    for kind, text in st.session_state.pop("flash", []):
        getattr(st, kind)(text)
    st.title("Who are you playing?")
    free = [c for c in party if c not in taken]
    if free:
        names = {chars.get(c)["name"]: c for c in free}

        def who(n):
            ch = chars.get(names[n])
            return f"**{n}** · {nice(ch['race'])} {nice(ch['class'])} {ch['level']} · played by {ch['player']}"
        pick = st.radio("Character", list(names), label_visibility="collapsed", format_func=who)
        if st.button("This is me", type="primary"):
            if names[pick] in taken_by_others(repo, cid, seat):  # someone took it a moment ago
                flash("error", f"{pick} was just picked on another screen.")
            else:
                touch(repo, cid, names[pick], pick, seat)
                st.query_params.update({"campaign": cid, "char": names[pick], "seat": seat})
            st.rerun()
    elif party:
        st.info("Every character here is being played on another screen. Make your own below.")
    else:
        st.info("No characters in this campaign yet. Make one below, or ask your DM.")
    if taken & set(party):
        st.caption("Being played on other screens: " + ", ".join(chars.get(c)["name"] for c in party if c in taken))
    # stays open while you're building, even if someone else finishes a character meanwhile
    building = any(v for k, v in st.session_state.items() if str(k) in ("pbuild-name", "pbuild-player"))
    with st.expander("Make a new character", expanded=not free or building, key="pbuild-box"):
        import builder_ui
        builder_ui.render(repo, cid, key="pbuild")
    st.stop()

session = Session(repo, cid)


def flash(kind, text):
    st.session_state.setdefault("flash", []).append((kind, text))


# ---------- live parts: refresh on their own so the phone stays current ----------
@st.fragment(run_every=REFRESH_SECONDS)
def live_sheet():
    c = chars.get(char_id)
    touch(repo, cid, char_id, c["name"], seat)  # holds this character for this screen; the DM sees it's open
    hp = c["hp"]
    st.title(c["name"])
    st.caption(f"{c['race']} {c['class']} {c['level']} · played by {c['player']}")
    temp = f" (+{hp['temp']} temp)" if hp.get("temp") else ""
    st.markdown(f"### HP {hp['current']}/{hp['max']}{temp} · AC {c['ac']} · Prof +{proficiency_bonus(c['level'])}")
    if hp["current"] == 0:
        ds = c.get("death_saves") or {"success": 0, "fail": 0}
        ticks = "✓" * ds["success"] + "○" * (3 - ds["success"]) + "   " + "✗" * ds["fail"] + "○" * (3 - ds["fail"])
        if ds["fail"] >= 3:
            st.error("You have died.")
        elif ds["success"] >= 3:
            st.warning(f"You're at 0 HP but stable. {ticks}")
        else:
            st.error(f"You're at 0 HP. On your turn, roll a death save.   {ticks}")
            if st.button("Roll death save", type="primary", key="deathsave", use_container_width=True):
                try:
                    r, state = chars.death_save(char_id)
                    flash("success", f"Death save: {r} · {state}")
                except Exception as e:
                    flash("error", str(e))
                st.rerun()
    if c.get("conditions"):
        st.warning("Conditions: " + ", ".join(c["conditions"]))


@st.fragment(run_every=REFRESH_SECONDS)
def live_initiative():
    enc = Encounter(repo, cid)
    if not enc.active():
        return
    if not enc.in_fight(char_id):
        st.info("A fight has started. Roll initiative to join it.")
        if st.button("Roll initiative", type="primary", key="join-fight", use_container_width=True):
            try:
                e = enc.add_pc(char_id)
                flash("success", f"Initiative {e['init']}")
            except Exception as err:
                flash("error", str(err))
            st.rerun()
    view = enc.public_view()
    st.subheader(f"⚔️ {view['name']} · round {view['round']}")
    me = chars.get(char_id)["name"]
    for r in view["rows"]:
        marker = "▶ " if r["current"] else ""
        state = r["hp"] if r["hp"] else r["health"]
        conds = f" · {', '.join(r['conditions'])}" if r["conditions"] else ""
        line = f"{marker}**{r['init']}** {r['name']} · {state}{conds}"
        if r["current"] and r["name"] == me:
            st.success(f"Your turn! {line}")
            turn_id = f"{view['round']}"
            if st.session_state.get("seen-turn") != turn_id:
                st.toast("⚔️ It's your turn!")
                st.session_state["seen-turn"] = turn_id
        else:
            st.markdown(line)


STORY_SHOWN = 4


@st.fragment(run_every=REFRESH_SECONDS)
def live_story():
    posts = Story(repo, cid).entries()
    if not posts:
        return
    newest_id = posts[-1]["id"]
    if st.session_state.get("seen-story", newest_id) < newest_id:
        st.toast("📜 New story from the DM")
    st.session_state["seen-story"] = newest_id
    st.subheader("📜 Story")
    newest, *older = list(reversed(posts))
    st.info(newest["text"])
    for e in older[:STORY_SHOWN - 1]:
        st.markdown(e["text"])
    if len(older) >= STORY_SHOWN:
        with st.expander(f"Earlier ({len(older) - STORY_SHOWN + 1})"):
            for e in older[STORY_SHOWN - 1:]:
                st.markdown(e["text"])


@st.fragment(run_every=REFRESH_SECONDS)
def live_rolls():
    if session.current() is None:
        st.caption("No session running.")
        return
    party_names = {chars.get(c)["name"] for c in party}
    rolls = [e for e in session.events() if e["type"] == "roll" and e.get("who") in party_names]
    for e in reversed(rolls[-8:]):
        why = f" · {e['reason']}" if e.get("reason") else ""
        st.markdown(f"🎲 {e['who']}: {e['expr']} = **{e['total']}**{why}")
    if not rolls:
        st.caption("No party rolls yet this session.")


for kind, text in st.session_state.pop("flash", []):
    getattr(st, kind)(text)

live_sheet()
if Encounter(repo, cid).active():  # in a fight, the turn order comes first
    live_initiative()
    live_story()
else:
    live_story()
    live_initiative()

# ---------- rolling ----------
st.subheader("Roll")
open_session = session.current() is not None
c = chars.get(char_id)
mode = st.radio("Mode", ["normal", "advantage", "disadvantage"], horizontal=True,
                help="Applies to checks, saves and weapon attacks")
roll_mode = {"advantage": "adv", "disadvantage": "dis"}.get(mode)


def roll_button(what: str, label: str, k: str) -> None:
    bonus = check_bonus(c, what)[0]
    if st.button(f"{label} {bonus:+d}", key=k, disabled=not open_session):
        try:
            r, lbl = chars.check(char_id, what, roll_mode)
            flash("success", f"{lbl}: {r}")
        except Exception as e:
            flash("error", str(e))
        st.rerun()


# one tap to roll: every skill, save and ability with its bonus on the button
profs = {s.lower() for s in (c.get("proficiencies") or {}).get("skills") or []}
st.caption("Skills (● proficient)")
with st.container(horizontal=True, wrap=True, gap="small", key="grid-skills"):
    for sk in SKILLS:
        roll_button(sk, ("● " if sk in profs else "") + nice(sk), f"chk-{sk}")
st.caption("Saving throws and plain ability checks")
with st.container(horizontal=True, wrap=True, gap="small", key="grid-saves"):
    for a in ABILITIES:
        roll_button(f"{a} save", f"{a.upper()} save", f"chk-{a}-save")
    for a in ABILITIES:
        roll_button(a, a.upper(), f"chk-{a}")
st.subheader("Attacks")
import inventory_ui  # noqa: E402
inventory_ui.attacks(repo, cid, char_id, "patk", open_session, roll_mode)
with st.form("dice", clear_on_submit=True):
    expr = st.text_input("Other dice", placeholder="1d8+3")
    why = st.text_input("For", placeholder="Shortsword damage")
    if st.form_submit_button("Roll dice", disabled=not open_session, use_container_width=True) and expr:
        try:
            flash("success", str(session.roll(expr, who=c["name"], reason=why or None)))
        except Exception as e:
            flash("error", str(e))
        st.rerun()
if not open_session:
    st.caption("Rolling opens when the DM starts the session.")

st.subheader("Party rolls")
live_rolls()

# ---------- full sheet ----------
with st.expander("Abilities and skills"):
    st.markdown("   ".join(f"**{k.upper()}** {v} ({modifier(v):+d})" for k, v in c["abilities"].items()))
    profs = {s.lower() for s in (c.get("proficiencies") or {}).get("skills") or []}
    st.markdown("\n".join(f"- {'●' if s in profs else '○'} {s.title()} {check_bonus(c, s)[0]:+d}" for s in SKILLS))
    saves = set((c.get("proficiencies") or {}).get("saves") or [])
    st.markdown("**Saves** " + "   ".join(f"{'●' if a in saves else '○'} {a.upper()} {check_bonus(c, a + ' save')[0]:+d}"
                                       for a in ABILITIES))
with st.expander("Inventory"):
    inventory_ui.inventory(repo, cid, char_id, "pinv")
if c.get("spells"):
    st.subheader("Spells")
    import spells_ui  # noqa: E402
    spells_ui.render(repo, cid, char_id, "psp", open_session)
import levels_ui  # noqa: E402
st.subheader("Features")
levels_ui.features(repo, cid, char_id, "pfeat")
with st.expander("Hit points, rests and level up"):
    h = st.container(horizontal=True, vertical_alignment="bottom", key="hp-self")
    with h:
        amt = int(st.number_input("Amount", min_value=0, value=0, step=1, key="hp-amt", width=120))
        if st.button("Heal", key="hp-heal", disabled=amt == 0):
            chars.adjust_hp(char_id, amt)
            flash("success", f"Healed {amt}")
            st.rerun()
        if st.button("Set temp HP", key="hp-temp", disabled=amt == 0):
            chars.set_temp_hp(char_id, amt)
            flash("success", f"Temporary HP {amt}")
            st.rerun()
    st.caption("Damage is the DM's to apply.")
    levels_ui.rests(repo, cid, char_id, "prest")
    levels_ui.level_up(repo, cid, char_id, "plvl")
if c.get("backstory"):
    with st.expander("Backstory"):
        st.write(c["backstory"])

if st.button("Switch character"):
    release(repo, cid, char_id, seat)  # free this character for someone else straight away
    st.query_params.clear()
    st.query_params.update({"campaign": cid, "seat": seat})
    st.rerun()
