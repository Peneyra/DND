"""One-off migration from legacy/docs-json/*.json to the YAML layout.

Kept for traceability. Re-running it overwrites world/ and scenarios/ files it created.
"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
LEGACY = ROOT / "legacy" / "docs-json"


class Dumper(yaml.SafeDumper):
    pass


def _str(dumper, s):
    style = "|" if "\n" in s else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", s, style=style)


Dumper.add_representer(str, _str)


def dump(obj, path, header=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.dump(obj, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=100)
    if header:
        text = f"# {header}\n" + text
    path.write_text(text, encoding="utf-8")


def slug(name):
    name = re.sub(r"['‘’\"][^'‘’\"]*['‘’\"]", " ", name)  # drop quoted nicknames
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def nickname(name):
    m = re.search(r"['‘’\"]([^'‘’\"]+)['‘’\"]", name)
    return m.group(1) if m else None


def main():
    world = json.loads((LEGACY / "worldMechanics.json").read_text(encoding="utf-8"))
    scen = json.loads((LEGACY / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]

    # --- world ---
    w = world["World"]
    dump({"magic": w["Magic"]}, ROOT / "world/setting/magic.yaml", "Canon: magic system")
    dump({"religion": w["Religion"]}, ROOT / "world/setting/religion.yaml", "Canon: pantheon and worship")
    dump({"economics": w["Economics"]}, ROOT / "world/setting/economics.yaml", "Canon: currency, banking, trade")
    dump({"id": "port-dunwyd", "name": "Port Dunwyd", "type": "city", **world["Port Dunwyd"]},
         ROOT / "world/regions/port-dunwyd.yaml", "Canon: region")
    dump({"id": "the-barrens", "name": "The Barrens", "type": "wilderness", **world["The Barrens"]},
         ROOT / "world/regions/the-barrens.yaml", "Canon: region")

    # --- npcs and scenarios ---
    seen = {}
    conventions = None
    for s in scen:
        if "generalInstructions" in s:
            conventions = s["generalInstructions"]
            continue
        sid = s["id_scene"]
        npc_refs = []
        for n in s.get("NPCs", []):
            n = dict(n)
            n.pop("id_NPC", None)
            n.pop("player", None)
            nid = slug(n["name"])
            if nid in seen:
                sys.exit(f"duplicate NPC id {nid}")
            nick = nickname(n["name"])
            out = {"id": nid, "name": n.pop("name")}
            if nick:
                out["aliases"] = [nick]
            out.update(n)
            out["relationships"] = []
            out["canon_notes"] = []
            seen[nid] = sid
            dump(out, ROOT / f"world/npcs/{nid}.yaml", f"Canon NPC. First appears in scenario {sid}.")
            npc_refs.append(nid)

        sc = {"id": sid, "title": s["title"], "starting_location": s["startingLocation"]}
        if "difficulty" in s:
            sc["difficulty"] = s["difficulty"]
        if "sceneSetter" in s:
            sc["background"] = s["sceneSetter"]["backgroundSituation"]
        sc["npcs"] = npc_refs
        templates = {}
        for key in ("security", "laborers"):
            if key in s:
                templates[key] = s[key]
        for g in s.get("genericNPCs", []) or []:
            templates[slug(g["name"])] = g
        if templates:
            sc["npc_templates"] = templates
        sc["tasks"] = s.get("tasks", [])
        fname = f"scene-{sid:02d}-{slug(s['title'])}.yaml"
        dump(sc, ROOT / "scenarios" / fname, "Content: scenario module")

    dump({"task_conventions": conventions}, ROOT / "scenarios/_conventions.yaml",
         "How scenario tasks are structured and run")
    print(f"npcs: {len(seen)}")


if __name__ == "__main__":
    main()
