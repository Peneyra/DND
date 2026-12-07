"""Player view: a phone-sized page for one character.

Served on the home network by `dm app --players`. The home screen is the story the DM
has posted. A bar at the top of every screen holds the menu, a Story button (with a dot
when something new arrives) and a Roll button, which opens a step-by-step roll menu.
Players can't see scenarios, the DM's rolls, monster hit points or unrevealed NPC names,
and they can't change anything except their own coins, gear, healing and slots.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(os.environ.get("DM_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dmkit.characters import ABILITIES, SKILLS, Characters, check_bonus, modifier, passive, proficiency_bonus  # noqa: E402
from dmkit.combat import Encounter  # noqa: E402
from dmkit.data import Repo  # noqa: E402
from dmkit.equipment import nice  # noqa: E402
from dmkit.paths import Paths  # noqa: E402
from dmkit.presence import new_seat, release, taken_by_others, touch  # noqa: E402
from dmkit.session import Session  # noqa: E402
from dmkit.story import Story  # noqa: E402
from dmkit.wording import ABILITY_NAMES, check_name, death_state, feed_line, say, signed  # noqa: E402

REFRESH_SECONDS = 3

st.set_page_config(page_title="Player", page_icon="🛡️", layout="centered")
repo = Repo(Paths(ROOT))


def table_campaigns() -> list[str]:
    return [c for c in repo.campaign_ids() if repo.campaign(c).get("mode") != "chat"]


def flash(kind, text):
    st.session_state.setdefault("flash", []).append((kind, text))


def show_flash():
    for kind, text in st.session_state.pop("flash", []):
        getattr(st, kind)(text)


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
picking = qp.get("char") is None


@st.fragment(run_every=REFRESH_SECONDS)
def live_campaign_banner():
    """Say which campaign is live, and offer a switch when this one isn't. Quiet in play when all is well."""
    now_live = repo.live_campaign_ids(table_campaigns())
    n = repo.campaign(cid).get("current_session")
    if n is not None:
        if picking:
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
    live_campaign_banner()
    show_flash()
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

# ---------- screens ----------
MENU = {"sheet": "🧍 Character", "gear": "🎒 Gear and coins", "spells": "✨ Spells",
        "features": "⚡ Features and rests", "table": "🎲 Table rolls"}
screen = qp.get("view") if qp.get("view") in (*MENU, "roll") else "story"


def go(view: str) -> None:
    if view == "story":
        st.query_params.pop("view", None)
    else:
        st.query_params["view"] = view
    st.rerun()


def newest_story_id() -> int | None:
    posts = Story(repo, cid).entries()
    return posts[-1]["id"] if posts else None


# ---------- top bar: menu, Story (with a dot), Roll ----------
@st.fragment(run_every=REFRESH_SECONDS)
def story_button():
    newest = newest_story_id()
    if "seen-story" not in st.session_state:
        st.session_state["seen-story"] = newest  # old posts don't count as news
    if screen == "story":
        st.session_state["seen-story"] = newest
    seen = st.session_state["seen-story"]
    unseen = newest is not None and (seen is None or seen < newest)
    if unseen and st.session_state.get("toasted-story") != newest:
        st.toast("📜 New story from the DM")
        st.session_state["toasted-story"] = newest
    label = "📜 Story  🔴" if unseen else "📜 Story"
    if st.button(label, key="nav-story", type="primary" if unseen else "secondary"):
        go("story")


bar = st.container(horizontal=True, vertical_alignment="center", gap="small", key="topbar")
with bar:
    with st.popover("☰", key=f"menu-{screen}"):  # a fresh key per screen, so it closes after you pick
        c0 = chars.get(char_id)
        for view, label in MENU.items():
            if view == "spells" and not c0.get("spells"):
                continue
            if st.button(label, key=f"menu-go-{view}", use_container_width=True,
                         type="primary" if view == screen else "secondary"):
                go(view)
        if st.button("Switch character", key="switch-char", use_container_width=True, type="tertiary"):
            release(repo, cid, char_id, seat)  # free this character for someone else straight away
            st.query_params.clear()
            st.query_params.update({"campaign": cid, "seat": seat})
            st.rerun()
    story_button()
    if st.button("🎲 Roll", key="nav-roll", type="primary" if screen == "roll" else "secondary"):
        go("roll")


