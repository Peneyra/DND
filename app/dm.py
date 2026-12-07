"""DM view: run a table session from the browser.

Run from the repo root:  dm app   (or: streamlit run app/dm.py)

Every button calls dmkit, which owns all reads and writes. The app keeps no game
state of its own, so the command line and the app always agree.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(os.environ.get("DM_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dmkit import scenario as scen  # noqa: E402
from dmkit.characters import ABILITIES, SKILLS, Characters, check_bonus, modifier, proficiency_bonus  # noqa: E402
from dmkit.combat import Encounter  # noqa: E402
from dmkit.data import Repo  # noqa: E402
from dmkit.paths import Paths  # noqa: E402
from dmkit.session import Session  # noqa: E402
from dmkit.story import Story, task_paragraphs  # noqa: E402
from dmkit.equipment import nice  # noqa: E402

CONDITIONS = ["blinded", "charmed", "deafened", "frightened", "grappled", "incapacitated", "invisible",
              "paralyzed", "petrified", "poisoned", "prone", "restrained", "stunned", "unconscious"]
NPC_STATUSES = ["alive", "dead", "missing", "imprisoned", "exiled"]

st.set_page_config(page_title="DM view", page_icon="🎲", layout="wide")
repo = Repo(Paths(ROOT))


# ---------- helpers ----------
def flash(kind: str, text: str) -> None:
    st.session_state.setdefault("flash", []).append((kind, text))


def act(fn, *args, ok: str | None = None, **kwargs):
    """Run a dmkit call, report the result or the error, then redraw."""
    try:
        result = fn(*args, **kwargs)
        if ok:
            flash("success", ok.format(result=result) if "{result" in ok else ok)
    except Exception as e:  # dmkit raises readable errors; show them instead of a stack trace
        flash("error", str(e))
        result = None
    st.rerun()
    return result


def show_flash(box) -> None:
    """Successes fade as toasts; errors and warnings stay until the next action."""
    for kind, text in st.session_state.pop("flash", []):
        if kind in ("success", "info"):
            st.toast(text, icon="✅" if kind == "success" else "ℹ️")
        else:
            getattr(box, kind)(text)


def confirm_button(label: str, key: str, question: str, fn, ok: str, where=None, **kw) -> None:
    """A button that asks "are you sure?" inline before doing something that can't be undone."""
    where = where or st
    if st.session_state.get("confirm") != key:
        if where.button(label, key=key, **kw):
            st.session_state["confirm"] = key
            st.rerun()
        return
    where.warning(question)
    a, b = where.columns(2)
    if a.button(f"Yes, {label[0].lower() + label[1:]}", key=f"{key}-yes", type="primary"):
        st.session_state.pop("confirm", None)
        act(fn, ok=ok)
    if b.button("Cancel", key=f"{key}-no"):
        st.session_state.pop("confirm", None)
        st.rerun()


def _wrap_up() -> tuple:
    """The end-of-session fields: story, open threads, and proposed lore changes."""
    ss = st.session_state
    threads = [t for t in (ss.get("wrap-threads") or "").splitlines() if t.strip()]
    lore = [{"kind": ss[f"wrap-k-{i}"], "target": ss.get(f"wrap-t-{i}"), "summary": ss.get(f"wrap-s-{i}") or ""}
            for i in range(3) if ss.get(f"wrap-k-{i}") and ss.get(f"wrap-t-{i}")]
    return (ss.get("wrap-story") or None), threads, lore


def flag_label(flag: str) -> str:
    return flag.replace("_", " ").capitalize()


def local_time(iso: str) -> str:
    from datetime import datetime
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%-I:%M %p") if os.name != "nt" else \
            datetime.fromisoformat(iso).astimezone().strftime("%#I:%M %p")
    except ValueError:
        return iso[11:16]


def check_options() -> list[str]:
    return [a.upper() for a in ABILITIES] + [s.title() for s in SKILLS] + [f"{a.upper()} save" for a in ABILITIES]


