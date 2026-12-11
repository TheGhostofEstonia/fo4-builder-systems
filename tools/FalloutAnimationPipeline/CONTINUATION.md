# Pipeline continuation - 23 October 2026

## Latest stop state and controller repair - 13 November 2026

**User stopped the live tests. Do not launch another game test without a new instruction.** Final observations: QASmoke, the train cell without the carrying plugin, and an identical CELL-only override all have normal standing/jumping. The probe package still pulls the player down, including a stationary native concrete variant. CELL payloads are byte-identical; global gravity failure was not established. Do not report the physical root cause as confirmed.

Controller revision 2 is implemented: no SetMotionType, no platform-controller player teleport, no occupied-platform SetPosition snap, no idle load/detach motion mutation; queued/starting/running state and cancellation generations guard native calls. experiment_startup makes one entry request after both 3Ds are loaded and cancels on later unload. Native controls initially disable the unrelated generated deck. The runner refuses older controller revisions. Solid-block candidate: `object-projects/carry-study-20261111/build/carry-package-BlockFixed13/study.json`, staged only; runtime outcome remains unverified.

The loading-runtime fix described below was measured twice. During the QASmoke control another tool deployed a changed CERemake.dll. The rollback guard retained its original; recovery preserved both versions, restored the test profile, and reapplied the newer DLL transactionally. Evidence `test-output/support-followup-20261113/dll-recovery/recovery.json`; receipt `install-history/20261113-060856-8f03e603/receipt.json`. User paused further deployment. Do not replace that newer DLL with an older test backup.

## Carrying entry and loading follow-up - 13 November 2026

The loading delay is addressed for carrying playtests: `carrying.py playtest` automatically uses the installed matching F4SE runtime with only HighFPSPhysicsFix enabled, preserving all other DLLs through the existing rollback journal. The same SupportMarker13 package reached its startup quest in 189.49 seconds directly, versus 12.23 and 11.33 seconds through this isolated runtime. `--vanilla` remains an explicit baseline; general test_session defaults are unchanged. Fresh runtime logs and restoration receipts are under `test-output/support-followup-20261113/`.

A1: test_session now monitors effective enabled plugin lists and selected load order. A detected external rewrite saves the conflict, closes only launch-owned processes and marks the run inconclusive. Vortex was running during the first contaminated probe and was then closed by the user. Its writer identity was not directly proven. Subsequent isolated profiles remained intact.

A2: new carrying activators and staged driver cars have ACTI Used as Platform (0x800). Stand height and entry height are separate; custom enclosed models retain their measured stand-height default unless an explicit spawn height is supplied. Startup waits for loaded target 3D and another timer tick before activation. A native floor control can preserve its original motion type. None of these changes proves passenger support.

The remaining entry failure is reproduced: scripts receive Z=133, while MoveTo/SetPosition and an independent marker at Z=133 initially leave the player reporting Z=0; the player falls below the test deck before movement. All completed measurements so far have zero ride samples. Normal driver release now rejects reports from unflagged or preserved-motion controls. `--manual-retry` leaves the game open for two minutes after initial-support failure for the user's requested E activation; mixed-run failure evidence is preserved. Detailed continuation: `research/support-startup-20261113/README.md` and `CARRYING_AND_DRIVING.md`.

Do not overwrite the CK-edited Metro ESP or its installed controller. Source backups: `backups/pre-expansion-support-20261113/`. Research variants preserve earlier packages and compile outside Data. No game rendering was inspected through computer use in this follow-up.

## Metro and path authoring improvements - 13 November 2026

User guide: [METRO_TOOLS.md](METRO_TOOLS.md). Backups: `backups/pre-metro-tools-20261113/`. Source: `network_designer.py`, `rail_network.py`, `train_runtime.py`, new `metro_update.py`; focused tests: `tests/test_metro_tools.py`.

