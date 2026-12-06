"""Locate the repo root and its standard folders."""
from pathlib import Path


def find_root(start: Path | None = None) -> Path:
    """Walk up from start (default: cwd) to the folder holding world/ and scenarios/."""
    p = (start or Path.cwd()).resolve()
    for candidate in (p, *p.parents):
        if (candidate / "world").is_dir() and (candidate / "scenarios").is_dir():
            return candidate
    # fall back to the package's own repo
    return Path(__file__).resolve().parent.parent


class Paths:
    def __init__(self, root: Path | None = None):
        self.root = root or find_root()
        self.world = self.root / "world"
        self.npcs = self.world / "npcs"
        self.regions = self.world / "regions"
        self.setting = self.world / "setting"
        self.scenarios = self.root / "scenarios"
        self.campaigns = self.root / "campaigns"
        self.schemas = self.root / "schemas"

    def campaign(self, cid: str) -> Path:
        return self.campaigns / cid


# When this process started, so the app can tell that a git pull changed the code under it.
import time as _time
_STARTED = _time.time()


def code_changed_since_start() -> bool:
    root = Path(__file__).resolve().parent.parent
    try:
        newest = max(p.stat().st_mtime for d in ("dmkit", "app") for p in (root / d).glob("*.py"))
    except ValueError:
        return False
    return newest > _STARTED + 2