# ---------- the strip: who you are and how you're doing, on every screen ----------
@st.fragment(run_every=REFRESH_SECONDS)
def live_strip():
    c = chars.get(char_id)
    touch(repo, cid, char_id, c["name"], seat)  # holds this character for this screen; the DM sees it's open
    hp = c["hp"]
    temp = f" (+{hp['temp']} temporary)" if hp.get("temp") else ""
    st.markdown(f"**{c['name']}** · {nice(c['race'])} {nice(c['class'])}, level {c['level']}  \n"
                f"HP **{hp['current']}** of {hp['max']}{temp} · AC **{c['ac']}**")
    if c.get("conditions"):
        st.warning(", ".join(nice(x) for x in c["conditions"]))
    enc = Encounter(repo, cid)
    if enc.active():
        view = enc.public_view()
        turn = next((r for r in view["rows"] if r["current"]), None)
        if turn and turn["name"] == c["name"]:
            st.success("⚔️ Your turn!")
            if st.session_state.get("seen-turn") != view["round"]:
                st.toast("⚔️ It's your turn!")
                st.session_state["seen-turn"] = view["round"]
    if hp["current"] == 0:
        ds = c.get("death_saves") or {"success": 0, "fail": 0}
        ticks = f"successes {'●' * ds['success']}{'○' * (3 - ds['success'])} · failures {'●' * ds['fail']}{'○' * (3 - ds['fail'])}"
        if ds["fail"] >= 3:
            st.error("You have died.")
        elif ds["success"] >= 3:
            st.warning(f"You're down but stable. {ticks}")
        else:
            st.error(f"You're down. Roll a death save on your turn. {ticks}")
            if st.button("Roll death save", type="primary", key="deathsave", use_container_width=True):
                roll_death_save()


def roll_death_save():
    try:
        r, state = chars.death_save(char_id)
        flash("success", say("Death save", r) + f" That's {death_state(state)}")
    except Exception as e:
        flash("error", str(e))
    st.rerun()


live_strip()
live_campaign_banner()
show_flash()
open_session = session.current() is not None


# ---------- story (home) ----------
@st.fragment(run_every=REFRESH_SECONDS)
def live_fight():
    enc = Encounter(repo, cid)
    if not enc.active():
        return
    view = enc.public_view()
    with st.container(border=True):
        st.markdown(f"**⚔️ {view['name']} · round {view['round']}**")
        if not enc.in_fight(char_id):
            st.info("A fight has started. Roll initiative to join it.")
            if st.button("Roll initiative", type="primary", key="join-fight", use_container_width=True):
                join_fight()
        me = chars.get(char_id)["name"]
        for r in view["rows"]:
            state = r["hp"] if r["hp"] else r["health"]
            conds = f" · {', '.join(r['conditions'])}" if r["conditions"] else ""
            line = f"{r['init']} · {r['name']} · {state}{conds}"
            st.markdown(f"▶ **{line}**" + ("  ← you" if r["name"] == me else "") if r["current"] else line)


def join_fight():
    try:
        e = Encounter(repo, cid).add_pc(char_id)
        flash("success", f"Initiative: **{e['init']}**. You're in the fight.")
    except Exception as err:
        flash("error", str(err))
    st.rerun()


STORY_SHOWN = 4


@st.fragment(run_every=REFRESH_SECONDS)
def live_newest():
    posts = Story(repo, cid).entries()
    if not posts:
        st.caption("Nothing from the DM yet. The story shows up here as it happens.")
        return
    st.session_state["seen-story"] = posts[-1]["id"]
    with st.container(border=True):
        st.markdown(posts[-1]["text"])


