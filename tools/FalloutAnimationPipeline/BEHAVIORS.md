# Behavior graph workflow

The **Behavior subgraphs** tab builds a root graph, core graph, character descriptor, project file, skeleton and animation folder. It packs the four generated XML documents to little-endian x64 Havok 2014.1 and unpacks separate copies to compare every serialized field and object reference.

The linked-core mode has played the demo animations in game, including automatic Wave-to-Idle completion. Publication requires CK clip/file/binding coverage plus fresh runtime state, playback-clock and one-shot completion evidence. Native MT subgraph selection remains experimental. This creates a small animation test graph; production combat, locomotion and AI still need their own integration.

## Normal workflow: one saved project

1. Launch **Launch Animation Pipeline.cmd** and open **Behavior subgraphs**.
2. Choose **New project**, or select an existing project and **Edit clips**. Add FBX or HKX files. Keep **Linked core (tested)** for new projects. Put the default clip first; set loops or a one-shot's return state in the form. Save.
3. Choose **Build & check**. It converts FBXs, builds and checks the HKX bundle, stages the separate test actor, compiles its script and generates CK metadata. All receipt paths are carried between steps automatically.
4. Choose **Open project report** for the linked results and remaining checks. **Build & test** also runs a bounded game probe with profile restoration; **Stop** cancels CK generation or closes only the test game it launched.
5. Use **Publish checked project** only after all checks pass. Edited source clips, skeletons, settings or pipeline files invalidate the previous result. Visual pose quality still needs review in game.

The editor retains advanced settings and custom event names. Its actor-action defaults are test-harness bindings; they do not generate production combat or AI behavior. The staged test actor currently supports `human_third`. Other skeleton profiles can build graph files through the advanced builder, but need their own Race/mesh integration.

Unchanged conversions, graph builds, test bindings and CK metadata are reused only after checking their content hashes. Changed or missing outputs rebuild automatically. Runtime evidence is always captured again by **Build & test**. Each run keeps its own HTML/JSON report under `<output>/runs/`; `<output>/latest-run.json` points to the newest result.

The **Advanced** toggle retains individual operations for diagnosis; normal use does not require selecting build receipts, plan files or metadata reports manually.

The tool can live outside the game directory. Set `game_directory` in `config.json` to the installed Fallout 4 folder; project outputs stay beside the pipeline or in the project's chosen output directory. The configured PyNifly reader also determines its add-on directory, so moving the tool does not require a matching sibling folder layout.

## Walking and resetting

Use **Build walking example** to generate the two-turn walking source and select its behavior project. **Build & test** checks real actor travel, heading changes and repeated resets. The clip editor adds **Reset actor to start after finishing** for one-shots with return states. See [WALK_PATH.md](WALK_PATH.md).

## Build a graph

1. Convert your animations using the existing FBX workflow. All clips must use the selected skeleton profile and its exact bone order.
2. Open `examples/behavior-linked.json` from the new tab. Save a copy and change its identifier, output folder and animation paths. Paths are relative to the project JSON.
3. List states in order, with the default first. Each state has a unique `name`, command `event`, and animation file. Use `loop: false` and `return_to: "Idle"` for a one-shot that blends back automatically.
4. Select **Build and validate**. The log and receipt identify a new timestamped build; earlier builds and failures remain available.
5. Inspect `build.json`, the generated XML and the independent XML readbacks. Root/core event and variable tables are identical. State entry generates `FAP_Entered_<state>`; one-shot completion uses a reserved internal event.

`motion` is `in_place`, `animation_driven`, or `graph_driven`. Traveling extracted-motion curves require an explicit driven policy, including clips that return to their starting position. Driven states bind `BSIsActiveModifier` to the corresponding boolean; `allow_rotation` also binds `bAllowRotation`. These bindings pass pack/unpack validation; their movement and collision behavior still need game testing.

`dynamic_idle: true` adds a `DynamicAnimationTaggingGenerator` around an in-place state's default clip. Optional `variables` add finite bool/int32/real values. Built-in types cannot change. `blend_seconds` controls state transitions.

Legacy projects without an entry mode retain `entry_mode: "subgraph"`, which uses a native `BSBehaviorGraphSwapGenerator`, with MT slot `userData=1` and a null default. The Race's subgraph fields select the core. `entry_mode: "direct"` puts the state machine in the root instead; it is a diagnostic control and does not create a functioning subgraph by itself. `examples/behavior-direct-control.json` demonstrates that comparison.

New projects default to `entry_mode: "linked"`, which puts an `hkbBehaviorReferenceGenerator` beneath the root state machine. `examples/behavior-linked.json` has reached Idle/Wave/Dance, displayed the dance and automatically returned Wave to Idle in game. The editor also exposes the native selector and root diagnostic modes explicitly. `explicit_file_bindings` is an additional experimental descriptor option, off by default; its effect has not yet been isolated from the other tested changes.

Optional `probe_annotations: true` adds a unique `FAP_Clip_<state>` annotation to each staged clip and verifies decoded pose parity after rewriting. It never changes the input animation. Rewriting nonzero extracted motion is rejected because this writer does not preserve that reference-frame data. Leave this option off for traveling clips.