# ---------- sidebar: campaign, session, dice ----------
with st.sidebar:
    st.header("Campaign")
    if "pending_campaign" in st.session_state:  # set before the widget exists
        st.session_state["campaign"] = st.session_state.pop("pending_campaign")
    show_chat = st.checkbox("Show chat campaigns", value=False,
                            help="The chat campaign is the one Claude runs in claude.ai")
    show_archived = st.checkbox("Show archived campaigns", value=False)
    campaigns = [c for c in repo.campaign_ids(archived=show_archived)
                 if show_chat or repo.campaign(c).get("mode") != "chat"]
    if not campaigns:
        st.info("No campaigns yet. Create one below.")
    live = repo.live_campaign_ids(campaigns)
    if "campaign" not in st.session_state and live:  # first load: open the game that's running
        st.session_state["campaign"] = live[0]
    cid = st.selectbox("Campaign", campaigns, key="campaign",
                       format_func=lambda c: f"{c} · live" if c in live else c) if campaigns else None

    made = st.session_state.get("campaigns_made", 0)  # a new key closes and clears the box after each create
    with st.expander("New campaign", expanded=not campaigns, key=f"newcamp-{made}"):
        new_id = st.text_input("Name", placeholder="thursday-group", key=f"newcamp-id-{made}",
                               help="Lowercase letters, numbers and dashes")
        new_dm = st.text_input("DM", value="Aevix", key=f"newcamp-dm-{made}")
        if st.button("Create campaign", key=f"newcamp-go-{made}"):
            def _create():
                repo.new_campaign(new_id.strip().lower(), "table", new_dm)
                st.session_state["pending_campaign"] = new_id.strip().lower()
                st.session_state["campaigns_made"] = made + 1
            act(_create, ok=f"Created {new_id}")

    if cid:
        mode_now = repo.campaign(cid).get("dm_mode", "human")
        who_dms = st.segmented_control("Who's running the game", ["You", "Claude"], key=f"dm-mode-{cid}",
                                       default="Claude" if mode_now == "ai" else "You", required=True,
                                       help="Claude runs it through the agent endpoint (dm app --agent). "
                                            "Either way, this view keeps working.")
        if (who_dms == "Claude") != (mode_now == "ai"):
            _c = repo.campaign(cid)
            _c["dm_mode"] = "ai" if who_dms == "Claude" else "human"
            repo.save_campaign(_c)
        with st.expander("Campaign settings"):
            from dmkit import campaigns as _camps
            new_name = st.text_input("Rename to", key=f"ren-{cid}", placeholder=cid)
            if st.button("Rename", key="ren-go", disabled=not new_name.strip()):
                def _ren():
                    n = _camps.rename(repo, cid, new_name)
                    st.session_state["pending_campaign"] = n
                    return n
                act(_ren, ok="Renamed to {result}")
            archived = bool(repo.campaign(cid).get("archived"))
            if st.button("Unarchive" if archived else "Archive (hide from the list)", key="arch-go"):
                act(_camps.archive, repo, cid, not archived, ok="Unarchived" if archived else "Archived")
            confirm_button("Delete campaign", "del-camp",
                           f"Delete '{cid}' with its characters, sessions and logs? This can't be undone.",
                           lambda: (_camps.delete(repo, cid), st.session_state.pop("campaign", None)) and None,
                           f"Deleted {cid}")
        session = Session(repo, cid)
        st.header("Session")
        current = session.current()
        if current:
            started = local_time(session.events(current)[0]["t"])
            st.success(f"**Session {current}** · started {started}")
            st.caption(f"Dice seed {session.seed(current)} (the same seed gives the same rolls)")
            if st.session_state.get("confirm") == "end-session":
                # wrap-up: what happened, open threads, and lore to propose, all written at once
                told = "\n".join(e["text"] for e in Story(repo, cid).entries())
                wrap_story = st.text_area("What happened", value="", key="wrap-story", height=120,
                                          placeholder="A few lines for the session summary",
                                          help="Lines told to the table are listed in the summary too")
                wrap_threads = st.text_area("Open threads (one per line)", key="wrap-threads", height=80)
                npcs_all = repo.npcs()
                for i in range(3):
                    l1, l2 = st.columns(2)
                    kind = l1.selectbox("Lore change", ["", "npc_note", "region_note", "setting_note"], key=f"wrap-k-{i}",
                                        format_func=lambda k: {"": "none", "npc_note": "Note on an NPC",
                                                               "region_note": "Note on a region",
                                                               "setting_note": "Note on the setting"}[k])
                    if kind:
                        tgt_opts = list(npcs_all) if kind == "npc_note" else (
                            [p.stem for p in repo.paths.root.joinpath("world", "regions").glob("*.yaml")] if kind == "region_note"
                            else [p.stem for p in repo.paths.root.joinpath("world", "setting").glob("*.yaml")])
                        l2.selectbox("About", tgt_opts, key=f"wrap-t-{i}",
                                           format_func=lambda t: npcs_all[t]["name"] if t in npcs_all else t)
                        st.text_input("What's now true", key=f"wrap-s-{i}")
                if told:
                    st.caption(f"{len(Story(repo, cid).entries())} story lines will be listed in the summary.")
            confirm_button("End session", "end-session",
                           f"End session {current}? Rolling stops, and the summary and lore delta files are written.",
                           lambda: session.end(*_wrap_up()),
                           "Session closed. Summary and lore delta written in the campaign folder.",
                           type="primary")
        else:
            seed = st.text_input("Seed (optional)", help="Leave blank for a random seed. Same seed, same rolls.")
            if st.button("Start session", type="primary"):
                act(lambda: session.start(seed or None), ok="Session {result} started")

        if os.environ.get("DM_PLAYER_URL"):
            st.header("Players")
            url = os.environ["DM_PLAYER_URL"]
            st.code(url, language=None)
            try:
                import io
                import segno
                buf = io.BytesIO()
                segno.make(url).save(buf, kind="png", scale=5, border=2)
                st.image(buf.getvalue(), caption="Scan with a phone camera", width=160)
            except ImportError:
                pass
            from dmkit.presence import who_is_here
            here = who_is_here(repo, cid)
            if here:
                st.caption("Connected: " + ", ".join(here))
            else:
                st.caption("No player screens connected yet. Players open the link on their phones, on the same "
                           "Wi-Fi. If phones can't reach it, allow Python through Windows Firewall.")

        st.header("Dice")
        with st.form("dice", clear_on_submit=False):
            expr = st.text_input("Roll", value="d20", help="d20+5, 2d6+3, 4d6kh3, 'd20+2 adv'")
            who = st.text_input("Who (optional)")
            why = st.text_input("Why (optional)")
            if st.form_submit_button("Roll"):
                act(lambda: str(session.roll(expr, who or None, why or None)), ok="🎲 {result}")

st.title("DM view")
# Messages go in one container that is always drawn, so the tabs below never move.
# If they moved, Streamlit would treat them as new and snap back to the first tab.
top = st.container()
show_flash(top)
from dmkit.paths import code_changed_since_start
if cid and repo.campaign(cid).get("dm_mode") == "ai":
    top.info("🤖 Claude is running this game through the agent endpoint. Watch here, or step in any time.")
if code_changed_since_start():
    top.info("The code on disk changed since the app started (a git pull?). Restart `dm app` to use it.")
if not cid:
    st.markdown("### Start here\n1. **Name a campaign** in the sidebar under *New campaign* and click Create.\n"
                "2. **Start a session** in the sidebar.\n3. **Share the player link** (or QR code) in the sidebar "
                "so players can build characters on their phones.")
    st.stop()

