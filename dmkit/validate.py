"""Validate every data file against its schema and check cross-references.

Usage: dm validate   (or python -m dmkit.validate; exit code 1 on any error)
"""
import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from .paths import find_root



def load(p):
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def schema(root, name):
    return Draft202012Validator(json.loads((root / "schemas" / f"{name}.schema.json").read_text()))


def run(root: Path | None = None) -> list[str]:
    ROOT = root or find_root()
    errors = []

    def check(validator, path):
        try:
            data = load(path)
        except yaml.YAMLError as e:
            errors.append(f"{path.relative_to(ROOT)}: invalid YAML: {e}")
            return None
        for err in validator.iter_errors(data):
            loc = "/".join(str(x) for x in err.absolute_path) or "(root)"
            errors.append(f"{path.relative_to(ROOT)} [{loc}]: {err.message}")
        return data

    # parse everything under world/ even without a schema
    for p in sorted((ROOT / "world").rglob("*.yaml")):
        try:
            load(p)
        except yaml.YAMLError as e:
            errors.append(f"{p.relative_to(ROOT)}: invalid YAML: {e}")

    npc_v = schema(ROOT, "npc")
    npcs = {}
    for p in sorted((ROOT / "world/npcs").glob("*.yaml")):
        d = check(npc_v, p)
        if isinstance(d, dict):
            if d.get("id") != p.stem:
                errors.append(f"{p.relative_to(ROOT)}: id '{d.get('id')}' must match file name")
            npcs[d.get("id")] = d

    for nid, d in npcs.items():
        for r in d.get("relationships", []):
            if r.get("with") not in npcs:
                errors.append(f"world/npcs/{nid}.yaml: relationship with unknown NPC '{r.get('with')}'")

    sc_v = schema(ROOT, "scenario")
    ids = set()
    for p in sorted((ROOT / "scenarios").glob("scene-*.yaml")):
        d = check(sc_v, p)
        if not isinstance(d, dict):
            continue
        if d.get("id") in ids:
            errors.append(f"{p.relative_to(ROOT)}: duplicate scenario id {d.get('id')}")
        ids.add(d.get("id"))
        for ref in d.get("npcs", []):
            if ref not in npcs:
                errors.append(f"{p.relative_to(ROOT)}: unknown NPC '{ref}'")
        task_ids = [t.get("taskId") for t in d.get("tasks", [])]
        if len(task_ids) != len(set(task_ids)):
            errors.append(f"{p.relative_to(ROOT)}: duplicate taskId")

    # flag wiring: every required flag must be set by some task or listed as a DM flag
    all_scen = {}
    for p in sorted((ROOT / "scenarios").glob("scene-*.yaml")):
        try:
            d = load(p)
        except yaml.YAMLError:
            continue
        if isinstance(d, dict):
            all_scen[d.get("id")] = (p, d)
    produced = set()
    for _, d in all_scen.values():
        for t in d.get("tasks", []):
            produced.update(t.get("sets", []))
        produced.update(f.get("flag") for f in d.get("dm_flags", []))
    for p, d in all_scen.values():
        for t in d.get("tasks", []):
            for f in t.get("requires", []):
                if f not in produced:
                    errors.append(f"{p.relative_to(ROOT)}: task {t.get('taskId')} requires '{f}', "
                                  "which no task sets and no dm_flags entry lists")
            for nxt in t.get("starts", []):
                if nxt not in all_scen:
                    errors.append(f"{p.relative_to(ROOT)}: task {t.get('taskId')} starts unknown scenario {nxt}")

    camp_v = schema(ROOT, "campaign")
    delta_v = schema(ROOT, "lore-delta")
    char_v = schema(ROOT, "character")
    for cdir in sorted((ROOT / "campaigns").iterdir()):
        if not cdir.is_dir():
            continue
        cf = cdir / "campaign.yaml"
        if cf.exists():
            d = check(camp_v, cf)
            if isinstance(d, dict):
                for nid in (d.get("npc_status") or {}):
                    if nid not in npcs:
                        errors.append(f"{cf.relative_to(ROOT)}: npc_status for unknown NPC '{nid}'")
        for p in sorted((cdir / "lore-deltas").glob("*.yaml")) if (cdir / "lore-deltas").exists() else []:
            check(delta_v, p)
        char_ids = set()
        for p in sorted((cdir / "characters").glob("*.yaml")) if (cdir / "characters").exists() else []:
            d = check(char_v, p)
            if isinstance(d, dict):
                char_ids.add(d.get("id"))
                if d.get("id") != p.stem:
                    errors.append(f"{p.relative_to(ROOT)}: id '{d.get('id')}' must match file name")
        enc_v = schema(ROOT, "encounter")
        enc_files = ([cdir / "encounter.yaml"] if (cdir / "encounter.yaml").exists() else []) + \
            (sorted((cdir / "encounters").glob("*.yaml")) if (cdir / "encounters").exists() else [])
        for p in enc_files:
            d = check(enc_v, p)
            if isinstance(d, dict):
                for c in d.get("combatants", []):
                    if c.get("kind") == "pc" and c.get("ref") not in char_ids:
                        errors.append(f"{p.relative_to(ROOT)}: combatant '{c.get('key')}' has no character sheet")
                    if c.get("kind") == "npc" and c.get("ref") not in npcs:
                        errors.append(f"{p.relative_to(ROOT)}: combatant '{c.get('key')}' is not a canon NPC")
        if cf.exists() and isinstance(camp_data := load(cf), dict):
            for member in camp_data.get("party") or []:
                if member not in char_ids:
                    errors.append(f"{cf.relative_to(ROOT)}: party member '{member}' has no file in characters/")

    run.summary = f"{len(npcs)} NPCs, {len(ids)} scenarios"
    return errors


def main() -> int:
    errors = run()
    if errors:
        print("\n".join(errors))
        print(f"\n{len(errors)} error(s)")
        return 1
    print(f"OK: {run.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
