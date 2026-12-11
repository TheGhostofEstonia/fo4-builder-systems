# Quest Workshop assistant authoring

For a pitch that needs a playable plugin and in-game proof of each ending, use the [quest workflow](QUEST_WORKFLOW.md). It builds on the native components below and manages the test game, shared checkpoint and recovery.

Native delivery, walking escort, timed defense and branching message-menu
recipes are available through `quest_native.py recipe --input BASE --spec RECIPE
--out NEW_BLUEPRINT`; see [QUEST_PATTERNS.md](QUEST_PATTERNS.md) and the
`projects/QuestGraphExamples/NativePatterns` fixtures. Menus are actual native
player choices; four-option dialogue wheel/scenes remain a separate feature.

For a complete Claude onboarding and extension guide, read [CLAUDE-QUEST-WORKSHOP.txt](CLAUDE-QUEST-WORKSHOP.txt). It includes the current quest, commands, module ownership, crash regression, test procedure and proposed next capabilities. Recheck the project's revision pointer before using historical paths.

Use this interface when the user asks an assistant to create or revise a Fallout 4 quest. The installed tool is `D:\SteamLibrary\steamapps\common\Fallout 4\Tools\CKWorldTools\QuestAuthor.exe`. It shares the workshop's C++ graph, outline, numbering, refactor and fragment generators. It needs no API key or running Creation Kit.

The assistant interprets the user's natural-language instructions and writes an outline or task list. QuestAuthor consumes those explicit instructions; it is not itself a language model. Results are editable authoring projects. **Native authoring is now available through `quest_native.py`**: it creates a real ESP with quest records, stages, objectives, aliases, compiled fragments and alias event bindings. See [QUEST_NATIVE.md](QUEST_NATIVE.md) for the build, publish and CK readback workflow. Native one-response talk contacts now support NPC appearance inheritance, placement, objective targets, voice reuse and stage-on-dialogue-end. Full branching scenes remain separate CK work.

## Working procedure

1. Establish the quest Editor ID, premise, objectives, meaningful choices and success/failure rules from the user's request. Use existing supplied names and records. If native records are unknown, use clearly documented draft binding names and list the assignments needed.
2. For an existing quest, use the saved `.ckquest` as `--base`. Run `inspect` first. The tool reads saved files; unsaved CK/graph state is not visible to it. Preserve the source revision.
3. Run `syntax` to obtain the exact outline grammar and example as JSON. Write UTF-8 outline text for branching quests, or plain task titles for linear sequences. All generated stage links are planning links; `setstage` is an explicit action.
4. Build into a NEW revision directory. Read `report.json`, `authoring-review.txt` and `native-checklist.txt`. Resolve errors and review warnings. For a known typed dependency, create the corresponding alias/scene/reference property declaration in the graph; do not pretend arbitrary condition/custom source dependencies can be inferred.
5. Add dialogue drafts or design notes with `card`; use `annotate` to revise a node's title or text. Use `refactor` for index or binding changes, which also updates known typed/source references. An arbitrary text edit is not a rename operation.
6. For NPC additions, use `quest_native.py lookup` to resolve donor appearance/voice, anchor and response records; use `contact` to write the next blueprint revision. Keep contact form/alias IDs stable. For native delivery, run `quest_native.py from-graph`, resolve explicit alias/reference/property assignments, add events, then build and publish a new plugin with the native workflow. Deliver both graph and native bundle paths. Open the matching named quest, then Quest Workbench > Open visual graph > Open `workspace.ckquest`. The author can continue with normal visual tools.
7. When runtime correctness matters, use the installed Bethesda preflight/CK compiler and a live save/reopen/game test. `valid: true` means graph and generated dependency validation; it does not mean compiler or gameplay success.

## Commands

Options are unique `--name value` pairs. Paths can contain spaces. Use process argument arrays; do not concatenate user text into shell commands. Write multiline instructions to files.

```text
QuestAuthor help
QuestAuthor syntax
QuestAuthor inspect --input workspace.ckquest
QuestAuthor outline --quest MyQuest --input outline.txt --out revision1
QuestAuthor outline --base revision1/workspace.ckquest --input extension.txt --out revision2
QuestAuthor sequence --quest MyQuest --input tasks.txt --out revision1 --stage 10 --objective 10 --spacing 10 --success true --failure false
QuestAuthor block --base revision1/workspace.ckquest --input section.ckquest --prefix Chapter2_ --stage 100 --objective 100 --spacing 10 --out revision2
QuestAuthor refactor --base revision1/workspace.ckquest --node 12 --kind alias --value StationGuard --out revision2
QuestAuthor refactor --base revision1/workspace.ckquest --node 1 --kind stage --value 100 --out revision2
QuestAuthor card --base revision1/workspace.ckquest --kind dialogue --title "Guard greeting" --input greeting.txt --stage 10 --out revision2
QuestAuthor card --base revision1/workspace.ckquest --kind note --title "Native event setup" --input setup.txt --out revision2
QuestAuthor annotate --base revision1/workspace.ckquest --node 12 --title "New title" --input body.txt --out revision2
QuestAuthor export --input workspace.ckquest --out handoff
```