@st.fragment(run_every=1)  # every second, so a 3-second undo window is usable
def live_moves():
    """Answer the newest post: pick a suggested action or type one, then Suggest or Commit."""
    from dmkit import moves as mv
    from dmkit.wording import check_name
    if session.current() is None:
        return
    stt = mv.status(repo, cid)
    p = stt.get("prompt")
    if p is None:
        return
    pid = p["id"]
    me = chars.get(char_id)
    for i, r in enumerate(p["rolls"]):
        if r["char"] == char_id and char_id not in stt["rolled"]:
            label = check_name(r["check"]) + {"adv": " with advantage", "dis": " with disadvantage"}.get(r.get("mode"), "")
            if st.button(f"🎲 The DM asks for a {label}", key=f"mv-roll-{pid}-{i}", type="primary",
                         use_container_width=True):
                try:
                    flash("success", say(check_name(r["check"]), chars.check(char_id, r["check"], r.get("mode"))[0]))
                except Exception as e:
                    flash("error", str(e))
                st.rerun(scope="app")
    pend = stt.get("pending_commit")
    if pend:
        u1, u2 = st.columns([3, 1], vertical_alignment="center")
        u1.warning(f"**{pend['name']}** committed: {pend['text']}")
        if u2.button(f"Undo ({max(0, int(pend['seconds_left']))}s)", key=f"mv-undo-{pid}", use_container_width=True):
            try:
                mv.undo(repo, cid, char_id)
            except Exception as e:
                flash("error", str(e))
            st.rerun(scope="app")
    elif stt.get("committed"):
        st.success(f"**{stt['committed']['name']}** committed: {stt['committed']['text']}. The DM is on it.")
        return
    if stt["decision"] == "standby":
        st.info("💤 The DM has stepped away. Wake them with a message in the chat; they'll act on the moves below.")
    for m in stt["moves"]:
        if m["char"] != char_id:
            st.caption(f"{m['name']} {'committed' if m['commit'] else 'suggests'}: {m['text']}")
    if char_id not in stt["in_play"] and Encounter(repo, cid).active():
        st.caption("Not your turn yet.")
        return
    mine = next((m for m in stt["moves"] if m["char"] == char_id), None)
    other = "Something else…"
    choices = p["options"] + [other]
    if mine and mine["text"] not in p["options"]:
        st.session_state.setdefault(f"mv-text-{pid}", mine["text"])
    if p["options"]:
        pick = st.radio("What do you do?", choices, key=f"mv-pick-{pid}",
                        index=(p["options"].index(mine["text"]) if mine and mine["text"] in p["options"]
                               else len(choices) - 1 if mine else None))
    else:  # no suggested actions on this post: just the box
        pick = other
    text = pick
    if pick == other:
        text = st.text_input("What do you do?" if not p["options"] else "Your move", key=f"mv-text-{pid}",
                             placeholder="I check the booth for my pack")
    row = st.container(horizontal=True, key=f"mv-row-{pid}")
    with row:
        for commit, label in ((False, "Suggest"), (True, "Commit")):
            if st.button(label, key=f"mv-{'commit' if commit else 'suggest'}-{pid}",
                         type="primary" if commit else "secondary", disabled=not text or text == other,
                         help="Decides for the whole party after a 3-second undo" if commit
                         else "Shows the table and the DM what you'd like to do"):
                try:
                    mv.suggest(repo, cid, char_id, text, commit=commit)
                except Exception as e:
                    flash("error", str(e))
                st.rerun(scope="app")
    if mine:
        st.caption(f"You {'committed' if mine['commit'] else 'suggested'}: {mine['text']}. You can change it until the DM answers.")
    if stt["decision"] == "wait" and not pend:
        if stt["stage"] == "reading":
            left = max(0, mv.READING - stt["elapsed"])
            st.caption(f"Reading time. The DM answers in about {left // 60 + 1} min once everyone's in, or right away on a commit.")
        elif stt["waiting_on"]:
            names = [chars.get(c)["name"] for c in stt["waiting_on"]]
            st.caption("Waiting on " + ", ".join(names) + ".")
    elif stt["decision"] == "act":
        st.caption("Everyone's in. The DM is on it.")


@st.fragment(run_every=REFRESH_SECONDS)
def live_older():
    posts = Story(repo, cid).entries()
    older = list(reversed(posts))[1:]
    for e in older[:STORY_SHOWN - 1]:
        st.markdown(e["text"])
        st.divider()
    if len(older) >= STORY_SHOWN:
        with st.expander(f"Earlier ({len(older) - STORY_SHOWN + 1})"):
            for e in older[STORY_SHOWN - 1:]:
                st.markdown(e["text"])
                st.divider()


# ---------- roll: a step-by-step menu ----------
MODES = ["Disadvantage", "Normal", "Advantage"]


def do_roll(fn) -> None:
    """Run a roll, keep the result to show at the top, and put the toggle back to Normal."""
    try:
        st.session_state["roll-result"] = ("success", fn())
    except Exception as e:  # dmkit raises readable errors
        st.session_state["roll-result"] = ("error", str(e))
    st.session_state["roll-reset"] = True
    st.rerun()


def grid(key: str):
    return st.container(horizontal=True, wrap=True, gap="small", key=key)


