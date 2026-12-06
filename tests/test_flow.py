"""End to end: a session at the table, run through the CLI."""
import yaml

from dmkit import cli
from dmkit.data import Repo
from dmkit.session import Session


def dm(*args):
    return cli.main(list(args))


def test_validate_passes_on_repo(repo_copy):
    assert dm("validate") == 0


def test_table_session(repo_copy, capsys):
    assert dm("campaign", "new", "thursday", "--dm", "Aevix") == 0
    assert dm("roll", "thursday", "d20") == 1  # no open session yet
    assert dm("session", "start", "thursday", "--seed", "fixed") == 0
    assert dm("scenario", "start", "thursday", "0") == 0
    assert dm("task", "complete", "thursday", "0", "2") == 1  # blocked until the meal
    assert dm("task", "complete", "thursday", "0", "1") == 0
    assert dm("task", "complete", "thursday", "0", "2") == 0  # starts scenario 1
    for _ in range(5):
        assert dm("roll", "thursday", "d20+4 adv", "--who", "Brandon") == 0
    assert dm("task", "complete", "thursday", "1", "0") == 0
    assert dm("task", "complete", "thursday", "1", "0") == 1  # already done
    assert dm("flag", "thursday", "warehouse_located") == 0
    assert dm("npc", "thursday", "astrid-haavik", "missing") == 0
    assert dm("npc", "thursday", "nobody", "dead") == 1  # not in canon
    assert dm("ruling", "thursday", "Crates are half cover") == 0
    assert dm("session", "end", "thursday") == 0
    assert dm("session", "replay", "thursday", "1") == 0
    assert dm("validate") == 0

    repo = Repo()
    camp = repo.campaign("thursday")
    assert camp["current_session"] is None
    assert camp["scenarios"]["1"]["completed_tasks"] == [0]
    assert "warehouse_located" in camp["flags"]
    assert camp["npc_status"]["astrid-haavik"]["status"] == "missing"
    summary = (repo_copy / "campaigns/thursday/sessions/0001.md").read_text()
    assert "Crates are half cover" in summary and "Scenario 1 task 0" in summary
    assert (repo_copy / "campaigns/thursday/lore-deltas/0001.yaml").exists()
    # canon untouched by campaign outcomes
    assert "status" not in repo.npc("astrid-haavik")


def test_same_seed_gives_same_session(repo_copy):
    totals = []
    for cid in ("a", "b"):
        dm("campaign", "new", cid)
        dm("session", "start", cid, "--seed", "same")
        s = Session(Repo(), cid)
        totals.append([s.roll("d20").total for _ in range(10)])
    assert totals[0] == totals[1]


def test_flags_gate_tasks(repo_copy):
    from dmkit.scenario import task_views
    dm("campaign", "new", "g")
    dm("session", "start", "g")
    dm("scenario", "start", "g", "0")
    status = lambda sid: {v.task: v.status for v in task_views(Repo(), "g", sid)}
    assert status(0) == {1: "ready", 2: "blocked", 3: "blocked", 4: "blocked"}
    dm("task", "complete", "g", "0", "1")
    assert status(0)[3] == "ready"
    dm("task", "complete", "g", "0", "3")
    camp = Repo().campaign("g")
    assert camp["scenarios"]["2"]["status"] == "active"
    assert "1" not in camp["scenarios"]  # the warehouse rumor wasn't followed
    assert status(2)[0] == "ready" and status(2)[1] == "blocked"


def test_shack_lead_reaches_warehouse(repo_copy):
    """Asking Elias where he found you leads to the warehouse without the dockworker rumor."""
    from dmkit.scenario import task_views
    dm("campaign", "new", "g")
    dm("session", "start", "g")
    dm("scenario", "start", "g", "0")
    status = lambda sid: {v.task: v.status for v in task_views(Repo(), "g", sid)}
    dm("task", "complete", "g", "0", "1")
    assert status(0)[4] == "ready"
    dm("task", "complete", "g", "0", "4")
    assert Repo().campaign("g")["scenarios"]["1"]["status"] == "active"
    assert status(1)[0] == "blocked" and status(1)[3] == "ready"
    dm("task", "complete", "g", "1", "3")
    assert status(1)[1] == "ready"


def test_dm_flag_unblocks_callaghan(repo_copy):
    from dmkit.scenario import task_views
    dm("campaign", "new", "g")
    dm("session", "start", "g")
    dm("scenario", "start", "g", "2")
    status = lambda: {v.task: v.status for v in task_views(Repo(), "g", 2)}
    assert status()[6] == "blocked"
    dm("flag", "g", "callaghan_evidence")
    assert status()[6] == "ready"


def test_validator_catches_flag_typo(repo_copy):
    p = repo_copy / "scenarios/scene-01-port-dunwyd-barge-docks.yaml"
    sc = yaml.safe_load(p.read_text())
    sc["tasks"][1]["requires"] = ["warehouse_locatd"]
    p.write_text(yaml.safe_dump(sc, sort_keys=False))
    from dmkit import validate
    errs = validate.run(repo_copy)
    assert any("warehouse_locatd" in e for e in errs)
