"""Concurrent rolls from several processes never share a roll number."""
import subprocess
import sys

from dmkit import cli
from dmkit.data import Repo
from dmkit.session import Session

ROLLER = "from dmkit.data import Repo\nfrom dmkit.session import Session\ns = Session(Repo(), 't')\nfor _ in range(15):\n    s.roll('d20')\n"


def test_parallel_rolls_get_unique_indexes(repo_copy):
    cli.main(["campaign", "new", "t"])
    cli.main(["session", "start", "t", "--seed", "x"])
    procs = [subprocess.Popen([sys.executable, "-c", ROLLER], cwd=repo_copy) for _ in range(4)]
    assert all(p.wait(60) == 0 for p in procs)
    s = Session(Repo(), "t")
    idx = [e["index"] for e in s.events() if e["type"] == "roll"]
    assert sorted(idx) == list(range(60))
    assert all(logged["total"] == again for logged, again in s.replay(1))
    assert not (repo_copy / "campaigns/t/.lock").exists()