def roll_screen() -> None:
    c = chars.get(char_id)
    if st.session_state.pop("roll-reset", False) or st.session_state.get("roll-mode") not in MODES:
        st.session_state["roll-mode"] = "Normal"
    if "roll-result" in st.session_state:
        kind, text = st.session_state.pop("roll-result")
        getattr(st, kind)(text)
    if not open_session:
        st.caption("Rolling opens when the DM starts the session.")
    mode = st.segmented_control("Roll with", MODES, key="roll-mode", required=True, width="stretch",
                                help="For checks, saves and attacks. Goes back to Normal after each roll.")
    roll_mode = {"Advantage": "adv", "Disadvantage": "dis"}.get(mode)
    path = st.session_state.setdefault("roll-path", [])
    off = not open_session

    def step(*p):
        st.session_state["roll-path"] = list(p)
        st.rerun()

    if path:
        names = {"skill": "Skill check", "ability": "Ability check", "save": "Saving throw",
                 "attack": "Weapon attack", "spell": "Spell", "dice": "Other dice"}
        trail = " › ".join([names.get(path[0], path[0])] + [nice(x) for x in path[1:]])
        row = st.container(horizontal=True, vertical_alignment="center", key="roll-trail")
        with row:
            if st.button("‹ Back", key="roll-back", type="tertiary"):
                step(*path[:-1])
            st.markdown(f"**{trail}**")

    def check(what: str, label: str, key: str) -> None:
        bonus = check_bonus(c, what)[0]
        if st.button(f"{label} {signed(bonus)}", key=key, disabled=off):
            do_roll(lambda: say(check_name(what), chars.check(char_id, what, roll_mode)[0]))

    if not path:
        enc = Encounter(repo, cid)
        hp0 = c["hp"]["current"] == 0
        with grid("roll-top"):
            for k, label in (("skill", "Skill check"), ("ability", "Ability check"), ("save", "Saving throw")):
                if st.button(label, key=f"rcat-{k}"):
                    step(k)
            if chars.attacks(char_id) and st.button("Weapon attack", key="rcat-attack"):
                step("attack")
            if c.get("spells") and st.button("Spell", key="rcat-spell"):
                step("spell")
            if enc.active() and not enc.in_fight(char_id) and st.button("Initiative", key="rcat-init", disabled=off):
                join_fight()
            if hp0 and st.button("Death save", key="rcat-death", disabled=off):
                roll_death_save()
            if st.button("Other dice", key="rcat-dice"):
                step("dice")
    elif path[0] == "skill":
        trained = {s.lower() for s in (c.get("proficiencies") or {}).get("skills") or []}
        for title, group in (("Trained", [s for s in SKILLS if s in trained]),
                             ("Untrained", [s for s in SKILLS if s not in trained])):
            if group:
                st.caption(title)
                with grid(f"grid-{title}"):
                    for sk in group:
                        check(sk, nice(sk), f"chk-{sk}")
    elif path[0] == "ability":
        with grid("grid-ability"):
            for a in ABILITIES:
                check(a, ABILITY_NAMES[a], f"chk-{a}")
    elif path[0] == "save":
        saves = set((c.get("proficiencies") or {}).get("saves") or [])
        with grid("grid-saves"):
            for a in ABILITIES:
                check(f"{a} save", ABILITY_NAMES[a] + (" ✓" if a in saves else ""), f"chk-{a}-save")
        st.caption("✓ marks the saves your class is trained in.")
    elif path[0] == "attack" and len(path) == 1:
        with grid("grid-weapons"):
            for a in chars.attacks(char_id):
                if st.button(f"{nice(a['weapon'])} {signed(a['bonus'])}", key=f"rw-{a['weapon']}"):
                    step("attack", a["weapon"])
    elif path[0] == "attack":
        import inventory_ui
        a = next((x for x in chars.attacks(char_id) if x["weapon"] == path[1]), None)
        if a is None:
            st.caption("You're not holding that any more.")
            return
        st.markdown(inventory_ui.attack_line(a))
        two = st.toggle("Two hands", key="patk-two", disabled=not a["two_handed"]) if a["two_handed"] else False
        w = a["weapon"]
        with grid("grid-attack"):
            if st.button("Attack roll", key="patk-atk", type="primary", disabled=off):
                do_roll(lambda: say(f"{nice(w)} attack", chars.attack_roll(char_id, w, roll_mode)))
            if a["damage"] != "0":
                kind = f" {a['damage_type']}" if a.get("damage_type") else ""
                if st.button("Damage", key="patk-dmg", disabled=off):
                    do_roll(lambda: say(f"{nice(w)} damage", chars.damage_roll(char_id, w, two_handed=two)) + kind)
                if st.button("Critical hit damage", key="patk-crit", disabled=off):
                    do_roll(lambda: say(f"{nice(w)} critical damage",
                                        chars.damage_roll(char_id, w, crit=True, two_handed=two)) + kind)
    elif path[0] == "spell":
        from dmkit.spells import clean_name, spell
        st.caption("Casting uses a slot when the spell needs one, and rolls whatever the spell rolls.")
        with grid("grid-spells"):
            for s in c.get("spells") or []:
                sp = spell(repo.paths.root, s)
                if not sp:
                    continue
                tag = " (cantrip)" if sp["level"] == 0 else ""
                if st.button(f"{nice(clean_name(s))}{tag}", key=f"rsp-{clean_name(s)}", disabled=off):
                    do_roll(lambda s=s: f"**{nice(clean_name(s))}**  \n" + "  \n".join(chars.cast(char_id, s)))
    elif path[0] == "dice":
        with st.form("dice", clear_on_submit=True):
            expr = st.text_input("Dice", placeholder="2d6+1")
            why = st.text_input("What for (optional)", placeholder="Bonus damage")
            if st.form_submit_button("Roll", disabled=off, use_container_width=True) and expr:
                do_roll(lambda: say(why or expr, session.roll(expr, who=c["name"], reason=why or None)))


