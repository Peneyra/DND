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
app/            Streamlit DM view, player view, and character builder
rules/phb/      Player's Handbook races, classes, backgrounds and equipment used by the builder
legacy/         Original ChatGPT-era files and the old Streamlit app, kept for reference
```

## Starting a game (Windows)

Double-click **Start DND.bat** in this folder. It gets the latest code, checks the install, starts both views and opens the DM view. Players scan the QR code in the DM sidebar (or the terminal) with their phone camera. Keep the black window open while you play; close it to stop.

### Something's wrong

| You see | Do this |
|---|---|
| `No module named 'dmkit'` when you run `dm` | The install points at an old folder. In this folder run `py -m pip install -e ".[app]"` (Start DND.bat does this for you). |
| `dm` isn't recognized | Use `py -m dmkit.cli` instead of `dm`, or run Start DND.bat. |
| The window says you started it as administrator | Close it and double-click normally. |
| Phones can't open the player link | Same Wi-Fi as the computer? Allow Python through Windows Firewall when Windows asks. |
| "The code on disk changed" in the DM view | Close the window and start again. |

## The DM view (browser)

```
pip install -e ".[app]"
dm app                    # opens http://localhost:8501
```

Pick a campaign in the sidebar (it opens on the one with a live session, marked "· live"), start a session, and run the game from six tabs:

- **Story:** post narration to every player's screen, see what they currently see, and retract a post
- **Scenarios:** start scenarios, read each task, push a task's events or results to players word for word (📣 per paragraph, or all at once), complete ready tasks, set DM flags and other flags
- **Combat:** a "Weapon attack" form that takes a party member's bonus and damage from their sheet; start an encounter, add party members, canon NPCs, scenario templates or custom creatures, step through turns, roll attacks, apply damage and conditions
- **Party:** each character's hit points, armor class and scores, with one-click checks and saves; their weapons with attack bonus and damage; inventory and money (add, buy at the listed price, remove, receive and pay coins, recalculate AC after an armor change); build new characters from the Player's Handbook, and set the campaign's ability score method
- **NPCs:** the canon NPCs the party has met (or all of them), each with appearance, backstory, routine, relationships and this campaign's status
- **Log:** the session's rolls and events in plain sentences, plus rulings and notes

The sidebar also has a dice roller. The chat campaign is hidden unless you tick "Show chat campaigns". Everything goes through `dmkit`, so the app and the command line always agree, and every roll is logged and replayable.

## The player view (phones)

```
dm app --players
```

This starts the DM view on `localhost:8501` (your computer only) and the player view on port 8502 of your home network. The terminal and the DM view's sidebar both show the link, like `http://192.168.1.20:8502`. Players open it on a phone on the same Wi-Fi, pick their character once, and can bookmark the page. It opens on the campaign with a live session, shows which campaign and session they're in, and if they're in a campaign with no game running while another has one, it says so and offers a "Switch to" button.

Players see:
- the story you've posted, as the home screen, with the fight order on top during combat
- a top bar on every screen: ☰ menu, 📜 Story (red with a dot when something new arrives), 🎲 Roll
- a strip on every screen with their name, HP and AC, conditions, "Your turn!" and death saves
- Roll: a step-by-step menu (skill, ability, save, weapon, spell, initiative, death save, other dice) with an advantage toggle that goes back to Normal after each roll
- the ☰ menu: character sheet, gear and coins, spells, features and rests, table rolls, switch character

Rolls and stats are written out in words ("Arcana check: 17. Rolled 10 and 14 with advantage, kept 14, plus 3."). The page refreshes every few seconds.

Players don't see scenarios (unless you push a task's text to them), the DM's rolls, monster hit points (only healthy, bloodied, down, dead or fled), or a canon NPC's name until you click "Reveal name" on the Combat tab. They can't change anything except their own rolls, inventory and coins.

There's no login, but each screen holds the character it's playing: while a character is open on one phone, other screens can't pick it (it frees up 30 seconds after that page closes, or at once with Switch character). Your computer may ask once whether to allow incoming connections for Python; allow it, or phones can't connect.

## Claude as the DM (AI mode)

Each campaign is run either by you (human mode, the DM view) or by Claude (AI mode). Switch it with "Who's running the game" in the DM view's sidebar, or `dm campaign mode <campaign> ai`.

In AI mode Claude doesn't click through the DM view. It uses the agent endpoint, which takes the same commands as `dm` and answers with the game's state as JSON, one call per action:

```
dm app --players --agent        # adds the endpoint on localhost:8503
```

The endpoint is for this computer only, like the DM view. On a Raspberry Pi, tunnel it along with the DM view:

```
ssh -L 8501:localhost:8501 -L 8503:localhost:8503 <user>@<pi address>
```

### Players answer in the app

Each story post can carry suggested actions and roll requests. Under the newest post, players pick an action or type their own, then press **Suggest** (shows the table and the DM) or **Commit** (decides for the whole party after a 3-second undo that anyone can use). The DM view's Story tab shows everyone's moves and who hasn't answered; a human DM can add suggested actions when posting too.

In AI mode, the endpoint keeps the DM's clock after each post: 4 minutes of reading time (only a commit gets an answer sooner), then it answers as soon as everyone on screen has a move in, and after 20 minutes it stands by until someone wakes it in the chat. `GET /wait` holds for up to 40 seconds and says whether to wait, act or stand by.

