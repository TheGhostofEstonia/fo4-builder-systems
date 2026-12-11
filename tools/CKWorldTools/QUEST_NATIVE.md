# Native Quest Workshop authoring

For native item delivery, short walking escorts, timed defense and branching
message conversations, see [QUEST_PATTERNS.md](QUEST_PATTERNS.md). The `recipe`
command expands these patterns into the existing blueprint/build pipeline.

[The Last Delivery](projects/TheLastDelivery/README.md) is a complete quest built from a story pitch. Its blueprint combines an in-world starter, a loose vehicle mesh, a medical delivery, a walking escort and two persistent inventory outcomes.

`quest_native.py` turns an explicit quest blueprint into a native Fallout 4 ESP and compiled Papyrus scripts. An assistant can translate the user's instructions into a Workshop graph, resolve the native bindings, build the plugin, then open it in Creation Kit for further editing. No API key is needed.

This creates actual QUST, stage, objective, alias and VMAD data. It does not allocate records in a running editor. Publish while CK and Fallout 4 are closed; load the new plugin in CK afterward. New publication rejects existing files. Explicit `--replace-installed` builds and publications can update the same quest with hash checks and transactional backups.

## Fast workflow

Run from `Tools/CKWorldTools` with the installed Python:

```text
python quest_native.py from-graph --input workspace.ckquest --plugin MyQuest.esp --out blueprint.json
python quest_native.py build --input blueprint.json --out new-native-build
python quest_native.py publish --bundle new-native-build
python quest_native.py verify --bundle new-native-build --plugin "../../Data/MyQuest.esp"
```

1. `from-graph` reuses QuestAuthor's validated graph and generated stage fragments. It preserves stage/objective indices and declares required properties. Fill every `null` reference, assign objective target alias IDs, and add events before building. Graph edges remain planning links unless they contain explicit SetStage actions.
2. `build` checks record identities, duplicate indices, dangling targets, master dependencies and property types against installed plugins. It invokes the installed Bethesda compiler and emits the ESP only after all scripts compile. A failed build stays in a uniquely named `.pending-*` folder with compiler logs; Data remains untouched.
3. `publish` installs exactly the built ESP, its PEX files and editable PSC sources. It rejects existing destinations, a running CK/game, missing scripts, changed assets and escaped paths. It writes an installation receipt with hashes and backups. It does not enable the plugin in the game's load order.
4. In CK, choose **File > Data**, select the plugin and **Set as Active File**, then load it. Open **Character > Quest** in the Object Window, find the quest Editor ID, review its native tabs, and save. Close/reload the plugin and run `verify` against the saved ESP. This compares native data and reports changes; it is not a gameplay test.

For a complete editable example, use `projects/QuestGraphExamples/NativeWorkflow/blueprint.json`. Choose a new quest ID and plugin name for your own work. The supplied test plugin starts manually.

## Automatic Creation Kit commands

The assistant can operate the native editor with `quest_ck.py`, or the `quest_native.py ck` entry point. The commands use bounded Windows control messages and verify the installed executable, plugin/quest name and native control types. They need no accessibility provider and do not call private engine addresses.

```text
python quest_native.py ck status
python quest_native.py ck load --plugin MyQuest.esp
python quest_native.py ck open --quest MyQuest
python quest_native.py ck page --quest MyQuest --name "Quest Stages"
python quest_native.py ck snapshot --quest MyQuest
python quest_native.py ck compile --quest MyQuest --stage 10
python quest_native.py ck accept --quest MyQuest
python quest_native.py ck save --plugin MyQuest.esp
python quest_native.py ck reload --plugin MyQuest.esp
```

Open CK with the installed `CKWorldTools.exe` launcher first. `load` opens Data on its first call; after Data is visible, repeat `load` to select the exact file, set it active and load it. It clears the Data search so activation uses CK's original file list. `reload` uses the same two steps for the current saved plugin. Finish existing quest dialogs first. Loading a different active plugin and silently discarding edits are refused.

`open` expects **Character > Quest** to be selected in the Object Window. It filters by the exact Editor ID and opens that row with native left-button double-click messages. Page names are the native CK tab labels. `compile` expects the Quest Stages tab. `accept` commits the named quest dialog; `save` saves only when the expected plugin is active and quest dialogs are closed.

Actions that return `queued: true` have been submitted, not yet verified. Wait for CK to finish loading/compiling, inspect `status` and `snapshot`, then run `verify` after a save. Do not retry a queued command blindly. These commands were exercised against installed CK **1.11.137.0**; changed dialog layouts fail checks rather than guessing another control.

