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
    for kind, text in st.session_state.pop("flash", []):
        getattr(box, kind)(text)


def check_options() -> list[str]:
    return [a.upper() for a in ABILITIES] + [s.title() for s in SKILLS] + [f"{a.upper()} save" for a in ABILITIES]


# ---------- sidebar: campaign, session, dice ----------
with st.sidebar:
    st.header("Campaign")
    if "pending_campaign" in st.session_state:  # set before the widget exists
        st.session_state["campaign"] = st.session_state.pop("pending_campaign")
    show_chat = st.checkbox("Show chat campaigns", value=False,
                            help="The chat campaign is the one Claude runs in claude.ai")
    campaigns = [c for c in repo.campaign_ids() if show_chat or repo.campaign(c).get("mode") != "chat"]
    if not campaigns:
        st.info("No campaigns yet. Create one below.")
    live = repo.live_campaign_ids(campaigns)
    if "campaign" not in st.session_state and live:  # first load: open the game that's running
        st.session_state["campaign"] = live[0]
    cid = st.selectbox("Campaign", campaigns, key="campaign",
                       format_func=lambda c: f"{c} · live" if c in live else c) if campaigns else None

    with st.expander("New campaign"):
        new_id = st.text_input("ID", placeholder="thursday-group")
        new_dm = st.text_input("DM", value="Aevix")
        if st.button("Create campaign"):
            def _create():
                repo.new_campaign(new_id, "table", new_dm)
                st.session_state["pending_campaign"] = new_id
            act(_create, ok=f"Created {new_id}")

    if cid:
        session = Session(repo, cid)
        st.header("Session")
        current = session.current()
        if current:
            st.success(f"Session {current} open · seed `{session.seed(current)}`")
            if st.button("End session", type="primary"):
                act(lambda: session.end(), ok="Session closed. Summary and lore delta written in the campaign folder.")
        else:
            seed = st.text_input("Seed (optional)", help="Leave blank for a random seed. Same seed, same rolls.")
            if st.button("Start session", type="primary"):
                act(lambda: session.start(seed or None), ok="Session {result} started")

        if os.environ.get("DM_PLAYER_URL"):
            st.header("Players")
            st.code(os.environ["DM_PLAYER_URL"], language=None)
            st.caption("Players open this on their phones, on the same Wi-Fi.")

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
if not cid:
    st.stop()

camp = repo.campaign(cid)
session = Session(repo, cid)
open_session = session.current() is not None
if not open_session:
    top.warning("No session open. Start one in the sidebar to roll, run scenarios, or fight.")

story = Story(repo, cid)
tab_story, tab_scen, tab_combat, tab_party, tab_npcs, tab_log = st.tabs(
    ["Story", "Scenarios", "Combat", "Party", "NPCs", "Log"])

# ---------- story: what the players see ----------
with tab_story:
    st.caption("Everything posted here shows up at the top of every player's screen within a few seconds. "
               "Push a task's text word for word from Read task on the Scenarios tab, or write your own.")
    with st.form("tell", clear_on_submit=True):
        told = st.text_area("Tell the table", placeholder="The lamps gutter as the door swings open...")
        if st.form_submit_button("📣 Post to players", type="primary", disabled=not open_session):
            act(story.post, told, ok="Posted to players")
    posted = story.entries()
    if posted:
        st.markdown("**Players see** (newest first)")
    for e in reversed(posted):
        s1, s2 = st.columns([8, 1])
        s1.markdown(f"`{e['t'][11:19]}` {e['text']}")
        if s2.button("Retract", key=f"retract-{e['id']}"):
            act(story.retract, e["id"], ok="Retracted. Players no longer see it.")
    if open_session and not posted:
        st.info("Nothing told yet this session.")