`--quest` and `--base` are mutually exclusive. Sequence endings are quest-wide: success completes the quest; failure fails all objectives and stops it. Use `--success false --failure false` for an intermediate chapter. Refactor kinds are `stage`, `objective`, `alias`, `property`. `--node` is the graph ID returned by inspect, not the native stage/objective index. `card --stage` takes the native stage index and creates a Data link for planning, not a runtime event. Card kinds are `dialogue` and `note`.

## Bundle and return contract

Successful writes return one JSON object with `ok`, `quest`, `workspace` and `report`. Exit 0 means the command succeeded. Exit 1 means invalid input, I/O failure or refused operation; stdout supplies `ok: false` and an error. Exit 2 supplies a graph report with validation errors and creates no output bundle. `inspect` also returns exit 2 for invalid graphs.

Each bundle includes:

- `workspace.ckquest`: editable graph with stable IDs.
- `report.json`: schema 1; full node/edge inventory, graph and quest-wide property diagnostics, generated fragments, typed property dependencies, source-line-to-node mapping and manual dependency node IDs.
- `native-checklist.txt`: CK records and assignments to complete.
- `stage-<index>.papyrus.txt`: source snippets for stages containing explicit actions. These are not standalone script files.
- `authoring-review.txt`: build/refactor/import review notes; raw numeric references and ambiguous source ownership remain manual review items.
- `authoring-input.txt`: original outline, task list or new card body when supplied.
- `OPEN-IN-WORKSHOP.txt`: handoff instructions.

The output parent directory must exist and the destination directory must not exist. Writes use a temporary sibling directory and publish only after completion. No existing revision is overwritten. Inputs are bounded UTF-8; BOM is accepted for instruction text. Graph payload limit is 8 MiB; combined generated source is limited to 8 Mi characters. Graph validation and cross-stage property type errors block export. Warnings are retained for review. Existing limits for outlines, blocks and fragment expansion still apply.

## User-friendly entry points

The graph's **Find tools...** button and **Ctrl+K** open a searchable task list with descriptions. Search for `branch`, `stage`, `reuse`, `export` or `assistant`. Rescue/escort, investigation and journey/defense starters open editable task builders. Enter opens the selected tool; Escape closes the launcher.

The outline builder has **Load outline...** and **Save outline...** for UTF-8 instruction files. Loading changes the outline editor only; Check and Apply remain explicit. Existing graph clipboard paste opens the reviewed block importer.

## Native hunt quests without editor clicking

For requests such as “ask the player to kill these enemies, return, then pay caps and XP”, use `quest_native.py hunt --input BLUEPRINT --spec RECIPE --out NEW_BLUEPRINT`. It generates the actor records/aliases, two conversations, objectives, all-dead event wiring and one-time rewards. Then use `build`, `publish` and `verify`. Installed updates require `--replace-installed` on build and publish and retain transactional rollback receipts. No CK/computer-use automation is needed to author or compile the pattern.

Start from `projects/QuestGraphExamples/NativeWorkflow/hunt-bridge-raiders.json`; consult `QUEST_NATIVE.md` for field contracts. The current installed revision is recorded in that project's `current-native-revision.json`. Preserve NPC, reference, INFO and alias IDs when revising a quest. The recipe replaces the selected combat/return/completion stages and objectives, so inspect their existing contents before choosing those indices. Use `lookup` for verified donor/anchor/voice records. Stage-specific conversations use native response-end bindings, and kill groups count actual dead actors rather than incrementing counters. Distinguish compiler/record/CK checks from the user's in-game verification.

For destination objectives, bind `Location` properties, add the destination form as `location` on the Player's OnLocationChange event, and check `IsInLocation` in the starting fragment as well. This handles quests started inside their destination. Do not have alias callbacks cast to generated fragment-script types; the encounter generator owns a shared global helper accepting native `Quest`. Test both main-menu QASmoke -> start quest -> Sanctuary and starting the quest while already in Sanctuary. Keep results separate from compile success.