Network planner: create shuttles from ordered station nodes via shortest existing 3D rail paths, edit polyline bends without altering graph topology, preserve node-anchored station distances, highlight/remove services, zoom at cursor, pan, and check supplied-dimension reservations in a worker. Stale results are discarded. Existing numeric-distance/legacy services remain compatible. `write_project` now removes old route speed zones from the new base config; exact legacy import retains them in its service config.

Metro runtime: timestamp-ordered due-event merge fixes late-timer departure/alighting ordering. Failed animations stop timers/loops and settle faded commuters. Real Papyrus compilation passed. A script-only update was installed with the game closed; receipt `install-history/20261113-035228-51a4aca6/receipt.json`, hashes and unchanged ESP/profile proof in `test-output/metro-tools-20261113/installed-verification.json`. Metro ESP SHA256 remains `aa7d75ea77b764680e8c6f20fd7989bfa147083c9603cda5e19bc464473c86b3`. Revert via `python metro_update.py rollback` before reverting older Metro installation receipts.

Verification: 67 regression cases, 65 passed and two opt-in Blender fixtures skipped; 12 new cases rerun successfully after installer cleanup. Actual guided example exported to NIF and staged as `test-output/metro-tools-20261113/MetroLocal.project-build/FAPObj_MetroToolsDemo.esp`; not installed. It has terminal overhang warnings and is an authoring fixture, not a game-verified route. No game was launched for these changes. New Metro behavior, visuals and carrying remain separate runtime checks.

## Expansion implementation and carrying follow-up - 11 November 2026

User guide: [REMAINING_FEATURES.md](REMAINING_FEATURES.md). Edited-source backups: `backups/pre-codex-remaining-20261111/`. Existing route defaults remain unchanged; network, navmesh, fences/supports and per-leg controls are opt-in.

Verification: `test-output/remaining-full-suite.log` records 566 tests passing in 231.284 seconds with network Blender fixtures enabled. A subsequent scenery measurement correction passed all 10 focused scenery tests (`research/scenery-measurements/correction-verification.json`). Current driver/exterior packages use the `-bounds` output folders; corrected carrying B uses `carry-package-CarryStaticBounds`. NIF bounds now compose the full parent chain; the TrainCar floor was measured at +77.313721, so its B start height is +82.313721 instead of the generated deck's +20.

**Latest corrected B run:** `test-sessions/20261111-213215-a578c153/session.json`; `test-output/remaining-carry-tests/static-b.log` reports initial rider Z=-100.000122 and `FAP_CARRY_UNSUPPORTED` (required minimum72.313721). No movement was started. The harness deliberately stopped its owned game (exit1), restored the profile, and removed the eight temporary package/registry files. INIs match exact pre-session hashes; plugin lists match except that the disabled temporary ESP entry was subsequently removed. No other list lines changed. Metro hash unchanged; no game or active session remains. Proof: `test-output/remaining-carry-tests/static-b-cleanup.json` and `test-output/remaining-release-verification.json`. Occupied driving/boarding remain gated; no further ride launches were made.

Implemented: graph networks with shared-section reservations and synchronized NIF export, network authoring window, measured vanilla scenery catalogue, native NAVM/NAVI staging, per-leg hold/release sequences and controller, unoccupied driver controls/package, conservative video/landmark-to-human-rig capture and preview, and safe game process tracking. Network, driver and carrying packages are staged outside Data. Capture passed actual Blender/FBX/HCT/HKX conversion and a skinned preview on synthetic landmarks; actual video inference is untested without a pose model/SDK. Native navmesh still needs CK finalization and NPC pathfinding; custom train Actor integration is unresolved.

Carrying evidence: `test-output/remaining-carry-tests/auto-a-final-analysis.json`. The final log contains 153 samples across restarted runs and starts with the rider on the catch floor at Z=-100, so no valid carrying result was obtained. The first manual run ended at its 300-second harness cutoff; that is not an engine-crash diagnosis. A later AutoA process recorded exception exit `0xC0000005`; no crash stack identifies its cause. A subsequent game PID had no proven launch ancestry. The harness now tracks only proven descendants by creation time/retained handles and keeps the isolated profile active while any other game is running.

