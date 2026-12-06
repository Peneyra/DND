"""Campaign housekeeping: rename, archive, delete, and moving characters between campaigns."""
from __future__ import annotations

import re
import shutil

from .characters import Characters
from .data import Repo


def _check_id(cid: str) -> str:
    cid = (cid or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", cid):
        raise ValueError("campaign names are lowercase letters, digits and dashes, e.g. thursday-group")
    return cid


def rename(repo: Repo, cid: str, new: str) -> str:
    new = _check_id(new)
    src, dst = repo.paths.campaign(cid), repo.paths.campaign(new)
    if dst.exists():
        raise RuntimeError(f"campaign '{new}' already exists")
    if repo.campaign(cid).get("mode") == "chat":
        raise RuntimeError("the chat campaign keeps its name")
    shutil.move(str(src), str(dst))
    camp = repo.campaign(new)
    camp["id"] = new
    repo.save_campaign(camp)
    return new


def archive(repo: Repo, cid: str, on: bool = True) -> None:
    camp = repo.campaign(cid)
    if on and camp.get("current_session") is not None:
        raise RuntimeError("end the session before archiving")
    camp["archived"] = on
    repo.save_campaign(camp)


def delete(repo: Repo, cid: str) -> None:
    camp = repo.campaign(cid)
    if camp.get("mode") == "chat":
        raise RuntimeError("the chat campaign can't be deleted from here")
    shutil.rmtree(repo.paths.campaign(cid))


def copy_character(repo: Repo, src_cid: str, char_id: str, dst_cid: str) -> dict:
    """Copy a character into another campaign (fresh HP and no conditions; gear and level kept)."""
    c = Characters(repo, src_cid).get(char_id)
    c["hp"]["current"], c["hp"]["temp"] = c["hp"]["max"], 0
    for k in ("conditions", "death_saves", "concentrating", "feature_uses", "slots_used", "hit_dice_used"):
        c.pop(k, None)
    c["conditions"] = []
    return Characters(repo, dst_cid).add(c)


def award(repo: Repo, cid: str, xp: int = 0, coins: dict | None = None, to: list[str] | None = None) -> dict:
    """Split XP and coins evenly across the party (or the characters named). Leftovers are reported."""
    chars = Characters(repo, cid)
    who = to or [p for p in repo.campaign(cid).get("party") or [] if p in chars.ids()]
    if not who:
        raise ValueError("nobody to award")
    each_xp, left_xp = divmod(int(xp), len(who))
    split = {k: divmod(int(v), len(who)) for k, v in (coins or {}).items() if int(v)}
    for cid_ in who:
        c = chars.get(cid_)
        c["xp"] = int(c.get("xp", 0)) + each_xp
        chars.save(c)
        if split:
            chars.earn(cid_, {k: q for k, (q, _) in split.items() if q})
    chars._log({"type": "award", "characters": who, "xp_each": each_xp,
                "coins_each": {k: q for k, (q, _) in split.items()}})
    return {"xp_each": each_xp, "xp_left": left_xp, "coins_left": {k: r for k, (_, r) in split.items() if r}}
