# Canon model

The repo holds three layers. Each layer has one job.

| Layer | Folder | What it holds | Who changes it |
|---|---|---|---|
| Canon | `world/` | Setting, regions, NPCs: who they are, their history, their relationships, how they would react to things | Approved lore deltas only |
| Content | `scenarios/` | Adventure modules: situations, tasks, NPC templates | Authoring |
| Campaign | `campaigns/<name>/` | What happened in one group's game: party, flags, NPC status, scenario progress, session logs | That campaign's DM |

## The rule

**Outcomes belong to the campaign. Revealed truths belong to canon.**

If Bob dies in the chat campaign, Bob is dead in `campaigns/chat/campaign.yaml` only. Bob is still alive in canon and in every other campaign.

If play reveals something about who Bob *is*, that becomes canon. For example, Anna is devastated by Bob's death, which reveals a relationship nobody knew about. Canon gets the relationship and the conditional reaction:

```yaml
# world/npcs/anna.yaml
relationships:
  - with: bob
    bond: Childhood friends from the Sailor's Quarter; Bob once took a beating covering for her.
    public: false
    reactions:
      on_death: Devastated. Withdraws for days, then quietly starts asking who was responsible.
    source: campaigns/chat/sessions/0003.md
```

Now if Bob dies in any future campaign, Anna reacts the same way.

## Test for promoting a fact to canon

Ask: "Would this still be true if the session had gone differently?"

- Yes → canon (a backstory, a relationship, a secret, a place, a custom, a conditional reaction).
- No → campaign state (a death, a defeat, an alliance made, an item taken, a door opened).

Write reactions as conditionals ("if X dies", "if betrayed") so they stay true in every campaign.

## How changes reach canon

1. At the end of a session, the DM (Claude in chat, or Aevix at the table) writes a lore delta to `campaigns/<name>/lore-deltas/NNNN.yaml` with status `proposed`.
2. Aevix approves or rejects each delta.
3. Approved changes are applied to `world/` and the delta is marked `applied`.
4. `tools/validate.py` must pass before anything merges.

## Conflicts

If two campaigns reveal contradictory truths (Anna loves Bob in one, never met him in another), the first applied delta wins. The later campaign must reconcile with canon or Aevix must explicitly override.