Cleanup: `test-output/remaining-carry-tests/cleanup.json` verifies all four temporary install transactions reversed and all five profile files restored by hash. No game or active test session remained at cleanup. Installed `Data/FAPObj_FAPMetro.esp` SHA256: `aa7d75ea77b764680e8c6f20fd7989bfa147083c9603cda5e19bc464473c86b3`. Read-only inventory `test-output/metro-systems-inventory.json` finds its train, two boards and four commuters in `FAPtraintest`; it was not edited.

The desktop computer-use permission check denied access to Fallout4, so no rendered game inspection was performed in this follow-up. Compiled scripts and predicted motion are not visual or carrying verification. Detailed experiment limits are in [CARRYING_AND_DRIVING.md](CARRYING_AND_DRIVING.md), [RAIL_NETWORK.md](RAIL_NETWORK.md), and `research/` receipts.

## Planner usability and tutorials - 11 November

**Model** (`route_plan.py`, `train_setup.py`): v2 functions `templates`/`from_template`, `auto_stations`, `suggest_fix`, `import_project`, `grades`, `depot_polyline`, `signal_positions`, `straight_spans`, `scan_blend` (with the helper `blender_scan_meshes.py`, cached in `cache/`), `placement_conflicts`/`free_center`, `status`, `setup(playtest=True)`, and a `playtest` report parsed from the Papyrus log.

**Window** (`route_planner.py`): quick start, step strip, a status-driven main button, clickable problems with Fix and Fix all, speed zone and depot tools, slope colouring and heights, banking, a Scan .blend picker, Find a free spot, tooltips, snapping, a context menu, recent files and a Help menu. Settings live in `cache/`.

**Tutorials:** `..\TUTORIALS.md` has 45 sections across animation, meshes and trains.

Pre-change sources are in `backups/pre-claude-usability-20261111/`. Tests: 451 pass.

## Route planner - 10 November

See README "Route planner".

Code:
- `route_plan.py`: plan schema, `validate`, `to_project`, snapping helpers.
- `train_setup.py`: `setup`, `playtest`, `uninstall`, plus `<name>.setup.json` receipts.
- `route_planner.py`: tkinter window. `PlanEditor` holds all edits and needs no display.
- `object_project.ground_layout` and ground tiles in `stage`.

Tests: `tests/test_route_plan.py`, `tests/test_route_planner.py`.

The shared contract both halves were written against is described in the README section. `placement.center` is in game units.

The sample `route-plans/TownLine` is staged at centre `(-65, -40000, 0)` in FAPtraintest and is not installed.

Still to do in the window: depot, speed zones, banking and grade, and drawing the automatic signals.

## FAPtraintest crash investigation - 10 November

The user's `coc FAPtraintest` crashed. Six isolated test-harness sessions (each restored the profile):

| Setup | Metro | Result |
|---|---|---|
| No F4SE, lab + demo only | no | ran 150 s |
| No F4SE, lab + demo + metro (CK-edited) | yes | ran 150 s; the metro controller parked, looped and logged arrivals |
| F4SE + full plugin list | yes | **crashed** at about 160 s, just after loading the cell |
| F4SE + full plugin list | no | **crashed** at 39 s |
| F4SE, lab + demo only | no | ran 200 s |
| No F4SE + full plugin list | no | ran 200 s |

Conclusion: the metro plugin is not the cause. The crash needs an F4SE DLL together with content from the full plugin list.

Retest: F4SE + full list without `IdleLife.esp` still **crashed** (68 s). So Idle Life is cleared; its "started" line was just the last log line before the crash.