## Blueprint fields

| Field | Meaning |
| --- | --- |
| `schema` | `1` |
| `plugin` | New `.esp` basename |
| `masters` | Ordered full-plugin dependencies, starting with `Fallout4.esm`; defaults to that one master |
| `quest` | `editor_id`, `title`, `priority` (0â€“100), `type` (native CK type 0â€“14), `start_game_enabled`, `run_once` |
| `stages` | `index` (0â€“65534), optional `log`, `start`, `complete`, `fail`, and `code` (Papyrus stage body) |
| `objectives` | `index`, `text`, `targets` (existing alias IDs) |
| `aliases` | `id` (0â€“32767), `name`, `optional`, `fill` with `kind` and `form` |
| `properties` | Typed native fragment bindings; see below |
| `events` | Alias event â†’ stage bindings; see below |
| `contacts` | NPC appearance/placement and one or more stage-gated conversations |
| `actors` | Dedicated mortal enemy bases, persistent placements and required aliases |
| `props` | Model-backed ACTI, STAT, MISC or KEYM records, persistent exterior placements, optional objective aliases and on-activation quest starts |
| `kill_groups` | All-dead alias sets with active/destination stages |
| `rewards` | Stage, prerequisite stage, caps and base XP; paid once |
| `instructions` | Optional design notes |

Alias fill kinds are `reference` (placed reference) and `unique_actor` (NPC base record). Form values are integers in the **output plugin's master-index space**, never the current game load order. For example, with masters `["Fallout4.esm", "MyWorld.esp"]`, a record owned by MyWorld with local ID `0x1234` is `0x01001234` (decimal `16781876`) in this blueprint. Include each master's dependencies before it. The builder checks the record and its type. Engine PlayerRef is decimal `20` (`00000014`). Light masters (`.esl` files or ESL-flagged plugins, including Creation Club content) use the same master-index form: with masters `["Fallout4.esm", "ccOTMFO4001-Remnants.esl"]`, its keyword `0001E6` is `0x010001E6`. A light master owns only object IDs `000`–`FFF`, so the builder refuses a larger local ID for it.

Properties use `{ "name": "Alias_Guard", "type": "ReferenceAlias", "alias": 0 }` for this quest's alias, or `{ "name": "OpeningScene", "type": "Scene", "form": 12345 }` for an existing master record. Other supported object types are `ObjectReference`, `Actor`, `Quest`, `Form`, `GlobalVariable`, `Message` and `Location`. Custom Papyrus dependencies must be declared explicitly; compiler success does not prove a bound object's behavior.

## Events

```json
{"alias": 0, "event": "OnActivate", "requires_stage": 10, "stage": 20, "player_only": true}
```

Supported alias events: `OnActivate`, `OnTriggerEnter`, `OnDeath`, `OnContainerChanged`, `OnLocationChange`. They are generated as ordinary `ReferenceAlias` scripts and attached in the quest's native VMAD alias section. The event advances only a running quest at `requires_stage`, and only if the destination stage has not already run. A busy flag prevents re-entry during SetStage. One binding per event per alias is allowed.

`player_only` compares the triggering actor/reference, killer or new container to the player. It is unavailable for `OnLocationChange`; bind that event to the Player alias if player movement is intended. Add `"location": 127528` to an OnLocationChange binding to accept SanctuaryHillsLocation and its child locations only. The builder validates a nonzero LCTN form and binds a typed Location property on the alias script. Omitting this field retains the any-location behavior. Other events reject it. Item filters are not inferred.

A movement event does not fire just because the quest starts in its destination. In the starting fragment, use a typed Location property and `Game.GetPlayer().IsInLocation(Destination)` to advance immediately when already there. `blueprint-v4.json` shows both paths and activates the quest with `SetActive()` so its objectives can appear. This does not deselect other quests the player has selected.

Stage code is attached to native stage/log fragments. It does **not** run through `OnStageSet`, which would race native fragments. The generated source uses CK's fragment markers and remains editable in CK. Script names include a plugin/quest hash and respect Bethesda's 38-character compiler limit.

## Scope and evidence