camp = repo.campaign(cid)
session = Session(repo, cid)
open_session = session.current() is not None
if not open_session:
    top.warning("No session open. Start one in the sidebar to roll, run scenarios, or fight.")

story = Story(repo, cid)
tab_story, tab_scen, tab_combat, tab_party, tab_npcs, tab_log = st.tabs(
    ["Story", "Scenarios", "Combat", "Party", "NPCs", "Log"], key="dm-tab")

@st.fragment(run_every=2)
def player_moves():
    """What the players want to do about the newest post, and where the DM's clock stands."""
    from dmkit import moves as mv
    stt = mv.status(repo, cid)
    if stt.get("prompt") is None:
        return
    with st.container(border=True):
        mins, secs = divmod(stt["elapsed"], 60)
        head = {"act": "✅ Ready for the DM", "wait": "⏳ Waiting", "standby": "💤 Standby"}[stt["decision"]]
        st.markdown(f"**Player moves** · {head} · {stt['reason']} · {mins}:{secs:02d} since the post")
        counts = {}
        for m in stt["moves"]:
            counts[m["text"]] = counts.get(m["text"], 0) + 1
        for o in stt["prompt"]["options"]:
            st.markdown(f"- {o} · **{counts.pop(o, 0)}**")
        for text, n in counts.items():
            st.markdown(f"- *{text}* (typed) · **{n}**")
        for m in stt["moves"]:
            st.caption(f"{m['name']} {'committed' if m['commit'] else 'suggested'}: {m['text']}"
                       + (f" (commit undone by {m['undone_by']})" if m.get("undone_by") else ""))
        if stt["waiting_on"]:
            names = [Characters(repo, cid).get(c)["name"] for c in stt["waiting_on"]]
            st.caption("No move yet: " + ", ".join(names))
        for c, r in stt["rolled"].items():
            st.caption(f"🎲 {Characters(repo, cid).get(c)['name']} rolled **{r['total']}** ({r['reason']})")


# ---------- story: what the players see ----------
with tab_story:
    st.caption("Everything posted here shows up at the top of every player's screen within a few seconds. "
               "Push a task's text word for word from Read task on the Scenarios tab, or write your own.")
    if open_session:
        player_moves()
    with st.form("tell", clear_on_submit=True):
        told = st.text_area("Tell the table", placeholder="The lamps gutter as the door swings open...")
        opts = st.text_area("Suggested actions (optional, one per line)", height=80,
                            placeholder="Order the stew\nFollow the fiddler",
                            help="Players see these as choices, plus a box to type their own")
        if st.form_submit_button("📣 Post to players", type="primary", disabled=not open_session):
            act(story.post, told, options=opts.splitlines(), ok="Posted to players")
    posted = story.entries()
    if posted:
        st.markdown("**Players see** (newest first)")
    for e in reversed(posted):
        s1, s2 = st.columns([8, 1])
        s1.markdown(f"`{local_time(e['t'])}` {e['text']}")
        confirm_button("Retract", f"retract-{e['id']}", "Take this off every player's screen?",
                       lambda i=e["id"]: story.retract(i), "Retracted. Players no longer see it.", where=s2)
    if open_session and not posted:
        st.info("Nothing told yet this session.")