New projects use `probe_triggers: true`: a generated `FAP_Progress_<state>` trigger checks that each clip's clock advances. It works without rewriting animation files, including extracted-motion clips. Clock progress, clip annotations and state entry are reported separately; none establishes visual quality or successful navigation/collision. One-shot return states must also be observed before another manual request; requesting Idle manually does not count as automatic completion. An uninstrumented project cannot pass the playback publication check. The examples use an HCT-exported neutral clip and leave annotation rewriting off.

## Stage a test actor

Select a build receipt and an existing cell in `FAPAnimationLab.esp`, then **Stage human test actor**. This initial backend accepts the 95-bone human profile and a regular, nonlocalized source plugin mastered only to Fallout4.esm.

It creates a separate dependent ESP containing:

- A dedicated Race that retains vanilla human skeleton NIF, appearance and physical setup. Both behavior project slots point to the generated project; inherited human subgraph data is replaced by a third-person MT entry for the generated core and animation folder.
- A new NPC base and reference, placed 250 units beside an existing actor's position. The original NPCs are preserved.
- Core action/event bindings, initialization bindings and root-targeted loose Idles for manual Papyrus requests. Set a state's optional `action` to a vanilla action EditorID. The example uses `ActionIdle`, `ActionActivate`, and `ActionJump`; omitting it generates a custom action whose CK metadata support remains unverified.
- A compiled `FAPBehaviorProbe` script that cycles requests and logs graph notifications.

This is an animation test Race. Combat, death/ragdoll transitions, furniture, weapons, navmesh and the full human locomotion system are not generated. Custom creatures additionally need their own physical skeleton NIF, skin/armor and body-part integration.

RACE and IDLE field definitions were checked against [TES5Edit's FO4 definitions](https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.6/Core/wbDefinitionsFO4.pas). The supplied tutorials remain reference material; their instruction to delete shared AnimTextData is not used.

## Generate metadata and test

1. **Generate CK metadata** checks archive-header readability, then copies CreationKit.exe, allowlisted vanilla runtime DLLs, mutable masters, the staged plugin and assets into a build-specific directory. Local DLL loaders and audio replacements are excluded. Vanilla BA2 archives use hard links, so the sandbox needs the game volume. To keep CK paths short, the default sandbox for every project is `<game>/Tools/FAPBehaviorSandboxes/<project>/`; `behavior_sandbox_directory` can choose another folder on the game volume. The live game Data folder is not a generation destination. Header checks establish availability, not full archive integrity.
2. CK runs `-GenerateAnimInfo:<test plugin> Data Data --speed --stance` inside that sandbox. A timeout closes only this launched process. Logs, generated files and hashes are retained in the reported sandbox's `metadata.json`.
3. Check `coverage`. Every expected clip, animation file and binding must be present. Finite one-shot commands must also appear in AnimEventInfo. Looping commands may be absent from that finite timing list; their execution is checked in game. Exit code zero with only an Idle clip remains unverified.
4. **Build & test** (120 seconds in the linked example) launches the copied game executable with temporary plugin lists and coc/logging settings. Background simulation is enabled during the lease. The probe actor blocks normal dialogue and manual restart, allowing a one-shot to finish before the next automatic command. It records requests, Idle acceptance, state-entry/clip notifications, exit code and restoration status. **Stop probe** ends only that process. Original INIs and plugin lists are restored and hash checked after exit.
5. Review `runtime-probe.json` and `runtime-papyrus.log` beside the metadata report. `accepted=True` means the request was accepted; it does not establish state entry or visible playback. State notifications and clip annotations are reported separately. Visual pose quality always needs a separate review.

When CK coverage and the matching runtime checks pass, **Publish checked project** installs the plugin, owned HKXs, script and project-specific metadata transactionally. Existing edited/unowned files are protected. The shared persistent-subgraph index is merged instead of replaced. The source lab is preserved. Roll back using the installation receipt on **Checks and projects**.

Generated builds and test sandboxes are retained for diagnosis. They contain copied masters and executables, so they consume disk space; their BA2 hard links do not duplicate archive contents.

## CLI

Run from `Tools/FalloutAnimationPipeline` with the configured Python interpreter:

```powershell
python behavior_workflow.py examples/behavior-linked.json
python behavior_workflow.py examples/behavior-linked.json --test
```

Individual diagnostic operations remain available:

```powershell
python behavior_pipeline.py build examples/behavior-linked.json
python behavior_registration.py stage behavior-projects/FAPLinkedSubgraph/latest-build.json --cell FAPAnimationLab
python behavior_ck.py "<registration>/plan.json"
python behavior_probe.py "<build>/ck/<run>/metadata.json" --seconds 75
python behavior_registration.py publish "<registration>/plan.json" --metadata "<build>/ck/<run>/metadata.json"
```

For individual operations, use the exact paths reported by each step. The saved-project command selects them automatically. Tool locations are in `config.json`: `java`, `hkxpack`, and `behavior_resources`. The Java executable is explicit because the Oracle PATH shim failed locally. Templates and the modified packer come from the supplied creature tutorial directory; they are not bundled into the add-on ZIP.

Current results and remaining integration work are recorded in [CONTINUATION.md](CONTINUATION.md). Earlier dated experiments remain under `test-output/subgraphs/`.