This version creates one quest per new plugin, one log entry per stage, objective targets, reference/unique-actor aliases and the events listed above. It can bind existing scene/reference properties. The optional `contacts` workflow also creates NPCs, persistent placements, native greeting topics/responses, speaker/stage conditions and stage-on-response-end bindings. Full branching scenes, packages, collection/location aliases and Story Manager nodes remain outside this version. Continue those in CK. Existing graphical/native event-slot adapters remain available in the Workshop.

Each bundle retains the blueprint, compiled sources and logs, `manifest.json`, `expected-native.json`, and CK opening instructions. `inspect --plugin FILE` reads the real native records. `verify` reports changes after CK saves, including lost alias/fragment bindings. It treats fragment-map ordering and an explicit NONE alias voice type as equivalent to the original data. An install receipt can be rolled back through the existing `installation.rollback` helper only while files still match its hashes; CK edits are protected from rollback.

Native format checks use the local FO4 xEdit schema and actual Fallout4.esm VMAD data. Automated tests and compiler checks are separate from live CK and game validation; see `native-workflow-validation.json` for the recorded test status.


## Talk contacts and updates (December 2026)

The earlier `projects/QuestGraphExamples/NativeWorkflow/blueprint-v2.json` example is retained for comparison. It adds Elise in Sanctuary: a unique, essential woman inheriting the vanilla platinum-blonde `encMinutemenFaceF02b` appearance and FemaleEvenToned voice. She stands 96 units east of SanctuaryLocationCenterMarker. Objective 20 targets her. Activating her at stage 20 plays the vanilla voiced “Thank you.” response; native INFO `TIQS` sets stage 100 on response end. Proximity alone does not complete it. This is a short greeting conversation, not a four-choice dialogue wheel.

The `contacts` array has these fields:

| Field | Meaning |
| --- | --- |
| `editor_id`, `name` | Stable NPC identity and displayed name |
| `local_id` | First of four reserved IDs: NPC, placed actor, topic, response; keep stable between revisions |
| `alias` | A new quest alias ID, automatically filled with the placed actor |
| `appearance` | Fallout4.esm NPC whose traits/face/race/voice are inherited |
| `anchor`, `offset` | Persistent exterior reference and XYZ offset in game units (up to 512 per axis) |
| `shared_response` | Fallout4.esm INFO containing recorded response text; build checks matching voice audio exists |
| `requires_stage`, `stage` | Conversation eligibility stage and stage set after the response |

Only traits are inherited; donor scripts, factions and AI packages are not copied. The actor is neutral and remains at the placement unless disturbed. The donor's default outfit is used. Trait inheritance reuses vanilla face assets. Contact donors currently require Fallout4.esm as the sole master. Positions and appearance still need a game check; anchor proximity does not prove a collision-free placement.

```text
python quest_native.py lookup --signature NPC_ --query PlatinumBlond
python quest_native.py lookup --signature REFR --query SanctuaryLocationCenterMarker
python quest_native.py lookup --signature INFO --query "Thank you." --voice FemaleEvenToned --limit 20
python quest_native.py contact --input blueprint.json --spec elise.json --out blueprint-next.json
python quest_native.py build --input blueprint-next.json --out revision-next --replace-installed
python quest_native.py publish --bundle revision-next --replace-installed
python quest_native.py verify --bundle revision-next --plugin "../../Data/CKWTNativeWorkflow.esp"
```

`contact` adds a new contact or revises one by Editor ID. It refuses to change that contact's existing local/alias IDs and writes a new blueprint file. A spec is one object from the example's `contacts` array. Modify objective target IDs and texts in the blueprint as needed. `lookup` reads the installed vanilla master and English dialogue table; it does not depend on the running CK, game load order, or accessibility.

Replacement is deliberately explicit on **both** build and publish. Build records the installed plugin and script hashes plus `before-native.json`; publication rejects drift, missing baseline assets and changed bundle content. It also checks the quest's identity/master list and refuses a revision that removes existing companion records. Publication requires CK/game to be closed and uses the existing transactional receipt/rollback mechanism. Build revisions are retained. Completed Run Once quests remain complete in existing saves; use a fresh test session for the revised ending.

For this revision, start the quest at stage 10 in QASmoke, travel to Sanctuary, then follow **Talk to Elise in Sanctuary** and activate her. Check `getstage CKWTNativeWorkflow`: it should change from 20 to 100 only after she speaks. Before talking, merely approaching her should leave stage 20 unchanged. Her base Editor ID is `CKWTElise`, placed reference ID is `CKWTEliseRef` (local ID `000811`).

## Current example: Elise's raider assignment