# ---------- scenarios ----------
with tab_scen:
    progress = camp.get("scenarios") or {}
    import re as _re
    for sid, sc in repo.scenarios().items():
        status = (progress.get(str(sid)) or {}).get("status", "not_started")
        if status == "not_started":  # one line with the button in view, nothing to open first
            n1, n2 = st.columns([4, 1], vertical_alignment="center")
            n1.markdown(f"**Scenario {sid}: {sc['title']}** · not started")
            if n2.button("Start scenario", key=f"start-{sid}", disabled=not open_session):
                act(scen.start_scenario, repo, cid, sid, ok=f"Scenario {sid} active")
            continue
        with st.expander(f"Scenario {sid}: {sc['title']} · {status.replace('_', ' ')}", expanded=status == "active"):
            if sc.get("background"):
                bg = sc["background"]
                bg = " ".join(bg) if isinstance(bg, list) else str(bg)
                bg = _re.sub(r"\s*\(see [\w/.\-]+\.ya?ml\)", "", bg)  # repo paths mean nothing at the table
                sentences = _re.split(r"(?<=[.!?]) (?=[A-Z])", bg)
                for i in range(0, len(sentences), 3):
                    st.caption(" ".join(sentences[i:i + 3]))
            tasks = {t["taskId"]: t for t in sc["tasks"]}
            for v in scen.task_views(repo, cid, sid):
                t = tasks[v.task]
                icon = {"complete": "✅", "ready": "🟢", "blocked": "🔒", "needs_dm_check": "❔"}[v.status]
                st.markdown(f"**{icon} Task {v.task}** · {v.status.replace('_', ' ')}")
                if v.status == "blocked":
                    st.caption("Waiting on: " + ", ".join(flag_label(m) for m in v.missing),
                               help="Flags: " + ", ".join(v.missing))
                if v.conditions and v.status != "complete":
                    st.caption(f"Trigger: {v.conditions}")
                # a toggle, not a popover: a popover stayed open after a push and covered the other tabs
                if st.toggle("Read task", key=f"read-{sid}-{v.task}"):
                    ci = t.get("completionInstructions") or {}
                    for part, heading in (("read_aloud", "Read aloud (written for players)"), ("events", "Events (DM notes)"),
                                          ("results", "Results")):
                        paras = task_paragraphs(t, part)
                        if not paras:
                            continue
                        h1, h2 = st.columns([3, 2])
                        h1.markdown(f"**{heading}**")
                        if h2.button(f"📣 Push all {part}", key=f"pushall-{sid}-{v.task}-{part}",
                                     disabled=not open_session):
                            act(story.post_task, sid, v.task, part,
                                ok=f"Pushed task {v.task} {part} to players")
                        if part == "results" and ci.get("requiredConditions"):
                            st.markdown(f"**Done when:** {ci.get('requiredConditions')}")
                        for i, para in enumerate(paras):
                            p1, p2 = st.columns([6, 1])
                            p1.write(para)
                            if p2.button("📣", key=f"push-{sid}-{v.task}-{part}-{i}", disabled=not open_session,
                                         help="Push this paragraph to players, word for word"):
                                act(story.post_task, sid, v.task, part, i, ok="Pushed to players")
                if v.status in ("ready", "needs_dm_check") and status == "active":
                    sets = ", ".join(flag_label(f) for f in t.get("sets") or [])
                    confirm_button(f"Complete task {v.task}", f"done-{sid}-{v.task}",
                                   f"Mark task {v.task} complete?" + (f" This sets: {sets}." if sets else ""),
                                   lambda sid=sid, tk=v.task: scen.complete_task(repo, cid, sid, tk),
                                   f"Task {v.task} complete" + (f". Set: {sets}" if sets else ""), disabled=not open_session)
            for f in sc.get("dm_flags", []):
                have = f["flag"] in (camp.get("flags") or [])
                st.markdown(f"**DM flag:** {flag_label(f['flag'])} {'✅' if have else ''}", help=f["flag"])
                st.caption(f["when"])
                if not have and st.button(f"Set: {flag_label(f['flag'])}", key=f"dmflag-{sid}-{f['flag']}", disabled=not open_session):
                    act(scen.set_flag, repo, cid, f["flag"], ok=f"Set {f['flag']}")

    st.subheader("Flags")
    flags = camp.get("flags") or []
    st.write(", ".join(flag_label(f) for f in flags) or "None set")
    c1, c2 = st.columns([3, 1])
    new_flag = c1.text_input("Flag", key="newflag", label_visibility="collapsed", placeholder="flag_name")
    if c2.button("Set flag", disabled=not open_session or not new_flag):
        act(scen.set_flag, repo, cid, new_flag.strip(), ok=f"Set {new_flag}")
    if flags:
        c3, c4 = st.columns([3, 1])
        drop = c3.selectbox("Clear flag", flags, label_visibility="collapsed", format_func=flag_label)
        if c4.button("Clear", disabled=not open_session):
            act(scen.set_flag, repo, cid, drop, False, ok=f"Cleared {drop}")