Not yet identified. Next steps:
- re-enable Buffout 4 / Crash Logger to name the faulting module, or
- bisect the plugin list with F4SE on: halve the enabled plugins per run, about 7 runs of 4 minutes.

The CK also re-saved `Data/FAPObj_FAPMetro.esp` (floor grid, lighting), so a future install will refuse until those edits are merged. Probe scripts were not kept; the bisection builds are in `test-output/crash-bisect/`.

## Operations, depot, lights, sounds, commuters - 10 November

See README "Operations, depot, lights, sounds and commuters".

Code:
- `train_operations.py` (new): `analyse`, `write_reports`, three SVG writers. `object_project.build` calls `write_reports` after the manifest is written.
- `object_route.py`: light, flasher and depot helpers (`depot_spur`, `depot_slots`, `depot_plan`, `journey_pose`).
- `blender_object_export.py`: lamps, flashers, `bake_depot`, spur track.
- `train_runtime.py`: compiled sound event track, depot schedule, commuter boarding. `object_project.py`: speakers, NPC_ and ACHR records, and a CLI.

Tests: `tests/test_train_operations.py`, `tests/test_depot_lights.py` (with `depot_lights_fixture.py`), additions in `tests/test_train_runtime.py` and `tests/test_export_safety.py`.

State of the installed metro: `Data/FAPObj_FAPMetro.esp` is the 10 November build (updated in place; see the receipts below).

Known limits:
- Crossing flashers are opt-in per crossing, because older test fixtures build crossings without them.
- `FromDepot` reverses the trains round the loop to their start positions, which is unrealistic on long loops.
- With several trains, only train 1 drives announcements and commuters.
- The crossing bell marker node in the NIF is unused; sounds use a staged speaker marker.

## Real-train behavior in the CK - 9 November

See README "Real-train behavior in the Creation Kit".

Code:
- `train_runtime.py` (new) generates the per-project controller and board scripts. It also holds the schedule maths (mirrored line for line in Python), the VMAD writer and reader, the Fallout4.esm SNDR lookup (cached as `vanilla-sounds.json` in the output) and the board mesh choice.
- `object_project.stage` attaches the controller, places boards and markers, and computes the header counts and form IDs from the records it writes. `install` copies and hash-guards the generated scripts.
- `object_route.py` gains pure timing helpers: `timeline`, `signal_layout`/`signal_states`, `crossing_layout`/`crossing_states`.
- `blender_object_export.py` adds platforms with static collision, signal and boom animation, door bodies and the `FAPObjectParked` sequence.

Tests: `tests/test_train_runtime.py`, `tests/test_train_features.py` (with `train_features_fixture.py`).

**Installed for testing (9 November):** `FAPObj_FAPMetro.esp` is enabled.
- **Where:** the metro example in cell `FAPtraintest`, centre `(-65, -9000, 0)`, about 60 m south of the FAPTrainDemo circle so the two don't overlap.
- **Reaching it:** `coc FAPtraintest`, then `player.setpos x -520`, `player.setpos y -12052`, `player.setpos z 120` puts you on the Park Street platform. Fens is at `(391, -5948)`, platform top z 357.
- **Receipts:** first install `install-history/20261109-203254-e52e6528/receipt.json`; update to the 10 November build `install-history/20261110-010700-9bd3c5ee/receipt.json`.
- **Roll back:** with the game closed, `python object_project.py rollback install-history/20261110-010700-9bd3c5ee/receipt.json` returns to the 9 November build; then rolling back the first receipt removes the metro entirely.

Next game checks, in the metro example staged into a test cell:
1. Does the parked train depart on the hour?
2. Do the announcements and boards show the right times?
3. Do the sounds play at the boards?
4. Does door collision block a closed door?
5. Does a rider stay on the moving car? (The `passenger_probe` analysis applies.)
6. Do the signal lamps and booms render with their vertex colours?

## Trains and locomotion - 8 November

See README "Trains and locomotion".