# ---------- scenarios ----------
with tab_scen:
    progress = camp.get("scenarios") or {}
    for sid, sc in repo.scenarios().items():
        status = (progress.get(str(sid)) or {}).get("status", "not_started")
        with st.expander(f"Scenario {sid}: {sc['title']} · {status.replace('_', ' ')}", expanded=status == "active"):
            if sc.get("background"):
                bg = sc["background"]
                st.caption(" ".join(bg) if isinstance(bg, list) else bg)
            if status == "not_started":
                if st.button("Start scenario", key=f"start-{sid}", disabled=not open_session):
                    act(scen.start_scenario, repo, cid, sid, ok=f"Scenario {sid} active")
                continue
            tasks = {t["taskId"]: t for t in sc["tasks"]}
            for v in scen.task_views(repo, cid, sid):
                t = tasks[v.task]
                icon = {"complete": "✅", "ready": "🟢", "blocked": "🔒", "needs_dm_check": "❔"}[v.status]
                st.markdown(f"**{icon} Task {v.task}** · {v.status.replace('_', ' ')}")
                if v.status == "blocked":
                    st.caption("Waiting on: " + ", ".join(f"`{m}`" for m in v.missing))
                if v.conditions and v.status != "complete":
                    st.caption(f"Trigger: {v.conditions}")
                with st.popover("Read task", use_container_width=False):
                    ci = t.get("completionInstructions") or {}
                    for part, heading in (("events", "Events"), ("results", "Results")):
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
                    if st.button(f"Complete task {v.task}", key=f"done-{sid}-{v.task}", disabled=not open_session):
                        act(scen.complete_task, repo, cid, sid, v.task,
                            ok=f"Task {v.task} complete" + (f", sets {t.get('sets')}" if t.get("sets") else ""))
            for f in sc.get("dm_flags", []):
                have = f["flag"] in (camp.get("flags") or [])
                st.markdown(f"**DM flag** `{f['flag']}` {'✅' if have else ''}")
                st.caption(f["when"])
                if not have and st.button(f"Set {f['flag']}", key=f"dmflag-{sid}-{f['flag']}", disabled=not open_session):
                    act(scen.set_flag, repo, cid, f["flag"], ok=f"Set {f['flag']}")

    st.subheader("Flags")
    flags = camp.get("flags") or []
    st.write(" ".join(f"`{f}`" for f in flags) or "None set")
    c1, c2 = st.columns([3, 1])
    new_flag = c1.text_input("Flag", key="newflag", label_visibility="collapsed", placeholder="flag_name")
    if c2.button("Set flag", disabled=not open_session or not new_flag):
        act(scen.set_flag, repo, cid, new_flag.strip(), ok=f"Set {new_flag}")
    if flags:
        c3, c4 = st.columns([3, 1])
        drop = c3.selectbox("Clear flag", flags, label_visibility="collapsed")
        if c4.button("Clear", disabled=not open_session):
            act(scen.set_flag, repo, cid, drop, False, ok=f"Cleared {drop}")