# ---------- combat ----------
with tab_combat:
    from dmkit.combat import creatures
    enc = Encounter(repo, cid)
    chars_all = Characters(repo, cid)
    if not enc.active():
        name = st.text_input("Encounter name", placeholder="Warehouse ambush")
        if st.button("Start encounter", type="primary", disabled=not open_session):
            act(enc.start, name or None, ok="Encounter {result} started")
    else:
        stt = enc.state()
        combatants = stt["combatants"]
        by_key = {c["key"]: c for c in combatants}
        name_of = lambda k: by_key[k]["name"] if k in by_key else k  # noqa: E731
        current = combatants[stt["turn"]] if stt["round"] > 0 and combatants else None

        # whose turn, big, with the two buttons that move the fight along
        b1, b2, b3 = st.columns([3, 1, 1], vertical_alignment="center")
        if current:
            b1.markdown(f"### Round {stt['round']} · {current['name']}'s turn")
        else:
            b1.markdown(f"### {stt['name']} · add combatants, then press Next turn")
        if b2.button("Next turn ▶", type="primary", disabled=not combatants, use_container_width=True):
            def _next():
                t = enc.next_turn()
                msg = f"Round {t['round']}: {t['combatant']['name']}'s turn"
                if t["expired"]:
                    msg += f" ({', '.join(t['expired'])} ended)"
                if t["combatant"]["kind"] == "pc" and enc.hp_of(t["combatant"])["current"] == 0:
                    msg += ". At 0 HP: roll a death save"
                return msg
            act(_next, ok="{result}")
        with b3:
            def _end():
                path, downed = enc.end()
                for nid in downed:
                    flash("warning", f"{nid} is down. If they died, set them to dead on the NPCs tab.")
                return path
            confirm_button("End encounter", "end-enc", "End this fight? It moves to the encounter archive.",
                           _end, "Encounter saved to {result}")

        rows = []
        for i, c in enumerate(combatants):
            hp = enc.hp_of(c)
            ds = chars_all.get(c["ref"]).get("death_saves") if c["kind"] == "pc" else None
            rows.append({
                "": "▶" if current is not None and i == stt["turn"] else "",
                "Init": c["init"], "Name": c["name"],
                "HP": f"{hp['current']}/{hp['max']}" + (f" +{hp['temp']}" if hp.get("temp") else ""),
                "AC": c["ac"], "Status": c.get("status", "up") + (f" (saves {ds['success']}✓ {ds['fail']}✗)" if ds else ""),
                "Players see": "name" if c.get("revealed", c["kind"] != "npc") else "hidden",
                "Conditions": ", ".join(x["name"] + (f" ({x['rounds']})" if x.get("rounds") else "")
                                        for x in c["conditions"]),
            })
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True)
        keys = [c["key"] for c in combatants]
        col_a, col_b = st.columns(2)

        # ---- one attack card, following the turn ----
        with col_a, st.container(border=True):
            st.markdown("**Attack**")
            if keys:
                who_default = keys.index(current["key"]) if current else 0
                attacker = st.selectbox("Attacker", keys, index=who_default, format_func=name_of,
                                        key=f"atk-who-{stt['round']}-{stt['turn']}")
                a_c = by_key[attacker]
                foes = [k for k in keys if (by_key[k]["kind"] == "pc") != (a_c["kind"] == "pc")
                        and by_key[k].get("status", "up") == "up"] or [k for k in keys if k != attacker] or keys
                target = st.selectbox("Target", keys, index=keys.index(foes[0]), format_func=name_of,
                                      key=f"atk-tgt-{attacker}")
                options = enc.attacks_of(a_c)
                labels = [f"{o['name']} ({o['bonus']:+d}, {o['damage']} {o.get('type', '')})".replace(" )", ")")
                          for o in options] + ["Something else (type the numbers)"]
                pick = st.selectbox("With", range(len(labels)), format_func=labels.__getitem__, key=f"atk-with-{attacker}")
                chosen = options[pick] if pick < len(options) else None
                if chosen is None:
                    m1, m2 = st.columns(2)
                    bonus = int(m1.number_input("Attack bonus", value=5, step=1, key="atk-bonus"))
                    dmg = m2.text_input("Damage", value="1d6+3", key="atk-dmg")
                else:
                    bonus, dmg = chosen["bonus"], chosen["damage"]
                    if chosen.get("notes"):
                        st.caption(chosen["notes"])
                two = st.checkbox("Two hands", key=f"atk-two-{attacker}",
                                  disabled=not (chosen and chosen.get("two_handed")),
                                  help="Versatile weapons hit harder held in two hands")
                if two and chosen and chosen.get("two_handed"):
                    dmg = chosen["two_handed"]
                mode = st.radio("Roll", ["normal", "advantage", "disadvantage"], horizontal=True, key="atk-mode")
                if st.button("Roll the attack", type="primary", key="atk-go"):
                    def _attack():
                        if a_c["kind"] == "pc" and chosen and chosen.get("weapon"):
                            chars_all.spend_ammo(a_c["ref"], chosen["weapon"])
                        r = enc.attack(attacker, target, int(bonus), dmg, {"advantage": "adv", "disadvantage": "dis"}.get(mode))
                        head = f"{a_c['name']}{' (' + chosen['name'] + ')' if chosen else ''} → {name_of(target)}: {r['roll']} vs AC {r['ac']}: "
                        if r["crit"]:
                            return head + f"CRITICAL HIT for {r['damage']} ({r['damage_roll']})"
                        if r["hit"]:
                            return head + f"hit for {r['damage']} ({r['damage_roll']})"
                        return head + ("natural 1, miss" if r["natural"] == 1 else "miss")
                    act(_attack, ok="{result}")
            else:
                st.caption("Add combatants first.")

        # ---- the selected combatant: HP, conditions, status, name ----
        with col_a, st.container(border=True):
            st.markdown("**Change a combatant**")
            if keys:
                who = st.selectbox("Combatant", keys, index=keys.index(current["key"]) if current else 0,
                                   format_func=name_of, key=f"chg-who-{stt['round']}-{stt['turn']}")
                c = by_key[who]
                h1, h2, h3 = st.columns([2, 1, 1], vertical_alignment="bottom")
                amount = int(h1.number_input("Amount", min_value=0, value=0, step=1, key=f"chg-amt-{who}"))
                if h2.button("Damage", key=f"chg-dmg-{who}", disabled=amount == 0, use_container_width=True):
                    act(enc.apply, who, -amount, ok=f"{c['name']} takes {amount}")
                if h3.button("Heal", key=f"chg-heal-{who}", disabled=amount == 0, use_container_width=True):
                    act(enc.apply, who, amount, ok=f"{c['name']} heals {amount}")
                have = [x["name"] for x in c["conditions"]]
                want = st.multiselect("Conditions", CONDITIONS, default=have, key=f"chg-cond-{who}-{','.join(have)}")
                rounds = st.number_input("New conditions last (rounds, 0 = until cleared)", min_value=0, value=0,
                                         step=1, key=f"chg-rounds-{who}")
                if set(want) != set(have) and st.button("Save conditions", key=f"chg-condgo-{who}"):
                    def _conds():
                        for x in set(want) - set(have):
                            enc.condition(who, x, int(rounds) or None)
                        for x in set(have) - set(want):
                            enc.condition(who, x, clear=True)
                    act(_conds, ok=f"{c['name']}: conditions updated")
                s1, s2 = st.columns([3, 2], vertical_alignment="bottom")
                status_now = c.get("status", "up")
                new_status = s1.radio("Status", ["up", "down", "dead", "fled"], horizontal=True,
                                      index=["up", "down", "dead", "fled"].index(status_now), key=f"chg-status-{who}-{status_now}")
                if new_status != status_now:
                    act(enc.set_status, who, new_status, ok=f"{c['name']}: {new_status}")
                if c["kind"] == "npc":
                    shown = c.get("revealed", False)
                    if s2.toggle("Players see the name", value=shown, key=f"chg-reveal-{who}-{shown}") != shown:
                        act(enc.reveal, who, not shown, ok=f"Players {'now see' if not shown else 'no longer see'} {c['name']}")
                if c["kind"] == "pc" and enc.hp_of(c)["current"] == 0:
                    if st.button("Roll a death save", key=f"chg-ds-{who}"):
                        act(lambda: "{}: {}".format(*chars_all.death_save(c["ref"])), ok="🎲 Death save {result}")

        # ---- adding, with only the fields that apply ----
        with col_b, st.container(border=True):
            st.markdown("**Add to the fight**")
            party_ids = [p for p in (camp.get("party") or []) if p in chars_all.ids()]
            missing = [p for p in party_ids if not any(x["kind"] == "pc" and x["ref"] == p for x in combatants)]
            if missing and st.button(f"Add the whole party ({len(missing)})", type="primary", key="add-party"):
                act(lambda: ", ".join(f"{x['name']} {x['init']}" for x in enc.add_party()), ok="Initiative: {result}")
            kind = st.radio("Kind", ["Creature", "Party member", "Canon NPC", "Scenario template", "Custom"],
                            horizontal=True, key="add-kind")
            init_in = st.number_input("Initiative (0 = roll it)", min_value=0, value=0, step=1, key="add-init")
            init_v = int(init_in) or None
            if kind == "Creature":
                cre = creatures(repo)
                ck = st.selectbox("Creature", list(cre), key="add-cre",
                                  format_func=lambda k: f"{cre[k]['name']} · AC {cre[k]['ac']} · HP {cre[k]['hp']}")
                cnt = int(st.number_input("How many", min_value=1, value=1, step=1, key="add-cre-n"))
                if st.button("Add", key="add-go-cre"):
                    act(lambda: ", ".join(f"{x['name']} ({x['init']})" for x in enc.add_creature(ck, cnt, init_v)), ok="Added {result}")
            elif kind == "Party member":
                pick_pc = st.selectbox("Party member", missing or ["(everyone is in)"], key="add-pc",
                                       format_func=lambda p: chars_all.get(p)["name"] if p in party_ids else p)
                if st.button("Add", key="add-go-pc", disabled=not missing):
                    act(lambda: f"{enc.add_pc(pick_pc, init_v)['name']}", ok="Added {result}")
            elif kind == "Canon NPC":
                npcs = repo.npcs()
                pick_npc = st.selectbox("Canon NPC", list(npcs), key="add-npc", format_func=lambda n: npcs[n]["name"])
                n1, n2 = st.columns(2)
                hp_v = int(n1.number_input("HP (0 = estimate)", min_value=0, value=0, step=1, key="add-npc-hp")) or None
                ac_v = int(n2.number_input("AC (0 = estimate)", min_value=0, value=0, step=1, key="add-npc-ac")) or None
                st.caption("Players see \"Unknown …\" until you reveal the name.")
                if st.button("Add", key="add-go-npc"):
                    act(lambda: enc.add_npc(pick_npc, init_v, hp_v, ac_v)["name"], ok="Added {result}")
            elif kind == "Scenario template":
                tpls = {f"{sid}:{k}": f"{(v.get('genericNPC') or v).get('name', k)} (scenario {sid})"
                        for sid, sc in repo.scenarios().items() for k, v in (sc.get("npc_templates") or {}).items()}
                pick_tpl = st.selectbox("Template", list(tpls), key="add-tpl", format_func=tpls.get) if tpls else None
                cnt = int(st.number_input("How many", min_value=1, value=1, step=1, key="add-tpl-n"))
                if st.button("Add", key="add-go-tpl", disabled=not tpls):
                    sid, _, tk = pick_tpl.partition(":")
                    act(lambda: ", ".join(x["name"] for x in enc.add_template(int(sid), tk, cnt, init_v)), ok="Added {result}")
            else:
                cname = st.text_input("Name", placeholder="Wolf", key="add-cname")
                c1, c2, c3, c4 = st.columns(4)
                hp_c = int(c1.number_input("HP", min_value=1, value=10, step=1, key="add-chp"))
                ac_c = int(c2.number_input("AC", min_value=1, value=12, step=1, key="add-cac"))
                dex_c = int(c3.number_input("DEX", min_value=1, value=10, step=1, key="add-cdex"))
                cnt = int(c4.number_input("How many", min_value=1, value=1, step=1, key="add-cn"))
                a1, a2, a3 = st.columns(3)
                aname = a1.text_input("Attack", placeholder="Claws", key="add-catk")
                abon = int(a2.number_input("To hit", value=3, step=1, key="add-cbon"))
                admg = a3.text_input("Damage", value="1d6+1", key="add-cdmg")
                if st.button("Add", key="add-go-custom"):
                    def _custom():
                        if not cname.strip():
                            raise ValueError("Custom combatants need a name")
                        added = enc.add_group(cname.strip(), cnt, dex_c, hp_c, ac_c, "custom", None, init_v)
                        if aname.strip():
                            s2 = enc.state()
                            for x in s2["combatants"]:
                                if x["key"] in {a["key"] for a in added}:
                                    x["attacks"] = [{"name": aname.strip(), "bonus": abon, "damage": admg, "type": ""}]
                            enc._save(s2)
                        return ", ".join(f"{a['name']} ({a['init']})" for a in added)
                    act(_custom, ok="Added {result}")