Code:
- `object_route.py`: `leg_profile` handles curve and zone caps with acceleration and braking passes. `round_corners` and `timetable()` are new.
- `object_project.py`: `write_timetable` is new. `build_assets` puts Track.nif through verify, stage and install.
- `blender_object_export.py`: `train_settings` and `check_headway` support several trains; `export_track` writes the track.
- `production_authoring.py`: `derive_thresholds`, `clip_warnings` and `controller` are new, along with the extra roles.

Tests: `tests/test_route_profile.py`, `tests/test_train_export.py` (with `train_export_fixture.py`), `tests/test_locomotion.py`, and a track publish test in `test_export_safety.py`.

The premise of item 9 turned out to be wrong. Vanilla rebakes already kept their events through `blender_native_clip.py`'s annotations sidecar; the copy is now explicit and reported.

Next game checks:
- Ride a train with `max_lateral_m_s2` and confirm it slows in curves as `speed_profile` predicts.
- Place two trains with `trains: 2` and moving collision.
- Confirm that NPCs on the new locomotion controller no longer flicker at the gates, and that StartWalk/StopWalk blend acceptably.

## Reliability update - 8 November

See README "Reliability update". Animation core changes are in `pipeline.py` and `hkx_annotations.py`:
- `conversion_signature` and `up_to_date`, shared by batch and watch.
- `publish_file`/`replace_file` for atomic, lock-tolerant writes.
- `sync_receipt`, so `annotate` updates the receipt.
- `hand_edit_warning`.

Mesh exporter changes:
- `blender_object_export.py` keeps UVs, materials and smoothing, and fixes mirrored winding.
- `blender_mechanism.py` pivots each part at its own origin.
- All three exporters stage their outputs in `.fap-staging-*` before replacing the old files.

Add-on changes, in `../BlenderAutoCollision` and `../BlenderOvergrowth`:
- Collision reduction samples the full collider once per build.
- Overgrowth writes each NIF to a temporary file and validates it before replacing the old one.
- `Test.ps1` works on PowerShell 5.1; the `game_test` texture check is fixed.

Tests: new `tests/test_incremental.py`, new `tests/mesh_export_fixture.py`, `SourceMeshExportTests`, and the source-mechanism test.

Pre-change sources: `backups/pre-claude-improvements-20261108/` in each tool folder.

Nothing was run in game.

Open items:
- A multi-material part still exports with one shader; it is listed in `material_warnings`.
- `model export` writes `skeleton.hkx` directly, not through staging.
- Resolved, same day: `check_timing` replaced the one-frame duration tolerance.
  - The evidence: across 48 validated receipts, in every timing mode including legacy (which drops the final sample), duration matched within 1e-7 s. HCT spreads whatever samples it gets over the whole take, so duration can't reveal a lost sample.
  - Duration must now match within 1 ms.
  - Exact timing also requires `num_frames == timing.hkx_samples`. The 18 exact receipts, 8 of them planar, all matched.

## Version 3.2 vehicles and creatures - 24 October

Vehicles: `object_route.py` (shuttle routes, explicit stations/dwell/door sides, trapezoidal speed, heading smoothing, grade pitch, banking, consist poses on bogie chords, design report) and `blender_object_export.py` (multi-car and bogie nodes, quaternion keys when pitching/banking, vector-wise key reduction, experimental moving collision). Legacy single-car projects still produce identical keys. Key reduction must keep every channel of a transform on the same frames: PyNifly silently drops a transform whose X/Y/Z keys differ (found and fixed during testing).

Moving collision research: vanilla `PowerLiftMiniCart01.nif` (rideable Institute cart) puts a `bhkNPCollisionObject` (flags 128) on its animated `Cart01` node; its body is a compressed mesh on layer 2 with an hknpMotionCinfo of zero inverse mass/inertia and no motion properties; BSX 43. Elevator cars use static layer-1 bodies moved by reference translation. Our export copies the cart's motion record (only the centre of mass changes). Next game test: build a shuttle with moving collision, publish it, stand on the car, and record whether the player is carried, slides off or falls through; also check NPC pathing and Papyrus errors.

