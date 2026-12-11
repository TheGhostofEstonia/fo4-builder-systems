# From a quest idea to a tested Fallout 4 plugin

Give Codex the premise, any characters or locations you care about, and what should change at each ending. Plain prose is enough. The assistant makes the creative adaptation explicit and writes the small project files. All compilation and playtesting runs locally. No API key, CK clicking, or hand-written per-ending Python is required.

## Choose the authoring path

- For an investigation, inspection trail, arbitration, or linear decision, copy [the Signal Ledger brief](projects/SignalLedger/brief.json). One to eight signs lead to a named speaker and one to nine choices. Findings appear in the journal. Each ending has its own journal entry and a physical inventory document. The compiler generates the native blueprint and an ending test for every choice. The default placement uses the tested Sanctuary road anchor. Set a verified vanilla exterior anchor, starting cell and XYZ offset to use a different location. Inspect placement when scenery changes.
- For bespoke behavior, use a Workshop blueprint and a sibling routes.json. [The Last Delivery](projects/TheLastDelivery/routes.json) shows an escort, physical handover, overnight wait, conversation and shared checkpoint. Its world objects and NPCs are referenced by EditorID. Keep published stage numbers, local IDs and aliases stable. The compact brief assigns these by position, so use the expanded blueprint for revisions that reorder or remove existing elements.
- To combine existing patterns, add recipes.json, an array of Workshop recipe objects applied in order. Supply routes.json for the composed result. Delivery, escort, timed defense and conversation recipes use the native format. Hunt uses an object with kind set to hunt and spec containing the hunt recipe. The base blueprint supplies the contact. Run catalog for the actual examples. Native events, kill groups and location changes retain their Workshop semantics. The linked fixtures specify the data each recipe needs. [Pattern reference](QUEST_PATTERNS.md)
- [Hold the Relay](projects/RelayWatch) shows a composed timed defense. Its two tests operate the alarm, simulate the attacker or mechanic dying, and observe success or failure in Fallout.