# ---------- the other screens ----------
def sheet_screen() -> None:
    c = chars.get(char_id)
    pb = proficiency_bonus(c["level"])
    saves = set((c.get("proficiencies") or {}).get("saves") or [])
    st.markdown(f"Proficiency bonus **{signed(pb)}** · Passive Perception **{passive(c, 'perception')}**")
    rows = ["| Ability | Score | Check | Save |", "|---|---|---|---|"]
    for a in ABILITIES:
        save = check_bonus(c, f"{a} save")[0]
        rows.append(f"| {ABILITY_NAMES[a]} | {c['abilities'][a]} | {signed(modifier(c['abilities'][a]))} "
                    f"| {signed(save)}{' ✓' if a in saves else ''} |")
    st.markdown("\n".join(rows))
    trained = {s.lower() for s in (c.get("proficiencies") or {}).get("skills") or []}
    st.markdown("**Skills**")
    st.markdown("\n".join(f"- {'**' + nice(s) + '**' if s in trained else nice(s)} {signed(check_bonus(c, s)[0])}"
                          f" · {ABILITY_NAMES[SKILLS[s]]}" for s in SKILLS))
    st.caption("Bold skills are the ones you're trained in. ✓ marks trained saves.")
    st.subheader("Hit points")
    h = st.container(horizontal=True, vertical_alignment="bottom", key="hp-self")
    with h:
        amt = int(st.number_input("Amount", min_value=0, value=0, step=1, key="hp-amt", width=120))
        if st.button("Heal", key="hp-heal", disabled=amt == 0):
            chars.adjust_hp(char_id, amt)
            flash("success", f"Healed {amt}.")
            st.rerun()
        if st.button("Set temporary HP", key="hp-temp", disabled=amt == 0):
            chars.set_temp_hp(char_id, amt)
            flash("success", f"{amt} temporary hit points.")
            st.rerun()
    st.caption("Your DM applies damage.")
    import levels_ui
    st.subheader("Level")
    levels_ui.level_up(repo, cid, char_id, "plvl")
    if c.get("backstory"):
        st.subheader("Backstory")
        st.write(c["backstory"])


def gear_screen() -> None:
    import inventory_ui
    rows = chars.attacks(char_id)
    if rows:
        st.subheader("Weapons")
        for a in rows:
            st.markdown(inventory_ui.attack_line(a))
        st.caption("Roll attacks and damage from 🎲 Roll.")
    st.subheader("Gear and coins")
    inventory_ui.inventory(repo, cid, char_id, "pinv")


def spells_screen() -> None:
    import spells_ui
    spells_ui.render(repo, cid, char_id, "psp", open_session)


def features_screen() -> None:
    import levels_ui
    levels_ui.features(repo, cid, char_id, "pfeat")
    st.subheader("Rests")
    levels_ui.rests(repo, cid, char_id, "prest")


@st.fragment(run_every=REFRESH_SECONDS)
def table_screen() -> None:
    if session.current() is None:
        st.caption("No session running.")
        return
    party_names = {chars.get(x)["name"] for x in party}
    rolls = [e for e in session.events() if e["type"] == "roll" and e.get("who") in party_names]
    for e in reversed(rolls[-15:]):
        st.markdown(feed_line(e))
    if not rolls:
        st.caption("No party rolls yet this session.")


if screen == "story":
    live_fight()
    live_newest()
    live_moves()
    live_older()
elif screen == "roll":
    roll_screen()
else:
    st.subheader(MENU[screen].split(" ", 1)[1])
    {"sheet": sheet_screen, "gear": gear_screen, "spells": spells_screen,
     "features": features_screen, "table": table_screen}[screen]()
