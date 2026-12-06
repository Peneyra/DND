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
dmkit/          The DM tool: dice, sessions, scenario state, lore deltas, validation
tests/          pytest suite
tools/          migrate_legacy.py (one-off)
docs/           canon-model.md, dm-guide.md
webapp/         Streamlit prototype for Mode 2 (character creation, DM editor, initiative)
legacy/         Original ChatGPT-era files, kept for reference
```

## The DM tool (`dm`)

```
pip install -e ".[dev]"
dm validate                                   # check all data
dm campaign new thursday --dm Aevix           # copy campaigns/_template
dm session start thursday                     # opens session 1 with a random seed
dm scenario start thursday 1
dm scenario status thursday 1                 # which tasks are ready, blocked, or need a DM call
dm roll thursday "d20+5 adv" --who Brandon --why "Stealth"
dm task complete thursday 1 0                 # records progress and sets the task's flags
dm flag thursday warehouse_located
dm character new thursday brandon --name Brandon --player Sam --class rogue --race human \
   --abilities 10,16,12,13,11,14 --hp 9 --ac 14
dm character show thursday brandon            # modifiers and skill bonuses are computed, not stored
dm check thursday brandon stealth --adv       # rolls d20 + the sheet's bonus, logged to the session
dm hp thursday brandon -4                     # damage uses temp HP first; healing caps at max
dm npc thursday kaelthorn dead                # campaign outcome; canon is untouched
dm ruling thursday "Crates count as half cover"
dm session end thursday                       # writes the summary and a blank lore delta
dm session replay thursday 1                  # re-derives every roll from the seed
dm lore apply thursday 0001                   # applies an approved delta to canon
```

Every roll comes from the session seed plus the roll number, so a session can be replayed exactly. Everything that happens goes to `campaigns/<id>/sessions/NNNN.events.jsonl`.

GitHub Actions runs `dm validate` and the tests on every push and pull request.

## Scenario flags

Each task lists the flags it `requires` and the flags it `sets` when complete. A task can also `starts` other scenarios, the way the two tavern rumors in scene 0 lead into scenes 1 and 2. Flags that depend on a DM judgment, like whether the party tied Callaghan to the Jackals, are listed under the scenario's `dm_flags` with a note on when to set them, and you set them with `dm flag`. `dm validate` fails if a task requires a flag that nothing sets.
