import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo_copy(tmp_path, monkeypatch):
    """A throwaway copy of the data folders, with cwd set inside it."""
    for d in ("world", "scenarios", "campaigns", "schemas", "rules"):
        shutil.copytree(ROOT / d, tmp_path / d)
    monkeypatch.chdir(tmp_path)
    return tmp_path