Creatures: `creature.py` (donors, profile import from `characterassets/skeleton.hkx`, coverage, donor clones) and `pipeline.py mapping` (bone-map templates; `null` = rest, accepted by `retarget_fbx.resolve_mapping`). Clones copy donor behaviors so internal relative paths stay valid; a new Race must point at the clone's project file, and CK `-GenerateAnimInfo` still has to run. Annotations are reported, not authored: attack HitFrame/footstep events are the next creature gap, along with the grounded-jump motion preset from `research/creature-resources/REVIEW.md`.

Tests: `tests/test_vehicles.py`, `tests/test_creatures.py`; full suite 146 tests. Pre-change sources: `backups/pre-claude-vehicles-20261024/`. A `profiles/molerat.json` (+ `reference/molerat.hkx`) was imported while testing the donor importer. Nothing was run in game.

## Version 3.1 conversion update - 23 October, evening

FBX conversion now resamples each take in the inspection Blender pass (`inspect_fbx.compensate_importer_timing`) so FBXImporter's N samples land on exact source times; HKX output keeps the final pose and exact duration. Proof: `tests/test_usability.py` (90.00-degree turn, 126.49 units travel) and the scratch comparison recorded in README "What changed in 3.1". `--legacy-timing` / `timing='legacy'` keeps the old path; `test_native_pose` uses it to compare against the pre-change `direct.hkx`.

Also added: motion `auto`, `pipeline.py check/batch/clean`, a full `doctor` (with `--vendor`), Blender error surfacing (`blender_script`), an fps policy, desktop **Check FBX** / folder conversion / startup tool check, and add-on 3.1.0 (profile dropdown, auto motion, Action-range export, fps check, failure line in status). FBXImporter and config.hko were copied to `tools/`; the previous `config.json` is in `backups/config-20261023-204744.json`. Pre-change sources are in `backups/pre-claude-improvements-20261023/`.

Not redone: behavior projects, the walking demo and published clips were built with the old timing. Their caches hash `pipeline.py`/`inspect_fbx.py`, so the next Build & check reconverts with exact timing; rerun Build & test before republishing. The C: recovery copy was not synced.

## Walking path update - 23 October

Use **Behavior subgraphs > Build walking example**, then **Build & test**. `WALK_PATH.md` explains the controls and files. The source project `examples/walk-path.json` defines an open path in meters with two rounded corners. `walk_path.py` extracts the installed neutral walking cycle, bakes its poses and a distance-matched Root trajectory in Blender, then converts the FBX using HCT planar extraction. The source `.blend`, `.fbx`, `.hkx` and report are in `examples/PathWalk/`.

The demo uses `test_yaw_degrees: 0` so the route stays in the default camera view. The adjusted placement passed three measured cycles and basic visual observation of stepping/turning; the final proof is `behavior-projects/FAPPathWalk/final-verification.json`, with immutable runtime/log copies under its `verification/` directory. A first unattended launch of the new sandbox had no probe events; an immediate focused retry passed. This failed attempt is retained, and the high-level latest-run report can still describe that first attempt.

The test behavior uses the linked core and a one-shot WalkPath with animation-driven movement and rotation enabled. `reset_actor` adds a completion-triggered restore of the original actor XYZ/heading after the Idle blend. It does not translate the actor along the path by script. The clip editor exposes the reset checkbox. Runtime evidence now includes measured path/turn/reset cycles and publication requires two matching cycles for reset projects.

The first measured sandbox run completed repeated routes: about 90 degrees in each turn direction, endpoint error below one game unit, reset position error about 0.000016 units, and restored heading. ActionMoveStart omitted the one-shot from CK clip/binding data; ActionActivate produced complete Idle/WalkPath clip, file, binding and finite event coverage. The manual animation command remains FAP_WalkPath in either case.