# ---------- combat ----------
with tab_combat:
    enc = Encounter(repo, cid)
    if not enc.active():
        name = st.text_input("Encounter name", placeholder="Warehouse ambush")
        if st.button("Start encounter", type="primary", disabled=not open_session):
            act(enc.start, name or None, ok="Encounter {result} started")
    else:
        stt = enc.state()
        st.subheader(f"{stt['name']} · round {stt['round']}")
        rows = []
        for i, c in enumerate(stt["combatants"]):
            hp = enc.hp_of(c)
            rows.append({
                "": "▶" if stt["round"] > 0 and i == stt["turn"] else "",
                "Init": c["init"], "Name": c["name"], "Key": c["key"],
                "HP": f"{hp['current']}/{hp['max']}" + (f" +{hp['temp']}" if hp.get("temp") else ""),
                "AC": c["ac"], "Status": c.get("status", "up"),
                "Players see": "name" if c.get("revealed", c["kind"] != "npc") else "hidden",
                "Conditions": ", ".join(x["name"] + (f" ({x['rounds']})" if x.get("rounds") else "")
                                        for x in c["conditions"]),
            })
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True)
        b1, b2 = st.columns(2)
        if b1.button("Next turn ▶", type="primary", disabled=not rows):
            def _next():
                t = enc.next_turn()
                msg = f"Round {t['round']}: {t['combatant']['name']}'s turn"
                if t["expired"]:
                    msg += f" ({', '.join(t['expired'])} ended)"
                if t["combatant"]["kind"] == "pc" and enc.hp_of(t["combatant"])["current"] == 0:
                    msg += ". At 0 HP: roll a death save"
                return msg
            act(_next, ok="{result}")
        if b2.button("End encounter"):
            def _end():
                path, downed = enc.end()
                for nid in downed:
                    flash("warning", f"{nid} is down. If they died, set them to dead on the NPCs tab.")
                return path
            act(_end, ok="Encounter saved to {result}")

        keys = [c["key"] for c in stt["combatants"]]
        col_a, col_b = st.columns(2)
        with col_a:
            with st.form("attack"):
                st.markdown("**Attack**")
                attacker = st.selectbox("Attacker", keys)
                target = st.selectbox("Target", keys, index=min(1, len(keys) - 1) if keys else 0)
                bonus = st.number_input("Attack bonus", value=5, step=1)
                dmg = st.text_input("Damage", value="1d6+3")
                mode = st.radio("Roll", ["normal", "advantage", "disadvantage"], horizontal=True)
                if st.form_submit_button("Attack", disabled=not keys):
                    def _attack():
                        r = enc.attack(attacker, target, int(bonus), dmg,
                                       {"advantage": "adv", "disadvantage": "dis"}.get(mode))
                        head = f"{r['roll']} vs AC {r['ac']}: "
                        if r["crit"]:
                            return head + f"CRITICAL HIT for {r['damage']} ({r['damage_roll']})"
                        if r["hit"]:
                            return head + f"hit for {r['damage']} ({r['damage_roll']})"
                        return head + ("natural 1, miss" if r["natural"] == 1 else "miss")
                    act(_attack, ok="{result}")
            pcs = [c for c in stt["combatants"] if c["kind"] == "pc"]
            weapon_rows = [(c["key"], a) for c in pcs for a in Characters(repo, cid).attacks(c["ref"])]
            if weapon_rows:
                with st.form("weapon-attack"):
                    st.markdown("**Weapon attack** (party member, numbers from the sheet)")
                    labels = [f"{k} · {a['weapon']} ({a['bonus']:+d}, {a['damage']})" for k, a in weapon_rows]
                    pick = st.selectbox("Attacker and weapon", range(len(labels)), format_func=labels.__getitem__)
                    wtarget = st.selectbox("Target", keys, key="watk-target")
                    two = st.checkbox("Two hands (versatile weapons)")
                    wmode = st.radio("Roll", ["normal", "advantage", "disadvantage"], horizontal=True, key="watk-mode")
                    if st.form_submit_button("Attack with weapon"):
                        def _wattack():
                            k, a = weapon_rows[pick]
                            dmg = a["two_handed"] if two and a["two_handed"] else a["damage"]
                            r = enc.attack(k, wtarget, a["bonus"], dmg, {"advantage": "adv", "disadvantage": "dis"}.get(wmode))
                            head = f"{a['weapon'].title()}: {r['roll']} vs AC {r['ac']}: "
                            if r["crit"]:
                                return head + f"CRITICAL HIT for {r['damage']} ({r['damage_roll']})"
                            if r["hit"]:
                                return head + f"hit for {r['damage']} ({r['damage_roll']})"
                            return head + ("natural 1, miss" if r["natural"] == 1 else "miss")
                        act(_wattack, ok="{result}")
            with st.form("hp"):
                st.markdown("**Damage or heal**")
                who = st.selectbox("Combatant", keys, key="hp-who")
                amount = st.number_input("Amount", min_value=0, value=0, step=1)
                h1, h2 = st.columns(2)
                if h1.form_submit_button("Damage", disabled=not keys):
                    act(enc.apply, who, -int(amount), ok=f"{who} takes {int(amount)}")
                if h2.form_submit_button("Heal", disabled=not keys):
                    act(enc.apply, who, int(amount), ok=f"{who} heals {int(amount)}")
        with col_b:
            with st.form("add"):
                st.markdown("**Add combatant**")
                kind = st.radio("Kind", ["Party member", "Canon NPC", "Scenario template", "Custom"], horizontal=True)
                party = Characters(repo, cid).ids()
                npcs = list(repo.npcs())
                templates = [f"{sid}:{k}" for sid, sc in repo.scenarios().items() for k in (sc.get("npc_templates") or {})]
                pick_pc = st.selectbox("Party member", party or ["(none)"])
                pick_npc = st.selectbox("Canon NPC", npcs)
                pick_tpl = st.selectbox("Template", templates)
                cname = st.text_input("Custom name", placeholder="Wolf")
                count = st.number_input("Count", min_value=1, value=1, step=1)
                c1, c2, c3 = st.columns(3)
                hp_in = c1.number_input("HP (0 = estimate)", min_value=0, value=0, step=1)
                ac_in = c2.number_input("AC (0 = estimate)", min_value=0, value=0, step=1)
                dex_in = c3.number_input("DEX (custom)", min_value=1, value=10, step=1)
                init_in = st.number_input("Initiative (0 = roll it)", min_value=0, value=0, step=1)
                if st.form_submit_button("Add"):
                    init_v, hp_v, ac_v = (int(init_in) or None), (int(hp_in) or None), (int(ac_in) or None)
                    def _add():
                        if kind == "Party member":
                            return [enc.add_pc(pick_pc, init_v)]
                        if kind == "Canon NPC":
                            return [enc.add_npc(pick_npc, init_v, hp_v, ac_v)]
                        if kind == "Scenario template":
                            sid, _, key = pick_tpl.partition(":")
                            return enc.add_template(int(sid), key, int(count), init_v, hp_v, ac_v)
                        if not cname or hp_v is None or ac_v is None:
                            raise ValueError("Custom combatants need a name, HP and AC")
                        return enc.add_group(cname, int(count), int(dex_in), hp_v, ac_v, "custom", None, init_v)
                    act(lambda: ", ".join(f"{c['key']} (init {c['init']})" for c in _add()), ok="Added {result}")
            with st.form("cond"):
                st.markdown("**Condition**")
                who_c = st.selectbox("Combatant", keys, key="cond-who")
                cond = st.selectbox("Condition", CONDITIONS)
                rounds = st.number_input("Rounds (0 = until cleared)", min_value=0, value=0, step=1)
                k1, k2 = st.columns(2)
                if k1.form_submit_button("Add", disabled=not keys):
                    act(enc.condition, who_c, cond, int(rounds) or None, ok=f"{who_c}: {cond}")
                if k2.form_submit_button("Clear", disabled=not keys):
                    act(enc.condition, who_c, cond, clear=True, ok=f"{who_c}: {cond} cleared")
            with st.form("status"):
                st.markdown("**Status**")
                who_s = st.selectbox("Combatant", keys, key="status-who")
                new_status = st.radio("Status", ["up", "down", "dead", "fled"], horizontal=True)
                r1, r2, r3 = st.columns(3)
                if r1.form_submit_button("Set status", disabled=not keys):
                    act(enc.set_status, who_s, new_status, ok=f"{who_s}: {new_status}")
                if r2.form_submit_button("Reveal name", disabled=not keys):
                    act(enc.reveal, who_s, True, ok=f"Players now see {who_s}'s name")
                if r3.form_submit_button("Hide name", disabled=not keys):
                    act(enc.reveal, who_s, False, ok=f"{who_s}'s name hidden from players")

