# Shared Claude and Codex quest tools

`quest_assistant.py` exposes the same local Python operations through a command line and a standard stdio MCP server. It uses `quest_native.py` for record validation, compilation, installed-record inspection and transactional publication. There is no model API key, mandatory cloud dependency, network listener, or required MCP Python SDK. Existing native commands remain available.

The included [MCP configuration example](quest-assistant.mcp.example.json) is ready for this installation. It launches `C:\Python314\python.exe` and confines source files and outputs to `Tools\CKWorldTools\projects`. Copy its server entry into a client's MCP configuration only when configuring that client; this work has not changed Claude or Codex settings. For a different computer, change the executable and absolute paths. For a narrower project, set `--project-root` to that project's existing directory.

The adapter implements the MCP [stdio transport](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports), [initialization lifecycle](https://modelcontextprotocol.io/specification/2025-03-26/basic/lifecycle), and [tool messages](https://modelcontextprotocol.io/specification/2025-03-26/server/tools) for protocol `2025-03-26`. Messages are UTF-8 JSON separated by newlines. Stdout carries protocol messages only; diagnostic output goes to stderr. A client proposing another version receives the supported version during negotiation. Tools are available after `notifications/initialized`. This transport does not expose a socket or arbitrary Python/shell execution.

## What you can do

| Task | Entry point |
| --- | --- |
| Read a quest's authored data or its actual installed records | `quest_inspect_blueprint`, `quest_inspect_plugin` |
| Change objectives, text, rewards, dialogue gates or placements while retaining IDs | `quest_preview_patch`, then `quest_apply_patch` |
| Add item delivery, escort, defense, branching choices or a threshold investigation | `quest_recipe`; the existing hunt recipe remains available through `quest_native.py hunt` |
| Stage a physical change to a location | Use the `world_changes` blueprint collection, keyed by stage, and verify it with a `world` route assertion. |
| Compile a new bundle, review it, install it and compare installed results | `quest_build`, `quest_inspect_bundle`, `quest_publish`, `quest_verify` |
| Inspect the running quest's stage, objectives, actors, location and inventory | `quest_runtime_configure`, `quest_runtime_capabilities`, `quest_runtime_inspect` |
| Run a named case and retain observed pass/fail evidence | `quest_test_run`; see [QUEST_TESTING.txt](QUEST_TESTING.txt) |

The assistant translates the requested change into explicit data. These tools validate and execute that data; they do not infer missing native references, arbitrary Papyrus dependencies, scenes or game rules.

## Command line

From `Tools\CKWorldTools`:

```powershell
python quest_assistant.py tools
python quest_assistant.py --project-root projects call quest_inspect_blueprint --args quest-assistant.inspect.example.json
python quest_assistant.py --project-root projects mcp
```

`call TOOL --args FILE` reads a UTF-8 JSON object with the same argument schema that the MCP tool uses. `tools` prints all schemas. Relative tool paths resolve under `--project-root`, not the caller's current directory. Argument files themselves can be anywhere. Plugin inspection accepts an installed bare plugin name, an absolute plugin path under Data, or a plugin path under the project root. Other source and output paths must remain inside the project; resolved paths outside that root and authoring outputs inside Data are rejected.

Exit 0 means success, 1 means invalid input or a refused/failed operation, and 2 means a returned verification/test result was unsuccessful. Runtime unavailability and tests that are blocked, incomplete, failed or errored are unsuccessful results, not gameplay evidence.

## Review and apply a small revision

1. Call `quest_inspect_blueprint` with `{"input":"QuestGraphExamples/NativeWorkflow/blueprint-v4.json"}`. For current work, first read that project's `current-native-revision.json` and select the source it identifies; the v4 filename is only an example.
2. Keep the returned `sha256`. Create a patch using the format below, or the supplied [patch example](quest-assistant.patch.example.json).
3. Call `quest_preview_patch` with `input`, `patch` and `expected_sha256`. The result includes field-level `changes`, the proposed blueprint, and the proposed output hash. Preview writes nothing. It validates blueprint types and references between authored entities through the native generator; it does not compile or resolve installed master records.
4. Call `quest_apply_patch` with those same arguments and a fresh `out` path. It checks the source hash again and atomically creates a new revision. The source remains intact; an existing destination is never replaced.
5. Call `quest_build` with the new `input`, a new bundle directory `out`, the new revision's `sha256`, and `replace_installed:true` for an installed quest update. Build resolves native references and runs Bethesda's compiler. Review its manifest and expected native records. `quest_inspect_bundle` returns those records and `manifest_sha256` for an existing bundle.
6. With CK and Fallout 4 closed, call `quest_publish` with `bundle`, `expected_manifest_sha256`, and the same explicit replacement flag. The existing native publisher retains baseline file hashes, content/record validation, path checks and its transactional receipt. It refuses installed-file drift and does not change load order.
7. Call `quest_verify` with `bundle` and `plugin`. It compares native semantics and all published asset hashes. CK recompiled scripts may have different bytes even when native semantics match; the report keeps these findings separate. Record actual CK/game checks separately.

Example arguments for a preview (replace the hash with the inspected hash):

```json
{
  "input": "QuestGraphExamples/NativeWorkflow/blueprint-v4.json",
  "expected_sha256": "REPLACE_WITH_INSPECTED_SHA256",
  "patch": {
    "schema": 1,
    "operations": [
      {"op":"update","collection":"objectives","key":{"index":30},"values":{"text":"Defeat the raiders beyond Sanctuary's bridge"}},
      {"op":"update","collection":"rewards","key":{"stage":100},"values":{"caps":150}}
    ]
  }
}
```

The resulting diff identifies `objectives[index=30].text` and `rewards[stage=100].caps`, showing their before/after values. Reordering an array does not create false edits. This is a semantic blueprint comparison, not a byte diff of an ESP.

## Patch format

The patch has `schema:1`, an `operations` array, optional `quest` changes, and optional `instructions` text. Quest changes may include `title`, `priority`, `type`, `start_game_enabled`, and `run_once`. Plugin identity, ordered masters, quest Editor ID, existing entities and their record/alias IDs remain stable.

Each operation is `{op,collection,key,values}`. `update` requires an existing entity. `add` requires an unused key. `upsert` updates an existing entity or adds a new one. `values` contains only the fields to change; other fields are preserved. All operations are evaluated in memory and the complete result is validated before any file is created. For optional flags, set their explicit false value. Deletion and renumbering are intentionally outside this revision interface.

| Collection | Stable key |
| --- | --- |
| `stages`, `objectives` | `{"index":30}` |
| `aliases` | `{"id":0}` |
| `properties` | `{"name":"SanctuaryLocation"}` |
| `events` | `{"alias":0,"event":"OnLocationChange"}` |
| `contacts`, `actors` | `{"editor_id":"CKWTElise"}` |
| `kill_groups`, `deliveries`, `escorts`, `defenses`, `conversations` | `{"id":"PatternName"}` |
| `rewards` | `{"stage":100}` |
| `dialogues` | `{"local_id":2067}` plus `contact:"CKWTElise"` |
| conversation `nodes` | `{"local_id":2200}` plus `conversation:"ConversationId"` |

Contact and actor `local_id` and `alias` values cannot change. Alias names and property names/types also remain stable because generated Papyrus can refer to them. Contact dialogues and conversation nodes use their own operations; replacing their entire arrays is rejected. For a new parent and children, add the parent first without its nested array, then add its children in the same patch. Legacy single-response contacts are promoted to `dialogues` when needed while retaining the original INFO ID (`local_id + 3`).

An event can update its stage/filter fields, while its `(alias,event)` pair stays fixed. All integer keys must be JSON integers, not strings or booleans. Unknown fields, duplicate keys/IDs, unbound stage/alias references and invalid native field types fail validation. Source hashes are byte hashes: even a concurrent formatting edit requires another inspection.

Raw stage code is still Papyrus text, and patching does not pretend to rewrite arbitrary numeric references inside that code. Review authored code when changing logic. Compilation and native-reference validation still happen at build time.

## Recipes and runtime evidence

`quest_recipe` calls `quest_patterns.expand_recipe(blueprint,spec)`. Its `spec` has `kind` (`delivery`, `escort`, `defense`, `conversation` or `investigation`), `pattern`, and optional supporting authored arrays. It returns a semantic preview by default. Supplying a new `out` writes a revision after the same stable-ID and source-hash checks. See the patterns documentation for exact behavior and fields.

`quest_runtime_capabilities` and `quest_runtime_inspect` call the separate local runtime module. `quest_runtime_configure` registers the selected validated blueprint with that module. A missing or incompatible bridge is returned as unavailable; the adapter never substitutes a file blueprint for observed game state. No runtime package is silently installed and no game is launched by this adapter.

`quest_test_run` calls `quest_test.run(spec_path,out_dir,allow_actions=False)` and writes evidence to a new report directory. Its arguments are `spec`, `out`, and optional `allow_actions`. Runtime actions stay disabled unless the caller explicitly passes `allow_actions:true`; the runner and runtime bridge apply their own session and capability guards. Only a `passed` report is returned as `ok:true`. The runner's observations, not command acknowledgements, determine assertion results.

Test specs can declare `requires_capabilities:["experience"]`; the runner supports `experience` and `reward_flags`, checks action support automatically, and blocks before mutation when a required capability or the service is unavailable. Private reward flags currently remain unavailable. A delivery setup step uses `{"kind":"supply_delivery","id":"Medicine"}` for a registered pattern: it adds that pattern's exact declared item/count to the player and accepts no arbitrary item or quantity. The real transfer is proved separately by `/deliveries/Medicine/player_count` and `recipient_count` observations.

The runtime service bundle sequence is separate from quest revisions. Runtime `bundle-v10` and escort `build-escort-live-v7` are installed; Elise remains v4. The v10 service adds scoped `reset_quest`, owned-actor `evaluate_alias`, and `stopped`/`current_package`/`current_scene` observations. The corrected escort v7 passed arrival, objective completion and one-time rewards. Reset cleared native quest state; the Run Once quest correctly retained its already-run restriction and refused restart. Replay requires a repeatable quest and has not been live verified. Read [native/quest_runtime/README.md](native/quest_runtime/README.md) and `test-output/quest-system-20261201-final/quest-system-delivery.json` for receipts and separate case results. Conversation postponement remains unverified. Temporary fixture enablement and logging were selectively cleaned up after the game closed; runtime v10 and Elise remain enabled. The evidence index links the cleanup receipt and final installed-file hash proof.

## Automation limits

The adapter does not launch the game, choose the initial game session, install the runtime service implicitly, or configure a Claude/Codex client. The live bridge targets Fallout 4 1.11.240 with F4SE 0.7.9. It requires its independently installed/enabled service and a registered quest. File inspection and compilation work without a running game.

The runner's mutation steps are limited to declared quest actions: stage changes, nonfriendly enemy kills, travel to owned aliases, contact activation, declared delivery supply, and (with runtime v10) quest reset and owned-actor package reevaluation. An explicit disposable token bound to the exact registered quest is required. The bridge accepts an observed new game or the initial main-menu COC path with a live heartbeat and no observed save/load/revert history. Save/load/revert, including autosaves, invalidates the token. Reset is explicit and only resets quest progression; inventory, caps/XP, actor life and position remain unchanged. Full generated-script guard reset requires rebuilt quest scripts with the new reset handlers; older installed example bundles and Elise v4 lack them. A timed-out action is never retried automatically.

Activation does not select message-menu buttons or a dialogue-wheel response. Branching conversations currently use native message choices, not a fully voiced four-choice dialogue wheel or scene system. No tool here promises automated choice selection, combat play, camera inspection, animation/voice checks, collision review or arbitrary game-console commands. Teleporting proves the configured arrival behavior, not a traversable player route; supplying items proves inventory-event and transfer behavior, not the collection route. Snapshots are sampled sequential observations, not an atomic pause of the game. Keep manual/CK/game observations distinct from unit tests and compiler success.

## Focused regression commands

Run after all requested features are built:

```powershell
python -m unittest discover -s tests -p test_quest_patch.py
python -m unittest discover -s tests -p test_quest_assistant.py
```

These use temporary project files and mocked publication/runtime entry points. They do not install assets, change load order, open CK or launch Fallout 4. Native pipeline, pattern, compiler and game checks are separate.

On 2026-12-01, all 9 patch tests and 13 assistant tests passed after the combined implementation gate opened. The real subprocess smoke harness also passed MCP initialize/list/inspect/preview/apply and CLI inspect/preview/apply, producing identical revision bytes with two expected semantic edits and an unchanged source. Evidence is in `test-output/quest-system-20261201-assistant/validation.json` and adjacent logs. This exercised temporary revisions only; it did not publish assets or establish gameplay behavior.

To repeat the process integration, create a new evidence directory, then run `python tests/quest_assistant_smoke.py NEW_EVIDENCE_DIRECTORY`.