The installed D: workflow passed complete CK coverage and three measured path/reset cycles. The active publication is `Data/FAPPathWalkTest.esp`; receipt: `install-history/20261023-161714-d56ae7e2/receipt.json`. All 22 written publication files matched their receipt hashes after installation. **Launch Walking Demo.cmd** opens the verified sandbox for direct observation without rebuilding.

The full pipeline suite passed 114 tests, including four path geometry/runtime-evidence tests; the final behavior/path tests also pass in the installed D: copy. The app and reset controls constructed successfully there. Pose quality, contact/collision and normal production locomotion remain separate checks.

The direct walking launcher defaults to the verified sandbox. A separate clean-DLL host linked to the full installed Data was tested for 120 and 240 seconds, but reached no walking/reset cycles; profile restoration completed. That broader startup issue remains unresolved and is not claimed fixed. `launch_walk_demo.py --installed-data` retains that diagnostic mode.

The old linked-demo publication was rolled back during main-directory startup diagnosis. A direct main-game launch had no probe events both with that demo and after its removal. The isolated clean-DLL sandbox did play the linked and walking demos. Do not treat the old publication receipt below as active, or claim the main-directory startup issue was solved. The original lab and train plugin hash is unchanged.

## Start here

Launch `Launch Animation Pipeline.cmd`. Normal character animations still use **Convert animation** and **Publish to NPC** with the existing game behavior. For custom graph experiments use **Behavior subgraphs > Edit clips > Build & check / Build & test**. New projects use the working linked-core mode. The generated graph is a small animation demo, not a production human AI/locomotion graph.

The current source is also preserved at `C:\Users\taavi\Documents\FalloutAnimationPipeline-Recovery-20261022`. Its `config.json` points to the installed game on D: and a copied PyNifly dependency on C:. Projects and logs can stay on C:; runtime sandboxes use a short folder on the game volume for archive hard links and native CK path limits. The installed pipeline's tool settings are retained when syncing source changes.

## Implemented and checked

- Saved-project FBX/HKX clip editor: add/remove/reorder clips, loop/return state, root-motion mode, actor action and Save As with input paths preserved.
- One-action FBX conversion, graph build, test actor/script, CK metadata and optional game probe. It carries intermediate receipt paths and creates a linked HTML/JSON report automatically.
- Content-keyed conversion/build/registration/metadata caches. Changed inputs, tools, missing files, edited outputs, stale scripts and runtime DLL changes invalidate reuse. Runtime tests run again when requested.
- Remembered conversion settings and selected behavior project; advanced receipt fields are collapsed by default.
- Cancellable CK process and bounded game probe; only owned processes are stopped. All INIs and plugin lists restore after the game exits.
- Native `PlaySubGraphAnimation` routing, mutually exclusive graph/animation-driven gates and native/linked/direct diagnostic modes. Expanded root-template variables and NPC keyword qualification were tried and rolled back after the former reduced CK coverage without fixing playback.
- Non-mutating clip-clock probes and automatic one-shot-return checks. A manually requested Idle does not count as completion.
- Configurable game location and PyNifly add-on discovery, allowing the tool and build files to live outside the installation.
- Runtime DLL allowlist and readable-archive preflight. The old broad DLL copy brought an audio replacement into the sandbox without its required `hrtf` files. The owned-process debugger captured `std::logic_error: No mhr files found in hrtf directory.` That crash was not evidence of a Havok graph error.

The latest full run passed **109 pipeline tests** (`release-verification-tests.log`), including real Blender/Havok conversions, custom skinned NIF/skeleton export, object controllers, pose checks, behavior pack/unpack and workflow/cache checks. **Seven lab checks** passed separately (`release-lab-tests.log`). The desktop app and new-project controls constructed successfully in the installed D: copy, and linked-core default selection was checked. A real FBX saved-project smoke check converted/built on its first run and reused both checked outputs on its second run.

