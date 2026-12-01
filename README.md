# DND

A homebrew D&D 5e world (Port Dunwyd and the Barrens) with two ways to play:

- **Mode 1, chat:** Claude runs the game in claude.ai and Aevix plays. Sessions propose lore updates back to canon.
- **Mode 2, table:** Aevix runs the game for a group using a local, deterministic DM tool built on the same data.

## Layout

```
world/          Canon: setting, regions, NPCs (see docs/canon-model.md)
scenarios/      Content: adventure modules
campaigns/      Campaign state, one folder per group (chat/ is Mode 1, _template/ for new tables)
schemas/        JSON Schemas for all data
tools/          validate.py (run before every commit), migrate_legacy.py (one-off)
docs/           canon-model.md, dm-guide.md
webapp/         Streamlit prototype for Mode 2 (character creation, DM editor, initiative)
legacy/         Original ChatGPT-era files, kept for reference
```

## Validate

```
pip install pyyaml jsonschema
python tools/validate.py
```

GitHub Actions runs the same check on every push and pull request.