# ---------- party ----------
with tab_party:
    from dmkit import campaigns as _camps, levelling as _lv
    from dmkit.characters import passive
    chars = Characters(repo, cid)
    in_party = [p for p in (camp.get("party") or []) if p in chars.ids()]
    retired = [p for p in chars.ids() if p not in in_party]
    if in_party:
        # the whole party at a glance
        rows = []
        for p in in_party:
            c = chars.get(p)
            rows.append({"Name": c["name"], "Player": c["player"], "Class": f"{nice(c['class'])} {c['level']}",
                         "HP": f"{c['hp']['current']}/{c['hp']['max']}" + (f" +{c['hp']['temp']}" if c["hp"].get("temp") else ""),
                         "AC": c["ac"], "Passive Perception": passive(c, "perception"),
                         "Passive Insight": passive(c, "insight"), "Passive Investigation": passive(c, "investigation"),
                         "Conditions": ", ".join(c.get("conditions") or []), "XP": c.get("xp", 0)})
        st.dataframe(rows, hide_index=True, use_container_width=True)
        g1, g2 = st.columns(2)
        if g1.button("Long rest for the whole party", key="party-long-rest"):
            act(lambda: [_lv.long_rest(chars, x) for x in in_party] and "done", ok="The party takes a long rest")
        with g2.popover("Award XP or loot"):
            ax = int(st.number_input("XP for the party (split evenly)", min_value=0, value=0, step=50, key="aw-xp"))
            acol = st.columns(3)
            agp = int(acol[0].number_input("gp", min_value=0, value=0, step=1, key="aw-gp"))
            asp = int(acol[1].number_input("sp", min_value=0, value=0, step=1, key="aw-sp"))
            acp = int(acol[2].number_input("cp", min_value=0, value=0, step=1, key="aw-cp"))
            if st.button("Award to the party", key="aw-go", disabled=not (ax or agp or asp or acp)):
                def _award():
                    r = _camps.award(repo, cid, ax, {"gp": agp, "sp": asp, "cp": acp})
                    left = f" ({r['xp_left']} XP left over)" if r["xp_left"] else ""
                    return f"{r['xp_each']} XP each{left}"
                act(_award, ok="Awarded {result}")
            st.caption("To give an item to one character, use their Inventory and money.")
    for char_id in in_party:
        c = chars.get(char_id)
        hp = c["hp"]
        with st.expander(f"{c['name']} · {nice(c['race'])} {nice(c['class'])} {c['level']} · HP {hp['current']}/{hp['max']} · "
                         f"AC {c['ac']} · played by {c['player']}"):
            m1, m2, m3 = st.columns(3)
            m1.metric("HP", f"{hp['current']}/{hp['max']}", delta=f"+{hp['temp']} temp" if hp.get("temp") else None)
            m2.metric("AC", c["ac"])
            m3.metric("Proficiency", f"+{proficiency_bonus(c['level'])}")
            st.caption("   ".join(f"{k.upper()} {v} ({modifier(v):+d})" for k, v in c["abilities"].items()))
            p1, p2, p3, p4 = st.columns([3, 2, 1, 1])
            what = p1.selectbox("Check", check_options(), key=f"chk-{char_id}")
            p1.caption(f"Bonus {check_bonus(c, what.lower())[0]:+d}")
            mode = p2.radio("Mode", ["normal", "adv", "dis"], horizontal=True, key=f"mode-{char_id}")
            if p3.button("Roll", key=f"roll-{char_id}", disabled=not open_session):
                def _check(char_id=char_id, what=what, mode=mode):
                    r, label = chars.check(char_id, what.lower(), None if mode == "normal" else mode)
                    return f"{label}: {r}"
                act(_check, ok="🎲 {result}")
            amt = p4.number_input("HP ±", value=0, step=1, key=f"hpd-{char_id}")
            if p4.button("Apply", key=f"hpa-{char_id}", disabled=amt == 0):
                act(chars.adjust_hp, char_id, int(amt), ok=f"{c['name']} HP {'+' if amt > 0 else ''}{int(amt)}")
            import inventory_ui
            for a in chars.attacks(char_id):
                st.caption(inventory_ui.attack_line(a))
            if c.get("spells"):
                import spells_ui
                spells_ui.render(repo, cid, char_id, f"dsp-{char_id}", open_session, compact=True)
            if st.toggle("Features, rests and level up", key=f"lvlt-{char_id}"):
                import levels_ui
                levels_ui.features(repo, cid, char_id, f"dfeat-{char_id}")
                levels_ui.rests(repo, cid, char_id, f"drest-{char_id}")
                levels_ui.level_up(repo, cid, char_id, f"dlvl-{char_id}")
            if st.toggle("Inventory and money", key=f"invt-{char_id}"):
                inventory_ui.inventory(repo, cid, char_id, f"dinv-{char_id}")
                if st.button("Recalculate AC from armor carried", key=f"ac-{char_id}"):
                    act(chars.recalc_ac, char_id, ok=f"{c['name']} AC is now {{result}}")
            if st.toggle("Edit, retire, copy or delete", key=f"hk-{char_id}"):
                e1, e2 = st.columns(2)
                nn = e1.text_input("Name", value=c["name"], key=f"hk-name-{char_id}")
                npl = e2.text_input("Player", value=c["player"], key=f"hk-player-{char_id}")
                bs = st.text_area("Backstory", value=c.get("backstory", ""), key=f"hk-bs-{char_id}")
                if st.button("Save", key=f"hk-save-{char_id}"):
                    act(chars.edit, char_id, nn, npl, bs, ok="Saved")
                others = [x for x in repo.campaign_ids() if x != cid and repo.campaign(x).get("mode") != "chat"] + \
                    [x for x in repo.campaign_ids() if repo.campaign(x).get("mode") == "chat" and x != cid]
                if others:
                    k1, k2 = st.columns([2, 1], vertical_alignment="bottom")
                    dst = k1.selectbox("Copy to campaign", others, key=f"hk-dst-{char_id}")
                    if k2.button("Copy", key=f"hk-copy-{char_id}"):
                        act(_camps.copy_character, repo, cid, char_id, dst, ok=f"Copied {c['name']} to {dst}")
                h1, h2 = st.columns(2)
                with h1:
                    confirm_button("Retire from the party", f"hk-retire-{char_id}",
                                   f"Take {c['name']} out of the party? The sheet is kept and can come back.",
                                   lambda i=char_id: chars.retire(i), f"{c['name']} retired")
                with h2:
                    confirm_button("Delete character", f"hk-del-{char_id}",
                                   f"Delete {c['name']}'s sheet for good?", lambda i=char_id: chars.delete(i),
                                   f"Deleted {c['name']}")
    if retired:
        st.caption("Retired: " + ", ".join(chars.get(r)["name"] for r in retired))
        back = st.selectbox("Bring back", retired, key="unretire", format_func=lambda r: chars.get(r)["name"])
        if st.button("Back into the party", key="unretire-go"):
            act(chars.retire, back, False, ok="Back in the party")
    st.markdown("**Add a character**")
    rules_now = camp.get("rules") or {}
    from dmkit.builder import DEFAULT_METHOD, METHODS
    methods = list(METHODS)
    cur_m = rules_now.get("ability_method", DEFAULT_METHOD)
    new_m = st.selectbox("Ability score method for this campaign", methods, index=methods.index(cur_m),
                         format_func=lambda m: f"{m}: {METHODS[m]}", key="ability-method")
    if new_m != cur_m:
        def _set_method():
            c = repo.campaign(cid)
            c.setdefault("rules", {})["ability_method"] = new_m
            repo.save_campaign(c)
        act(_set_method, ok=f"Ability scores now use {new_m}")
    t_build, t_quick = st.tabs(["Build from the Player's Handbook", "Quick add"])
    with t_build:
        import builder_ui
        builder_ui.render(repo, cid, key="dmbuild")
    with t_quick:
        with st.form("newchar"):
            a1, a2 = st.columns(2)
            nid = a1.text_input("ID", placeholder="brandon")
            nname = a2.text_input("Name")
            nplayer = a1.text_input("Player")
            ncls = a2.text_input("Class")
            nrace = a1.text_input("Race")
            nlevel = a2.number_input("Level", min_value=1, max_value=20, value=1)
            scores = st.columns(6)
            vals = {ab: scores[i].number_input(ab.upper(), min_value=1, max_value=30, value=10, key=f"ab-{ab}")
                    for i, ab in enumerate(ABILITIES)}
            b1, b2 = st.columns(2)
            nhp = b1.number_input("Max HP", min_value=1, value=8)
            nac = b2.number_input("AC", min_value=0, value=10)
            if st.form_submit_button("Create"):
                act(chars.new, nid, nname, nplayer, ncls, nrace, vals, int(nhp), int(nac), int(nlevel),
                    ok=f"Created {nname}")