## Game results and remaining limits

The linked-core demo now plays animations visibly. Two serialized character details were essential: clip names and bundle asset names use the full `Animations\\<clip>.hkx` path, and `animationBundleFilenameData` is empty, matching the shipped character format. Earlier templates used bare clip names and one empty filename bundle, leaving the actor in its bind pose even though its graph clocks advanced.

The Wave completion trigger now uses an absolute clip-local end time (`duration - 0.01`). The game reported `_FAP_FINISHED_Wave` followed by `FAP_Entered_Idle` before another requested command. Relative-to-end triggers had failed to return. `linked-completion-repeat.log` preserves the successful state, clip-clock and automatic-return proof. Rendered dance movement was observed directly; visual animation quality, root-motion travel and collision have not been certified by those notifications.

CK emits all three clips, files and bindings but only the finite Wave command in AnimEventInfo. Coverage now requires all clips/files/bindings and all one-shot commands; missing loop timing entries are informational because loops played in game without them. Publication still requires fresh runtime state, advancing clip clocks or annotations and every configured automatic return.

Native MT selection still rejects custom commands and leaves the actor in its bind pose. Expanded root variables, explicit animation-set refresh and ActorTypeNPC qualification did not solve it. The native mode is labelled experimental in the editor; older projects retain their selected mode. Explicit descriptor filename mappings remain optional and off by default.

Rewritten/generated PyNifly clips were associated with loading stalls in earlier experiments. The examples therefore use untouched HCT clips and the HCT-exported neutral clip, with annotation rewriting off and non-mutating graph-clock probes on. One run with no probe notifications is retained as a failed attempt; a repeated bounded launch captured the complete automatic-return sequence. The first D: test also exposed a CK crash in its deeply nested build folder; using the same graph files in the shorter game-volume sandbox completed successfully. All new engine work folders now use that shorter layout.

The D: installed pipeline completed its saved-project Build & test with CK coverage, all three states/clocks and automatic Wave completion (`installed-linked-short-sandbox.log`). A separate `FAPLinkedSubgraphTest.esp` was published after those checks and later rolled back during startup diagnosis. Its historical receipt `install-history/20261022-182721-9d861c00/receipt.json` is marked rolled-back. The original lab and train records are preserved. Generated builds and failed experiments remain available. This is not a combat/locomotion, creature integration or navigation solution.

## Evidence and recovery

The C: working copy retains the full run histories under `behavior-projects/<project>/runs/` and `builds/`. Each report links its exact CK sandbox and runtime evidence under `<game>\Tools\FAPBehaviorSandboxes\<project>\<run>`. Important comparisons are `root-defaults.log`, `npc-keyword-subgraph.log`, `direct-reference-core.log`, `explicit-animation-bindings.log` and `untouched-clips.log`. `final-tests.log/json` and `test-output/project-workflow-smoke/result.json` hold the source/Blender/cache checks.

The SSD disconnect caused actual NTFS errors in generated runtime hard links and report directories. The user ran CHKDSK scan and offline repair. Afterwards all 21 installed vanilla BA2 headers were readable again; this is an availability check, not a full archive-content verification. The lab plugin still hashes to `97e9fed14b5932d395031b42cd46b2f581edb8d69aee5b2b3a4ece8607ed42d9`.

`recovery-tools/apply_to_game.py` in the C: copy reviews/applies only pipeline sources and the new neutral demo asset, checking the pre-disconnect source hashes and backing up changes transactionally. It does not write the live Data folder. Runtime sandboxes and their metadata are retained for diagnosis; do not delete the installed BA2 originals when cleaning up hard links.

Creation Kit firewall prompts must be dismissed by the user. They are not needed to grant network access for local metadata generation. Runtime changes do not alter Windows firewall settings.