For investigations with optional evidence or locations that change after a decision, see [Evidence and world changes](QUEST_PATTERNS.md#evidence-and-world-changes). [The Flood Mark](projects/FloodMark) is a complete editable example. Start at its pump closure notice on the Sanctuary road. The gauge, shift log and water sample are independent findings. Filing at the clerk's stand commits the decision.

## Commands

From the Fallout 4 directory, use Python on Windows.

    python Tools/CKWorldTools/quest_workflow.py doctor
    python Tools/CKWorldTools/quest_workflow.py catalog
    python Tools/CKWorldTools/quest_workflow.py check Tools/CKWorldTools/projects/SignalLedger
    python Tools/CKWorldTools/quest_workflow.py run Tools/CKWorldTools/projects/SignalLedger
    python Tools/CKWorldTools/quest_workflow.py run Tools/CKWorldTools/projects/TheLastDelivery
    python Tools/CKWorldTools/quest_workflow.py run Tools/CKWorldTools/projects/FloodMark
    python Tools/CKWorldTools/quest_workflow.py run Tools/CKWorldTools/projects/ReturnRun

## Let an FX cue decide the next objective

[After the Flash](projects/AfterTheFlash/blueprint.json) connects the existing **Ignition and Blowout** console to a journal decision. On the southern floor of UPTAssetTest, activate **Burn Bay Inspection Sheet** beside the ignition console. The shutoff ending sends you to the cooling-line gauge stand. The explosion ending sends you to the blowout evidence case.

Bind a reference alias to the placed ignition controller. Add an entry to the blueprint's **fx_cues** list with **alias**, **requires_stage**, **shutoff_stage**, and **uninterrupted_stage**. On entering the required stage, the quest subscribes to that controller's **BranchFinished** Papyrus event. The controller sends the selected outcome after the ending clears. Only the matching quest stage and sender can advance the quest. Use ordinary stage fragments to complete the old objective and display the new one. The two stages are available to later quests through the existing outcome system.

A quest prop placement can use **interior_cell** (the cell's FormID in the blueprint master table) and **position** (cell-local XYZ) to put its sign or inspection target in a master interior. Test routes can use **use_alias** to operate a master's placed switch as the player. **reload_stage** saves and reloads the route before checking the specified stage. Follow it with **observe** to verify the journal flags after load. [Example routes](projects/AfterTheFlash/routes.json)

## Carry a decision into another quest

Place an activator with `outcome_start` in the later quest. Give it the earlier plugin filename, quest EditorID (`quest`), numeric plugin-local quest FormID (`local_id`) and a `branches` list. Each branch maps a completed earlier stage (`when_done`) to an entry stage (`start_stage`). Choose earlier stages that represent mutually exclusive decisions. Keep the source filename, FormID and stage meanings stable across revisions. The builder checks them against the installed source plugin. At play time the activator reads the stages from the player's save. It starts the later quest once, when exactly one stage matches. If the source is missing, unfinished or ambiguous, the assignment stays pending and the player can return later. [Example activator](projects/ReturnRun/blueprint.json)

To replay both histories, give the later route suite a stage-zero checkpoint and a `history` object. Set `project` to the earlier sibling project and map each later route name to an earlier route name in `routes`. The suites must share a starting cell. Each project can name its predecessor, down to a standalone suite. Cover each bound earlier outcome. The runner plays the earlier route, saves and reloads, rechecks the ending and its final inventory assertions, then plays the later route. [Example route mapping](projects/ReturnRun/routes.json)

For decisions that span several quests, use an ordered `sources` list of quest identities in the starter. Supply one stage per source, in the same order, in each branch's `when_done` list. All stages must match the same row. An incomplete history, an unlisted combination, or conflicting outcomes in one source leaves the assignment pending. The campaign runner plays the mapped routes oldest first, saves the completed history, reloads it and rechecks every earlier ending before playing the new job. [Three-quest example](projects/TwoOnTheBill/routes.json)

To bring back an existing speaker, declare the plugin that owns their persistent actor reference as a master and bind an optional reference alias to that placed actor. Put its ID in the starter’s `bind_speakers` list. At admission the starter looks up each original actor by master and local ID, starts the quest and fills its speaker aliases before offering a job. Address the alias in `conversations` and objective targets. A test step such as `{"talk":"Ward"}` reads the live alias and activates that actor as the player. Follow it with a `menu` assertion on the dialogue and job button. [Ward and Ivo's conversations](projects/TwoOnTheBill/blueprint.json)

## Build and installation

Use build for an editable compiled bundle without launching the game. Use run --install when the player should keep the verified quest enabled. A plain run temporarily stages the quest, tests it and restores the previous installation. New runs use unique evidence directories under test-output. Use --out for an explicit new directory or --bundle for an exact previously compiled revision. The runner also discovers matching project builds and caches successful bundle paths. A different installed revision requires --replace-installed and the native publisher's unchanged-baseline checks. Building, testing and installing use the same local game installation.

## What the playtest checks

A suite names the initial cell, intro steps, checkpoint stage and routes. Each route names a terminal stage and its ordered steps. The suite must cover every stage marked complete or fail in the blueprint. Mark all intended terminal stages in the blueprint. Declare initial_stage for a quest that starts automatically. Multiple paths to the same ending can have separate route names.

For a pure dialogue tree, replace the routes array with `"derive": "conversations"`. An optional checks object maps terminal stage numbers (as strings) to additional assertion steps. The runner enumerates every visible choice path from the checkpoint, including different paths to the same ending. It reports the first stage that requires a non-dialogue interaction so the author can supply explicit steps.

| Step | Observable behavior |
| --- | --- |
| activate | Moves the player to a named quest reference and activates it as PlayerRef. |
| menu, optional button | Matches visible body text and selects the exact button label. Omitting button acknowledges the first option. |
| stage, optional timeout | Waits for that stage in the game. Optional accelerate advances the disposable game's clock during the wait. |
| item, owner, count | Checks inventory for the exact quest item on Player or a named reference. Use zero to check absence. |
| near, radius | Measures the distance in game units between two references. |
| world, enabled, optional attached | Checks the live enabled flag of a named quest prop. Set attached to verify whether a 3D model is actually present in the loaded area. |
| observe | Uses quest_test JSON-pointer assertions on a live snapshot, such as a skipped fallback stage or a failed objective. |
| travel | Moves the player to a named cell to exercise location triggers. Follow with an observed stage or state. |
| defeat or supply | Simulates a quest-owned actor's death or supplies a named quest item and count. Follow with a state or inventory check. |

The runner saves once before the decision and reloads that save between routes. A failed branch assertion stays in the summary while the other routes run from the checkpoint. A lost session or an invalid checkpoint stops the run. The runner checks the restored stage, terminal state and exclusivity, and records the actual dialog, inventory or distance observations. A failed quest can also report IsCompleted() in Fallout 4. Use the failed terminal stage, a stopped quest and a specific consequence such as a failed journal objective to distinguish the loss. The runner never advances quest stages to pass a playtest. Add a normal-control or visual check for aiming, accessibility, voice performance or scene composition when the pitch depends on those details.

## Game session and recovery

This installation uses Fallout 4 1.11.240, F4SE, the Workshop runtime bundle and local DevBench. doctor checks for the installed tools or matching staged binaries in the local roadmap checkout. CKWT_QA_TOOLS overrides that checkout root. The optional physics probe is used for distance measurements. The F4SE session owns a fresh character, private save folder and temporary INI settings. The workflow snapshots the player's plugin lists before publishing temporary ESPs. It pins the test files in the disposable INIs and restores the snapshotted lists after removing the temporary assets. This handles engine rewrites while Vortex is running. The normal player needs only the finished quest assets and their ordinary masters.

An already running Fallout session is left alone. CK must be closed when publishing different game files. An exact installed build can be tested with CK open. Interrupted runs record their recovery path. After the test game exits, use the following command with that path.

    python Tools/CKWorldTools/quest_workflow.py recover "PATH_TO_RUN"

endings.json is the compact branch summary. route-*.json files hold the supporting observations, session.json records restoration and result.json marks a completed workflow. A partial or failed run retains its evidence. Test saves are archived with the run.