# ---------- NPCs ----------
with tab_npcs:
    st.caption("Status here is this campaign's outcome only. Canon never changes from play.")
    statuses = camp.get("npc_status") or {}
    npcs = repo.npcs()
    # "met": the NPC has a status here, has been in a fight, or has been named in the story
    met = set(statuses)
    enc_dir = repo.paths.campaign(cid) / "encounters"
    from dmkit.data import load_yaml as _ly
    for f in list(enc_dir.glob("*.yaml")) + ([repo.paths.campaign(cid) / "encounter.yaml"]
                                            if (repo.paths.campaign(cid) / "encounter.yaml").exists() else []):
        met |= {c.get("ref") for c in (_ly(f).get("combatants") or []) if c.get("kind") == "npc"}
    told = " ".join(e["text"] for e in story.entries()).lower()
    met |= {nid for nid, n in npcs.items() if n["name"].split("'")[0].split()[0].lower() in told}
    show_all = st.toggle("Show all NPCs, including ones the party hasn't met", key="npc-all")
    shown = [n for n in npcs if show_all or n in met]
    if not shown:
        st.info("The party hasn't met any canon NPCs yet in this campaign. Switch on \"Show all\" to browse them.")
    for nid in shown:
        npc = npcs[nid]
        cur = (statuses.get(nid) or {}).get("status", "alive")
        with st.expander(f"{npc['name']} · {npc.get('race', '')} {npc.get('classtype', '')} · {npc.get('background', '')}"
                         + ("" if cur == "alive" else f" · {cur}")):
            n2, n3 = st.columns([3, 1], vertical_alignment="bottom")
            new = n2.selectbox("Status in this campaign", NPC_STATUSES, index=NPC_STATUSES.index(cur), key=f"npc-{nid}")
            if n3.button("Save", key=f"npcsave-{nid}", disabled=new == cur or not open_session):
                act(scen.set_npc_status, repo, cid, nid, new, ok=f"{npc['name']}: {new}")
            if npc.get("aliases"):
                st.caption("Also called: " + ", ".join(map(str, npc["aliases"])))
            for label, key_ in (("Appearance", "appearance"), ("Backstory", "backstory"), ("Daily routine", "dailyRoutine")):
                v = npc.get(key_)
                if v:
                    st.markdown(f"**{label}**")
                    if isinstance(v, dict):
                        st.markdown("\n".join(f"- **{k}:** {x}" for k, x in v.items()))
                    elif isinstance(v, list):
                        st.markdown("\n".join(f"- {x}" for x in v))
                    else:
                        st.write(v)
            rels = npc.get("relationships") or []
            if rels:
                st.markdown("**Relationships**")
                st.markdown("\n".join(f"- {npcs.get(r.get('with'), {}).get('name', r.get('with'))}: {r.get('bond', '')}"
                                      for r in rels if isinstance(r, dict)))
            stats = npc.get("stats") or {}
            if stats:
                st.caption("   ".join(f"{k.upper()} {v}" for k, v in stats.items() if not isinstance(v, (dict, list))))
            for note in npc.get("canon_notes") or []:
                st.caption("Canon: " + (note.get("fact", "") if isinstance(note, dict) else str(note)))

# ---------- log ----------
with tab_log:
    if open_session:
        with st.form("log", clear_on_submit=True):
            text = st.text_input("Ruling or note")
            l1, l2 = st.columns(2)
            if l1.form_submit_button("Log ruling") and text:
                act(session.log, {"type": "ruling", "text": text}, ok="Ruling logged")
            if l2.form_submit_button("Log note") and text:
                act(session.log, {"type": "note", "text": text}, ok="Note logged")
        from dmkit.session import describe
        events = session.events()
        for e in reversed(events[-60:]):
            st.markdown(f"`{local_time(e['t'])}` {describe(e)}")
    else:
        st.info("Start a session to see its log.")