`projects/QuestGraphExamples/NativeWorkflow/current-native-revision.json` identifies the installed revision. Version 4 retains **Trouble Across the Bridge**: talk to Elise (20), kill three raiders beyond Sanctuary's bridge (30), return to Elise (40), receive 100 caps and 100 base XP and finish (100). It adds safe shared event helpers and Sanctuary-aware startup. XP uses the game's normal player modifiers. The raiders stand around the vanilla Min01MinutemanStatueMarker02, beyond the bridge towards Red Rocket. They use dedicated copies of the level-one raider base; vanilla actors and factions are not edited.

The recipe `hunt-bridge-raiders.json` creates that entire pattern:

```text
python quest_native.py hunt --input projects/QuestGraphExamples/NativeWorkflow/blueprint-v2.json --spec projects/QuestGraphExamples/NativeWorkflow/hunt-bridge-raiders.json --out blueprint-next.json
python quest_native.py build --input blueprint-next.json --out build-next --replace-installed
python quest_native.py publish --bundle build-next --replace-installed
```

`hunt` revises an existing contact and upserts the recipe's combat/return/completion stages, corresponding objectives, actor placements, kill group and reward. Those three stages' code/logs are replaced by the recipe; other stages remain. Choose unoccupied stage/objective IDs for a new section. The assignment stage and its contact conversation must already exist. Reapplying the same recipe is idempotent. Actor local/alias identities remain stable. Output is always a new blueprint; record removal and installed-file drift are still blocked at publication.

Recipe fields: `id`, `contact`, `assignment_stage`, `combat_stage`, `return_stage`, `complete_stage`, `assignment_response`, `thanks_response`, `thanks_local_id`, `actors`, `objective`, `caps`, `xp`. Response IDs refer to vanilla voiced INFO records matching the contact's voice. The thanks ID is a new local INFO ID; preserve it on later revisions. Use `lookup` to find donors, persistent anchors and voiced lines. Assignment and thanks are activation-only greetings. This example reuses the recorded request “We've got to do something about these damn raiders.” and “Thank you.”; the quest objective specifies the bridge and enemies.

Each `actors` entry has `editor_id`, `name`, `local_id`, `alias`, `base`, `anchor`, `offset`. Local ID reserves an NPC base and the following ACHR. The `base` must be a direct, unscripted, mortal Fallout4.esm NPC without template chains. The writer copies its combat data, inventory, factions and AI, inherits its traits for vanilla face assets, removes respawning, and gives it its own name. Positions are offsets of at most 512 units per axis from a persistent exterior REFR. It creates a required `allow_dead` alias. All generated IDs, aliases and conversation stages are checked for collisions.

For hand-authored blueprints, contacts can replace the three legacy response fields with `dialogues`, a list of `{local_id, shared_response, requires_stage, stage}` objects. Every INFO has its own stable ID, exact speaker/stage conditions and native stage-on-end binding. Each contact may have one conversation per eligibility stage. Both forms remain supported.

`kill_groups` entries are `{id, aliases, requires_stage, stage}`. Each required actor alias must have `allow_dead: true` and belong to only one group. The compiler generates OnDeath and OnLoad checks on those aliases plus a check when the combat stage begins. All three entry points call one generated global helper taking the native `Quest` type; alias scripts never cast their owner to the generated fragment-script class. The old custom cast was implicated in a captured Fallout 4 1.11.240 load crash. The shared helper is compiled and included in the publication manifest like the bound scripts.

The helper reads all actors' actual `IsDead()` state, so duplicate notifications cannot inflate a counter and enemies killed before acceptance are credited. Missing aliases block completion. Simultaneous final deaths use the native idempotent SetStage operation; there is no polling timer or per-alias busy gate that can discard the final death. Existing OnDeath bindings on group members are rejected.

`rewards` entries are `{stage, requires_stage, caps, xp}`. The generated stage fragment checks the prerequisite stage and a saved one-time flag, awards caps with `Game.GetCaps()` and XP with `Game.RewardPlayerXP()`, then runs the authored stage code. Generated helper names start with `CKWT`; that property prefix is reserved. The raw blueprint remains editable for other quest structures.

See `projects/QuestGraphExamples/NativeWorkflow/PLAYTEST-RAIDERS.txt` for the short game check. Compiler, native readback and CK inspection are not gameplay verification. Use a fresh test session or a save from before this quest started: a previously completed Run Once quest stays completed, and running saves can retain old alias bindings.