The endpoint refuses changes to a campaign in human mode, and never applies lore deltas to canon. The DM view keeps working in AI mode, so you can watch or step in.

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
dm tell thursday "Rain hammers the shutters."           # post to the players' story feed
dm tell thursday --scenario 0 --task 1                  # a task's events, word for word
dm story thursday                                       # what players see; --retract ID to pull one
dm character new thursday brandon --name Brandon --player Sam --class rogue --race human \
   --abilities 10,16,12,13,11,14 --hp 9 --ac 14
dm character show thursday brandon            # modifiers and skill bonuses are computed, not stored
dm check thursday brandon stealth --adv       # rolls d20 + the sheet's bonus, logged to the session
dm give thursday brandon "potion of healing" --qty 2     # inventory in play; also take, buy
dm earn thursday brandon "10 gp"                         # coins; pay makes change from bigger coins
dm hp thursday brandon -4                     # damage uses temp HP first; healing caps at max
dm encounter start thursday --name "Ambush"   # combat, all rolls logged and replayable
dm encounter add thursday pc brandon --init 17           # players can roll their own initiative
dm encounter add thursday template 1:security --count 3  # identical creatures share one roll
dm encounter add thursday npc kaelthorn                  # HP and AC estimated if not given
dm encounter next thursday                    # advances turns, skips downed monsters, ticks conditions
dm attack thursday brandon warehouse-guard-2 --bonus 5 --damage 1d6+3   # crits double the dice
dm condition thursday brandon poisoned --rounds 3
dm encounter show thursday
dm encounter end thursday                     # archived to campaigns/<id>/encounters/
dm npc thursday kaelthorn dead                # campaign outcome; canon is untouched
dm ruling thursday "Crates count as half cover"
dm session end thursday                       # writes the summary and a blank lore delta
dm session replay thursday 1                  # re-derives every roll from the seed
dm lore apply thursday 0001                   # applies an approved delta to canon
```

Every roll comes from the session seed plus the roll number, so a session can be replayed exactly. Everything that happens goes to `campaigns/<id>/sessions/NNNN.events.jsonl`.

GitHub Actions runs `dm validate` and the tests on every push and pull request.

## Combat estimates

NPCs and scenario templates don't store hit points or armor class, so `dm encounter add` estimates them. Pass `--hp` or `--ac` to override.

- **Hit points:** maximum hit die at level 1, then the rounded-up average per level, plus the Constitution modifier per level. The hit die comes from the class (d8 if unknown).
- **Armor class:** matched from the armor named in the creature's equipment, with the Dexterity cap and +2 for a shield. With no armor it's 10 + Dexterity, or Unarmored Defense for barbarians and monks.
- **Template choices:** where a template lists options (the raider's class, some stats), each creature gets its own pick from a logged roll.
## Scenario flags

Each task lists the flags it `requires` and the flags it `sets` when complete. A task can also `starts` other scenarios, the way the two tavern rumors in scene 0 lead into scenes 1 and 2. Flags that depend on a DM judgment, like whether the party tied Callaghan to the Jackals, are listed under the scenario's `dm_flags` with a note on when to set them, and you set them with `dm flag`. `dm validate` fails if a task requires a flag that nothing sets.

## Building characters

The builder makes level 1 characters from `rules/phb/` (races, classes, backgrounds). It's in the DM view's Party tab, and on the player view's "Who are you playing?" screen, so players can make their own.

It handles racial ability bonuses (including the half-elf's two +1s), skill picks, the replacement pick when you get the same skill twice, languages, tools, starting equipment and money, fighting styles, background specialties, draconic ancestry, cantrips, and level 1 spells (the count follows the class formula, such as 1 + WIS for clerics). Hit points come from the class, armor class from the starting armor and shield, and speed from the race. It won't create a character until every choice is valid, and it lists what's still missing.

Each campaign picks an ability score method (DM view, Party tab):
- `point-buy` (default): the Player's Handbook point buy. 27 points; every score starts at 8 and can go up to 15 before race bonuses. Costs: 9 = 1, 10 = 2, 11 = 3, 12 = 4, 13 = 5, 14 = 7, 15 = 9.
- `standard-array`: 15, 14, 13, 12, 10, 8
- `rolled`: enter scores rolled at the table
- `house-72`: the old app's house rule, each score 8 to 18 adding up to exactly 72

From the command line: `dm build options --race half-elf --class rogue --background criminal` lists the choices, and `dm build character <campaign> <file.yaml>` builds from a file.

## Housekeeping and end of session

- **Campaign settings** (sidebar): rename, archive (hide) or delete a campaign.
- **Party tab:** the party at a glance (HP, AC, passive Perception, Insight and Investigation, XP), a long rest for everyone, and **Award XP or loot** split evenly. Each character opens to checks, attacks, spells, features, rests, level up, inventory, and **Edit, retire, copy or delete** (copy moves a character into another campaign, including the chat campaign).
- **End session** first asks what happened, the open threads, and up to three lore changes to propose. They go into the session summary and the lore delta.
- **Read-aloud text:** a scenario task can have `read_aloud` (text written for players). The task panel shows it first, and its 📣 pushes that instead of the DM's notes.
- **Table status file:** `campaigns/<id>/table-status.md` is rewritten on every event with the session, party HP, any fight, recent story and log. It isn't in git. If Claude can read this folder, it can follow the table without the browser.
