"""Load and save repo data. Everything is plain dicts loaded from YAML."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .paths import Paths


class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper, s):
    return dumper.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None)


_Dumper.add_representer(str, _str)


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def save_yaml(obj: Any, path: Path, header: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.dump(obj, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)
    if header is None and path.exists():
        first = path.read_text(encoding="utf-8").splitlines()[:1]
        header = first[0][2:] if first and first[0].startswith("# ") else None
    path.write_text((f"# {header}\n" if header else "") + text, encoding="utf-8")


class Repo:
    """Read access to canon and content, read/write access to campaigns."""

    def __init__(self, paths: Paths | None = None):
        self.paths = paths or Paths()

    # canon
    def npcs(self) -> dict[str, dict]:
        return {p.stem: load_yaml(p) for p in sorted(self.paths.npcs.glob("*.yaml"))}

    def npc(self, nid: str) -> dict:
        p = self.paths.npcs / f"{nid}.yaml"
        if not p.exists():
            raise KeyError(f"no canon NPC '{nid}' in world/npcs/")
        return load_yaml(p)

    def save_npc(self, npc: dict) -> None:
        save_yaml(npc, self.paths.npcs / f"{npc['id']}.yaml")

    def regions(self) -> dict[str, dict]:
        return {p.stem: load_yaml(p) for p in sorted(self.paths.regions.glob("*.yaml"))}

    # content
    def scenarios(self) -> dict[int, dict]:
        out = {}
        for p in sorted(self.paths.scenarios.glob("scene-*.yaml")):
            d = load_yaml(p)
            out[d["id"]] = d
        return out

    def scenario(self, sid: int) -> dict:
        all_ = self.scenarios()
        if sid not in all_:
            raise KeyError(f"no scenario {sid}; have {sorted(all_)}")
        return all_[sid]

    def campaign(self, cid: str) -> dict:
        p = self.paths.campaign(cid) / "campaign.yaml"
        if not p.exists():
            raise KeyError(f"no campaign '{cid}'. Create it with: dm campaign new {cid}")
        return load_yaml(p)

    # campaigns
    def campaign_ids(self, archived: bool = False) -> list[str]:
        """Campaign folders, without archived ones unless archived=True."""
        ids = sorted(p.name for p in self.paths.campaigns.iterdir()
                     if p.is_dir() and not p.name.startswith("_") and (p / "campaign.yaml").exists())
        return ids if archived else [c for c in ids if not self.campaign(c).get("archived")]

    def live_campaign_ids(self, among: list[str] | None = None) -> list[str]:
        """Campaigns with a session open right now, in list order."""
        ids = self.campaign_ids() if among is None else among
        return [c for c in ids if self.campaign(c).get("current_session") is not None]


    def new_campaign(self, cid: str, mode: str = "table", dm: str | None = None) -> dict:
        import re
        import shutil
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", cid or ""):
            raise ValueError("campaign id must be lowercase letters, digits and dashes, e.g. thursday-group")
        dst = self.paths.campaign(cid)
        if dst.exists():
            raise RuntimeError(f"campaign '{cid}' already exists")
        shutil.copytree(self.paths.campaigns / "_template", dst)
        camp = self.campaign(cid)
        camp["id"], camp["mode"] = cid, mode
        if dm:
            camp["dm"] = dm
        self.save_campaign(camp)
        return camp

    def save_campaign(self, camp: dict) -> None:
        save_yaml(camp, self.paths.campaign(camp["id"]) / "campaign.yaml")
