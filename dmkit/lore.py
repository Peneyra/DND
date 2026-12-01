"""Apply approved lore deltas to canon. See docs/canon-model.md."""
from __future__ import annotations

from pathlib import Path

from .data import Repo, load_yaml, save_yaml


class LoreError(RuntimeError):
    pass


def _rel(data: dict, source: str) -> dict:
    rel = {k: data[k] for k in ("with", "bond", "public", "reactions") if k in data}
    rel["source"] = source
    return rel


def apply_delta(repo: Repo, path: Path) -> list[str]:
    delta = load_yaml(path)
    if delta.get("status") != "approved":
        raise LoreError(f"{path.name} has status '{delta.get('status')}'; only approved deltas are applied")
    npcs = repo.npcs()
    _check(delta["changes"], set(npcs))
    applied = []
    for ch in delta["changes"]:
        kind, target, data = ch["kind"], ch["target"], ch.get("data") or {}
        src = delta["source"]
        if kind == "new_npc":
            if target in npcs:
                raise LoreError(f"NPC '{target}' already exists")
            npc = {"id": target, "name": data.get("name", target), **{k: v for k, v in data.items() if k != "name"}}
            npc.setdefault("relationships", [])
            npc.setdefault("canon_notes", [])
            save_yaml(npc, repo.paths.npcs / f"{target}.yaml", f"Canon NPC. Introduced in {src}.")
            npcs[target] = npc
        elif kind == "npc_relationship":
            if target not in npcs or data.get("with") not in npcs:
                raise LoreError(f"relationship needs two existing NPCs: {target}, {data.get('with')}")
            npc = npcs[target]
            npc.setdefault("relationships", []).append(_rel(data, src))
            repo.save_npc(npc)
            if data.get("mutual"):
                other = npcs[data["with"]]
                back = dict(data, **{"with": target})
                back["reactions"] = data.get("mutual_reactions", {})
                other.setdefault("relationships", []).append(_rel(back, src))
                repo.save_npc(other)
        elif kind == "npc_note":
            if target not in npcs:
                raise LoreError(f"unknown NPC '{target}'")
            npcs[target].setdefault("canon_notes", []).append({"fact": ch["summary"], "source": src})
            repo.save_npc(npcs[target])
        else:
            raise LoreError(f"'{kind}' changes are not automated yet; apply by hand: {ch['summary']}")
        applied.append(f"{kind}: {target}")
    delta["status"] = "applied"
    save_yaml(delta, path)
    return applied


def _check(changes: list[dict], ids: set[str]) -> None:
    """Fail before writing anything, so a bad delta never half-applies."""
    ids = set(ids)
    for ch in changes:
        kind, target, data = ch["kind"], ch["target"], ch.get("data") or {}
        if kind == "new_npc":
            if target in ids:
                raise LoreError(f"NPC '{target}' already exists")
            ids.add(target)
        elif kind == "npc_relationship":
            if target not in ids or data.get("with") not in ids:
                raise LoreError(f"relationship needs two existing NPCs: {target}, {data.get('with')}")
            if "bond" not in data:
                raise LoreError(f"relationship {target} -> {data.get('with')} has no bond")
        elif kind == "npc_note":
            if target not in ids:
                raise LoreError(f"unknown NPC '{target}'")
        else:
            raise LoreError(f"'{kind}' changes are not automated yet; apply by hand: {ch['summary']}")