# ---------- party ----------
with tab_party:
    chars = Characters(repo, cid)
    for char_id in chars.ids():
        c = chars.get(char_id)
        hp = c["hp"]
        with st.container(border=True):
            st.markdown(f"**{c['name']}** · {c['race']} {c['class']} {c['level']} · played by {c['player']}")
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
            if st.toggle("Inventory and money", key=f"invt-{char_id}"):
                inventory_ui.inventory(repo, cid, char_id, f"dinv-{char_id}")
                if st.button("Recalculate AC from armor carried", key=f"ac-{char_id}"):
                    act(chars.recalc_ac, char_id, ok=f"{c['name']} AC is now {{result}}")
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
    for nid, npc in repo.npcs().items():
        cur = (statuses.get(nid) or {}).get("status", "alive")
        n1, n2, n3 = st.columns([3, 2, 1])
        n1.markdown(f"**{npc['name']}** · {npc.get('race', '')} {npc.get('classtype', '')} · {npc.get('background', '')}")
        new = n2.selectbox("Status", NPC_STATUSES, index=NPC_STATUSES.index(cur), key=f"npc-{nid}",
                           label_visibility="collapsed")
        if n3.button("Save", key=f"npcsave-{nid}", disabled=new == cur or not open_session):
            act(scen.set_npc_status, repo, cid, nid, new, ok=f"{npc['name']}: {new}")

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
        events = session.events()
        for e in reversed(events[-40:]):
            kind = e["type"]
            if kind == "roll":
                line = f"🎲 {e.get('who') or ''} {e['expr']} = **{e['total']}**" + (f" · {e['reason']}" if e.get("reason") else "")
            elif kind in ("ruling", "note"):
                line = f"📝 {kind}: {e['text']}"
            elif kind == "story":
                line = f"📣 told players [{e['id']}]: {e['text']}"
            elif kind == "story_retract":
                line = f"↩ retracted post [{e['id']}]"
            else:
                detail = {k: v for k, v in e.items() if k not in ("t", "type")}
                line = f"· {kind.replace('_', ' ')} {detail if detail else ''}"
            st.markdown(f"`{e['t'][11:19]}` {line}")
    else:
        st.info("Start a session to see its log.")
