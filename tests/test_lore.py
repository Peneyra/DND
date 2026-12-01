"""The Anna and Bob rule: revealed relationships become canon, outcomes don't."""
import pytest
import yaml

from dmkit import cli, lore
from dmkit.data import Repo


def write_delta(root, status, changes):
    p = root / "campaigns/chat/lore-deltas/0001.yaml"
    p.write_text(yaml.safe_dump({"source": "campaigns/chat/sessions/0001.md", "status": status, "changes": changes}))
    return p


ANNA = {"kind": "new_npc", "target": "anna", "summary": "Anna, a net mender",
        "data": {"name": "Anna", "race": "human"}}
BOND = {"kind": "npc_relationship", "target": "anna", "summary": "Anna and Corbin are old friends",
        "data": {"with": "corbin-duskwood", "bond": "Grew up on the same street", "public": False,
                 "reactions": {"on_death": "Devastated; starts asking who did it"}}}


def test_proposed_delta_is_refused(repo_copy):
    p = write_delta(repo_copy, "proposed", [ANNA])
    with pytest.raises(lore.LoreError):
        lore.apply_delta(Repo(), p)


def test_approved_delta_updates_canon(repo_copy):
    write_delta(repo_copy, "approved", [ANNA, BOND])
    assert cli.main(["lore", "apply", "chat", "0001"]) == 0
    anna = Repo().npc("anna")
    assert anna["relationships"][0]["with"] == "corbin-duskwood"
    assert anna["relationships"][0]["reactions"]["on_death"].startswith("Devastated")
    assert anna["relationships"][0]["source"] == "campaigns/chat/sessions/0001.md"
    assert yaml.safe_load((repo_copy / "campaigns/chat/lore-deltas/0001.yaml").read_text())["status"] == "applied"


def test_bad_delta_changes_nothing(repo_copy):
    bad = dict(BOND, data=dict(BOND["data"], **{"with": "nobody"}))
    p = write_delta(repo_copy, "approved", [ANNA, bad])
    with pytest.raises(lore.LoreError):
        lore.apply_delta(Repo(), p)
    assert not (repo_copy / "world/npcs/anna.yaml").exists()
