# Task Group: Fallout 4 and Blender asset production quality

scope: Quality expectations for authored Fallout 4 and Blender assets, including visual review and refinement.
applies_to: cwd=Fallout 4 and Blender asset workflows; reuse_rule=apply the quality expectation to relevant assets and verify installed workflows and in-game access in the current environment. [ad-hoc note]

## Task 1: Consistent production quality for Fallout 4 and Blender assets

### rollout_summary_files

- extensions/ad_hoc/notes/20261205T120457453Z-fallout-asset-quality.md (cwd=Fallout 4 and Blender asset workflows, rollout_path=not applicable (authoritative ad-hoc note), updated_at=2026-12-05T12:04:57.453Z (from filename), thread_id=not applicable) [ad-hoc note]

### keywords

- Fallout 4, Blender assets, production quality, texture painting, visual FX, detailed animation, visual inspection, in-game

## User preferences

- For Fallout 4 and Blender assets, the user expects consistent production quality: deliberately use installed texture painting, visual FX and detailed animation workflows; visually inspect the authored result and inspect in-game when relevant, then refine weak spots before delivery. [Task 1] [ad-hoc note]

# Task Group: Fallout 4 CKWorldTools quest-pattern validation and limitations

scope: Live quest-pattern testing, Run Once reset semantics, selective cleanup, and documented authoring limitations.
applies_to: cwd=D:\SteamLibrary\steamapps\common\Fallout 4\Tools\CKWorldTools; reuse_rule=version-specific findings from December 2026; check current handoff, installed revision, runtime and test receipts before reuse.

## Task 1: Live quest validation, reset semantics and cleanup, partial

### rollout_summary_files

- rollout_summaries/2026-12-01T09-04-14-1Yfs-fallout4_quest_workshop_validation_limitations.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=C:\Users\taavi\.codex\sessions\2026\12\01\rollout-2026-12-01T11-04-14-01a230d8-f626-72f3-af35-983b4e69e936.jsonl, updated_at=2026-12-01T14:29:44+00:00, thread_id=01a230d8-f626-72f3-af35-983b4e69e936, live validation partial)

### keywords

- quest_runtime.py, quest_test.py, F4SE, Run Once, ResetQuest, alreadyRun, escort, PSDT, cleanup receipt, quest-system-delivery.json

## Task 2: Limitations overview and feature ideas, guidance delivered

### rollout_summary_files

- rollout_summaries/2026-12-01T09-04-14-1Yfs-fallout4_quest_workshop_validation_limitations.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=C:\Users\taavi\.codex\sessions\2026\12\01\rollout-2026-12-01T11-04-14-01a230d8-f626-72f3-af35-983b4e69e936.jsonl, updated_at=2026-12-01T14:29:44+00:00, thread_id=01a230d8-f626-72f3-af35-983b4e69e936, roadmap suggestions not adopted requirements)

### keywords

- CLAUDE-QUEST-WORKSHOP.txt, QUEST_NATIVE.md, QUEST_PATTERNS.md, .ckquest, native blueprints, dialogue wheel, stable-ID patching, feature ideas

## User preferences

- When console key automation failed, the user completed the short manual `resetquest CKWTPatternEscort` / `setstage CKWTPatternEscort 10` check and replied “Done.” When input automation is demonstrably unreliable, a concise manual action can unblock it; independently inspect the resulting state. [Task 1]
- For a roadmap the user asked for “what the current limitations are, how they could be fixed” and “a list of features that could be added” -> distinguish limitation and remediation from proposed features. [Task 2]

## Reusable knowledge

- The runtime bridge supported Fallout 4 1.11.240 / F4SE 0.7.9 only; keep the game foreground and unpaused for the service heartbeat. Runtime bundle version is independent of quest revision. Mutations require an explicit disposable-session token; a timeout is not proof of nonexecution, and snapshots are sampled observations. [Task 1]
- Engine audit: console `ResetQuest` and Papyrus `Quest.Reset()` use the same native reset, which clears quest progression but leaves `alreadyRun`; `RunOnce && alreadyRun` blocks starting, including a separate `Start()`. Reset does not restore inventory, caps/XP, actor life or position. Current pattern recipes required `run_once: true`; replay needs a repeatable fixture or fresh disposable session and was not live-verified. [Task 1]
- Escort v7 corrected record version 131 PSDT Any-month to `00` rather than legacy `FF`. A fresh live test selected `CKWTTravel_5f00ed77_ShortWalk`, reached strict arrival, completed the objective and paid once; defense and conversation medical/help passed. Intended conversation postpone reached stage 120 instead of 130 and remains unverified. The hunt startup failure and passing continuation are separate cases. [Task 1]
- Cleanup removed only owned Defense plugin-list entries, restored Escort's disabled flag and owned Papyrus logging settings, retaining Elise and the runtime service. Final parity covered 6 runtime v10, 13 Elise v4 and 5 escort v7 files; four cleanup post-hashes matched. Case evidence and receipt are in `Tools/CKWorldTools/test-output/quest-system-20261201-final/quest-system-delivery.json` and `cleanup-history/20261201-162046-c390ed44/receipt.json`. [Task 1]
- Native pipeline: structured blueprint → validation/compile/build → transactional publish → native/hash verification. `.ckquest` visual graphs are planning artifacts, not playable ESPs. Documented limitations include Run Once replay, session/save-load automation, MESG conversations rather than dialogue wheel/scenes/new voiced assets, constrained patterns and placement, one quest per new plugin, incomplete graph/native round trip, stable-ID patching without deletion/renumbering, and restricted compatibility. Consult `CLAUDE-QUEST-WORKSHOP.txt`, `QUEST_NATIVE.md`, `QUEST_ASSISTANT_TOOLS.md` and `QUEST_PATTERNS.md` for current status. [Task 2]

## Failures and how to do differently

- Reset or `SetStage` acknowledgements do not establish replay: after manual console reset, observed stage remained 0/stopped and rewards unchanged. Unit tests and record readback are not gameplay evidence; preserve failed attempts and scope of passing continuations. [Task 1]
- Before cleanup writes, recompute target hashes, stop on mismatch, selectively edit owned values transactionally, retain backups and receipt, and verify post-hashes; never restore a stale whole configuration. [Task 1]
- The feature list and architectural priorities were proposals, not implemented or user-approved requirements. Recheck current handoff before future planning. [Task 2]

# Task Group: Fallout 4 civilian GAZ-51 cosmetic weathering

scope: Match civilian GAZ-51 weathering to the military asset while preserving the active Blender scene and reporting validation limits.
applies_to: cwd=D:\SteamLibrary\steamapps\common\Fallout 4; reuse_rule=asset-specific paths and counts are from the November 2026 delivery; inspect current files and scene before reuse.

## Task 1: Weather and verify civilian GAZ-51, asset checks passed

### rollout_summary_files

- rollout_summaries/2026-11-18T20-53-55-5oeH-fallout4_gaz51_civilian_weathering.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\18\rollout-2026-11-18T22-53-55-01a1f070-051a-7ac3-911f-6f7ade05ca87.jsonl, updated_at=2026-11-30T22:05:23+00:00, thread_id=01a1f070-051a-7ac3-911f-6f7ade05ca87, in-game appearance and collision untested)

### keywords

- GAZ-51, GAZ51_Complete.nif, civilian blue paint, wooden bed, NifSkope, Close Resources, weathering_input.json, verification.json

## User preferences

- The user had an unsaved military Blender scene; it was preserved during the civilian work. Protect the active unsaved scene rather than replacing or closing it. The requested weathering matched the military truck while retaining blue paint and the wooden bed. [Task 1]

## Reusable knowledge

- Delivery `E:\000UEProjects\Meshes\GAZ51_Complete` includes `verification.json`, `delivery.json`, `texture_display_check.json` and previews; installed mesh is `Data\Meshes\000UPT\GAZ51\GAZ51_Complete.nif`. Verification reported 119 meshes, 167,940 triangles, 2,573 connected islands, zero detached groups and 113 preserved original components. Hood, doors and inner trim were intentionally deformed from the 116 pre-weathering components. [Task 1]
- Shared `Tools\weathering.py` and `Tools\apply_weathering.py` use an immutable `weathering_input.json` snapshot to prevent cumulative dents on reruns. Cosmetic wear intersects surfaces but adds no collision. [Task 1]

## Failures and how to do differently

- Stale newly installed textures in NifSkope -> `File > Close Resources`, then `File > Reload`. In-game appearance and collision were not tested; do not infer them from NIF or texture checks. [Task 1]
- An earlier claim that all geometry signatures matched was corrected: three components were intentionally deformed. Report 113 preserved components and align README claims with final verification. [Task 1]

# Task Group: Fallout 4 sequential truck asset exports and test hall

scope: Export crane, howitzer and troop truck components from live Blender scenes, install collision and textures, and append assemblies to the Fallout 4 test cell.
applies_to: cwd=E:\000UEProjects\Truck_PostApocalyptic_2026-11-28; reuse_rule=use the workflow for similar PyNifly vehicle exports; inspect the current live scene, installed assets and next available ID before reuse.

## Task 1: Crane truck export and test-hall integration, automated checks passed

### rollout_summary_files

- rollout_summaries/2026-11-28T20-32-33-UZLr-fallout_truck_asset_exports_crane_howitzer_troop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\28\rollout-2026-11-28T22-32-34-01a223dc-0eb4-78a3-99b5-02ae992d6881.jsonl, updated_at=2026-11-29T22:54:28+00:00, thread_id=01a223dc-0eb4-78a3-99b5-02ae992d6881, automated checks passed; engine verification outstanding)

### keywords

- CraneTruck, 0178–0195, TR_MudFlaps, 0177, TR_Crane_HoistRope, 000UPT_AssetTest.esp, shared geometry

## Task 2: Howitzer export with green original variants, automated checks passed

### rollout_summary_files

- rollout_summaries/2026-11-28T20-32-33-UZLr-fallout_truck_asset_exports_crane_howitzer_troop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\28\rollout-2026-11-28T22-32-34-01a223dc-0eb4-78a3-99b5-02ae992d6881.jsonl, updated_at=2026-11-29T22:54:28+00:00, thread_id=01a223dc-0eb4-78a3-99b5-02ae992d6881, automated checks passed; engine verification outstanding)

### keywords

- HowitzerTruck, 0196–0208, TR_How_Sandbags, TR_How_Bed, TR_Cab_Shell, TR_SunVisor, 2 mm weld

## Task 3: Troop carrier export and test-hall integration, automated checks passed

### rollout_summary_files

- rollout_summaries/2026-11-28T20-32-33-UZLr-fallout_truck_asset_exports_crane_howitzer_troop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\28\rollout-2026-11-28T22-32-34-01a223dc-0eb4-78a3-99b5-02ae992d6881.jsonl, updated_at=2026-11-29T22:54:28+00:00, thread_id=01a223dc-0eb4-78a3-99b5-02ae992d6881, automated checks passed; engine verification outstanding)

### keywords

- TroopTruck, 0209–0224, modified bed, 0207, 0208, installed DDS preview, delivery.json

## User preferences

- For repeat exports, the user asked “currently open new truck components, continuing from 0196” and “Export the green texture variation for the original components too”; the next request continued from 0209. Respect sequential IDs and export requested texture variants separately while preserving originals. [Task 2][Task 3]
- Inspect and snapshot the actual open scene, including unsaved edits, before planning a repeat export; preserve deleted and modified objects rather than reconstructing a stale painting report. Identify the active vehicle rather than assuming the previous one remains open. [Task 2][Task 3]

## Reusable knowledge

- Work used the live Blender bridge, PyNifly and `D:\SteamLibrary\steamapps\common\Fallout 4\Data\000UPT_AssetTest.esp`. Crane IDs 0178–0195, howitzer 0196–0208 and troop 0209–0224 were installed; next ID was 0225 at that time, so recheck current installations. Receipts and previews are in each vehicle's `FalloutExport\delivery.json` and related folders. Preserve existing plugin records and back up the plugin before adding an assembly. [Task 1][Task 2][Task 3]
- Compare evaluated meshes with installed NIF vertices for reuse; this audit used bidirectional nearest-vertex error below 0.01. Search other installed variants too: `TR_MudFlaps` matched garbage-truck asset 0177 despite differing from the original. [Task 1]
- For collision compression failures, clean a collision-only copy by welding, triangulating and dissolving degenerates; retain visible mesh geometry. A standalone probe established 2 mm weld for `TR_How_Bed` when 1 mm failed; the modified troop bed also passed with 2 mm. [Task 1][Task 2][Task 3]
- Check installed hashes, geometry and collision, normal/smoothness maps, plugin references and bounds, and review installed-DDS renders. All three runs passed those automated checks; none received Creation Kit or in-game verification. For dark enclosed interiors, use a temporary preview-only area light and remove it afterward. [Task 1][Task 2][Task 3]

## Failures and how to do differently

- Saved painting report listed `TR_How_Sandbags` after its deletion in the live scene, causing `KeyError` -> reconcile object membership with a captured live snapshot before assigning IDs, and include requested extra variants. The troop scene also had a modified bed that required a new export. [Task 2][Task 3]
- Comparing only the obvious original asset falsely classified mudflaps as unmatched -> scan installed vehicle variants before deciding a new asset is required. Track per-object collision retries rather than rerunning the whole export blindly. [Task 1][Task 2]

# Task Group: Fallout 4 native precombine fixture and Community Shaders performance

scope: Isolated Creation Kit precombine structural validation and scoped probe-gather shader performance experiments; runtime acceptance remains incomplete.
applies_to: cwd=E:\000UEProjects; reuse_rule=experiment artifacts are under C:\Users\taavi\.codex\visualizations\2026\11\27\01a21dc3-daac-79a1-a74e-e62f0b696b46\fallout4-performance; recheck installed tools, files and runtime before applying results.

## Task 1: Build and structurally validate a 256-reference precombine fixture, partial

### rollout_summary_files

- rollout_summaries/2026-11-27T16-08-24-Xl0a-fo4_cell_precombine_and_shader_performance_experiment.md (cwd=\\?\E:\000UEProjects, rollout_path=C:\Users\taavi\.codex\sessions\2026\11\27\rollout-2026-11-27T18-08-24-01a21dc3-daac-79a1-a74e-e62f0b696b46.jsonl, updated_at=2026-11-27T20:43:51+00:00, thread_id=01a21dc3-daac-79a1-a74e-e62f0b696b46, structural proof only)

### keywords

- CKWCellCompileBench.esp, precombine, CompressPSG, BuildCDX, PreVis, native_shared_geometry, CSG, PSG, 0x80, 0x86, Havok, VCI1, runtime_verified

## Task 2: Evaluate staged Community Shaders probe-gather optimization, partial

### rollout_summary_files

- rollout_summaries/2026-11-27T16-08-24-Xl0a-fo4_cell_precombine_and_shader_performance_experiment.md (cwd=\\?\E:\000UEProjects, rollout_path=C:\Users\taavi\.codex\sessions\2026\11\27\rollout-2026-11-27T18-08-24-01a21dc3-daac-79a1-a74e-e62f0b696b46.jsonl, updated_at=2026-11-27T20:43:51+00:00, thread_id=01a21dc3-daac-79a1-a74e-e62f0b696b46, staged change rolled back)

### keywords

- Community Shaders, DFLight.hlsl, SkylightingConsumer.hlsli, probe gather, RenderDoc, shadercache, PresentMon, DevBench, QASmoke, Sanctuary, stacksampler-safe.py

## Reusable knowledge

- The owned cube fixture contains 256 references; native stages exited successfully and readback found 36 clusters, 256 placements and 3,072 triangles, including CSG linkage and decoded collision properties. It is not a representative room benchmark. Fixture scripts and validation.json are in `cell-experiment/`; worker `D:\CKWAutoPrevisWorkers\cell-compile-20261127-a`. [Task 1]
- Existing shared-geometry validator is deliberately cube-only. In `BSPackedCombinedSharedGeomDataExtra`, `combined` is repeated instance count; a bounded fixture-specific reader checks transforms and linkage. CDX `0x80` has one shared source-stream link at offset zero; separate `0x86` entries map clusters. CK reserializes Havok: compare decoded shapes and body properties, not bytes. FO4 VCI1 date is day bits 0–4, month 5–8, year 9–15 + 2000; use actual creation dates and never backdate existing references. [Task 1]
- Staged changes affected `DFLight.hlsl` and `FO4/SkylightingConsumer.hlsli`; 810 helper boundary cases passed, unaffected variants compiled byte-identically, and controlled replay had four final-format channel values differ by one ULP. Fixed-white-mask isolated RTX 4060 draw measured 0.453120 vs 0.417792 ms; this is not whole-frame or FPS proof. Runtime files and saves were restored; the patch was not retained. [Task 2]
- `communityshaders.shadercache` action `clear` resets memory variants and prewarms; poll `communityshaders.inspect` `kind=shadercache` until `compiling=false`, `failedTasks=0`, and completed equals total. Exclude warmup; do not delete disk cache. Stack sampler needs a fresh output directory and live PID; do not forcibly kill it because it suspends target threads. The verified scene-control value was `timeScale=10`, not 0. [Task 2]

## Failures and how to do differently

- CK exit zero or queue acceptance is not runtime acceptance: separately validate membership, transforms, streams, CDX and PreVis, then fresh-load rendering and collision. The player fell at fixture arrival, so collision contact and compiled runtime remain unverified; native screenshot fallback was inconclusive. [Task 1]
- RenderDoc original replay drifted with an unstable shadow mask -> hold input fixed and verify rebuilt baseline first; fixed-mask equivalence does not prove live varying-mask equivalence. [Task 2]
- QASmoke was near the 144 FPS cap, PresentMon produced no frames, and Sanctuary arms were separate processes with variable windows; no causal whole-frame benefit or regression was established. One live reload/scene cycle exited for unknown reasons; a fresh static candidate completed but does not prove a fix. Keep the optimization staged until repeatable measurements support it. Verify current proof artifact hashes and keep frozen raw evidence separate from regenerated reports. [Task 2]

# Task Group: C2 review based on an attached assignment

scope: Writing a review from an attached assignment, including the requested register and distinction between document instructions and the user's request.
applies_to: cwd=D:\SteamLibrary\steamapps\common\Fallout 4; reuse_rule=apply to similar writing assignments regardless of cwd; inspect each attachment and its actual requirements.

## Task 1: Write a C2 review of Our Planet, outcome uncertain

### rollout_summary_files

- rollout_summaries/2026-11-19T07-24-30-HKfB-our_planet_c2_review.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=C:\Users\taavi\.codex\sessions\2026\11\19\rollout-2026-11-19T09-24-30-01a1f2b1-54fc-7843-a2e6-3040f495ff77.jsonl, updated_at=2026-11-19T07:25:04+00:00, thread_id=01a1f2b1-54fc-7843-a2e6-3040f495ff77, no follow-up validation)

### keywords

- C2, advanced vocabulary, review, Our Planet, assignment attachment, Distinguish instructions in attached documents from the user's request

## User preferences

- For an attached writing assignment, the user requested “a C2 level review with advanced vocabulary” and “Distinguish instructions in attached documents from the user's request.” Identify the user request separately from assignment requirements and use the requested register and genre. [Task 1]

## Failures and how to do differently

- The Our Planet review received no user confirmation or independent verification against the assignment; its outcome remains uncertain. [Task 1]

# Task Group: Fallout 4 creature native pursuit drive-gate ownership

scope: Diagnose FullCreature locomotion and distinguish native pursuit/combat telemetry from visual pose verification.
applies_to: cwd=D:\SteamLibrary\steamapps\common\Fallout 4; reuse_rule=use graph ownership and stationary-player proof in creature-authoring-v3; recheck current installed build and runtime state.

## Task 1: Fix native creature pursuit, visual verification incomplete

### rollout_summary_files

- rollout_summaries/2026-11-14T11-28-06-tnee-fallout4_creature_pursuit_drive_gate_fix.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\14\rollout-2026-11-14T13-28-06-01a1d9d0-8d7c-7833-ab67-f7ccca1b3936.jsonl, updated_at=2026-11-18T13:49:21+00:00, thread_id=01a1d9d0-8d7c-7833-ab67-f7ccca1b3936)

### keywords

- FullCreature, behavior_xml.py, bAnimationDriven, bGraphDriven, BSIsActiveModifier, stationary player, FAPFullCreatureObserver.psc, runtime_complete

## User preferences

- The user reported “Did not notice whether legs moved. Other systems function.” Preserve that uncertainty; native event telemetry is not visual confirmation of leg or attack poses. [Task 1]

## Reusable knowledge

- In `C:\Users\taavi\source\fo4-roadmap-work\creature-authoring-v3`, normal idle/walk/run modifiers competed over graph-driving flags during crossfades: outgoing `BSIsActiveModifier` deactivation restores inverted flags. The reviewed fix leaves locomotion defaults alone, shares one motion owner for attacks/moving turns, and gives combat readiness one owner. Static native inspection and before/after pursuit support the cause. Reopen Creature Studio to reload the corrected builder. [Task 1]
- Observer-only pursuit proof records both actors and requires the player stationary within 20 units for at least three samples, creature closing over 100 units toward the initial player position, combat and walk/run events. 194 regression tests passed; passive native proof recorded 453.63 units of approach and combat. `full-restage-20261118-153716` contains runtime, visual and data-diff receipts; only Core HKX changed among 32 staged files. [Task 1]

## Failures and how to do differently

- Distance closed over an encounter falsely suggested pursuit because the player approached the stationary creature -> check creature movement against the initial player position while the player stays still. [Task 1]
- Telemetry, damage and graph events do not establish visible legs, bite poses, ragdoll or blocking. User visual feedback was inconclusive; delivery retains `runtime_complete: false`. Computer Use remained stopped after re-enable was reported; verify actual access and avoid repeated stopped-by-Escape retries. [Task 1]
- Broad REA string search timed out; use bounded read-only native inspection or local Ghidra, and distinguish static semantics from gameplay proof. [Task 1]

# Task Group: PSH quest dialogue and sandbox acceptance

scope: Quest/dialogue conversion, journal state and isolated UE 5.8 acceptance for the PSH project; native and career validation remain incomplete.
applies_to: cwd=E:\000UEProjects\PSH; reuse_rule=active checkout differs from rollout cwd E:\000UEProjects\ProjectSH; inspect current project and editor ownership before reuse.

## Task 1: Quest dialogue runtime and journal improvements, partial

### rollout_summary_files

- rollout_summaries/2026-10-14T18-16-18-eC01-psh_quest_dialogue_and_sandbox_acceptance.md (cwd=E:\000UEProjects\ProjectSH, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\10\14\rollout-2026-10-14T21-16-18-01a13ba1-236e-7372-bf89-73e802d98c59.jsonl, updated_at=2026-11-16T23:29:11+00:00, thread_id=01a13ba1-236e-7372-bf89-73e802d98c59)

### keywords

- UCinematicDialogueContext, PSHStoryVariableLogicTests.cpp, PSHQuestJournalIntegrationTests.cpp, REPLY_AUTOCONTINUE, Validate-Plugins.ps1, StoryConversion

## Task 2: NOR10 and isolated sandbox acceptance, partial

### rollout_summary_files

- rollout_summaries/2026-10-14T18-16-18-eC01-psh_quest_dialogue_and_sandbox_acceptance.md (cwd=E:\000UEProjects\ProjectSH, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\10\14\rollout-2026-10-14T21-16-18-01a13ba1-236e-7372-bf89-73e802d98c59.jsonl, updated_at=2026-11-16T23:29:11+00:00, thread_id=01a13ba1-236e-7372-bf89-73e802d98c59)

### keywords

- NOR10, ModelContextProtocolPort, SandboxUser, UE-CareerProbe.py, get_pawn, ownership marker, screen movie, PIE

## Reusable knowledge

- `UCinematicDialogueContext` owns shared state; refresh listeners after the full save snapshot replaces all state maps. Python camera/dialogue/story regressions passed 9/23/16 tests; native compilation and C++ automation were not verified. `Validate-Plugins.ps1` must inspect the exported automation report, not just editor exit status. [Task 1]
- NOR10 completed a 72-stage build with zero reused stages and independent saved-map reload; focused alien/combat remains review. The screen fixture passed decoder and ownership checks, but full Play and career disk-reload acceptance did not complete. Receipts and retained attempts are under `Tools/ProjectHelper/Reports/OpeningRestoration/20261017/Attempts/` and `Reports/SceneRebuild/NOR10_Worldspace/`. [Task 2]
- Isolate UE with `-ModelContextProtocolPort=8001 -ModelContextProtocolStartServer` and a sandbox `-UserDir`; verify listener PID matches the owned editor. Perform editor metadata checks before PIE, inspect bound materials during Play, and preserve unrelated editors and saves. [Task 2]

## Failures and how to do differently

- Career probe failed with `'PlayerController' object has no attribute 'get_pawn'`; use working project helpers or inspect the actual API. Teardown rejected `Preserve unrelated Play session; ownership marker differs`: propagate a fresh request/ownership marker through world transitions and never weaken the guard. [Task 2]
- Early viewport captures showed only sky despite successful capture requests -> inspect images and assert camera/surface-normal alignment before accepting rendered evidence. Keep failed attempts and do not infer disk persistence from saved-map or screen passes. [Task 2]

# Task Group: Fallout 4 Blender vehicle NIF exports and re-export

scope: Author and verify collision-equipped truck, forklift and spoonlift NIF groups; preserve live Blender edits during re-export and distinguish Blender animation from game runtime.
applies_to: cwd=C:\Users\taavi\.codex\visualizations\2026\10\31\01a193e9-abeb-77d3-afb3-3d01761d28fa; reuse_rule=workflow applies to similar Fallout 4 Blender/PyNifly work; recheck installed paths, exporter version, live scene and requested group IDs. Rollout cwd was \\?\E:\000UEProjects.

## Task 1: Export collision-equipped truck and research/build forklift NIF groups, success

### rollout_summary_files

- rollout_summaries/2026-10-31T21-42-07-6GxA-fallout_vehicle_nifs_forklift_spoonlift_cereal_loop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\02\rollout-2026-11-02T19-57-46-01a193e9-abeb-77d3-afb3-3d01761d28fa_01a19d69-004c-7b81-a22d-74bf4c2c8db8.jsonl, updated_at=2026-11-16T23:28:20+00:00, thread_id=01a193e9-abeb-77d3-afb3-3d01761d28fa)

### keywords

- truck, forklift, 10.nif, 11.nif, 12.nif, 13.nif, 16.nif, PyNifly, collision, component_manifest.json, RESEARCH_AND_DESIGN.md

## Task 2: Re-export user-corrected recovery crawler meshes, success

### rollout_summary_files

- rollout_summaries/2026-10-31T21-42-07-6GxA-fallout_vehicle_nifs_forklift_spoonlift_cereal_loop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\02\rollout-2026-11-02T19-57-46-01a193e9-abeb-77d3-afb3-3d01761d28fa_01a19d69-004c-7b81-a22d-74bf4c2c8db8.jsonl, updated_at=2026-11-16T23:28:20+00:00, thread_id=01a193e9-abeb-77d3-afb3-3d01761d28fa)

### keywords

- Fixed mesh inconsistencies, Re-export, dirty Blender scene, RecoveryCrawler, 31.nif, 43.nif, reexport_verification.json

## Task 3: Import forklift NIFs and export spoonlift variant, success

### rollout_summary_files

- rollout_summaries/2026-10-31T21-42-07-6GxA-fallout_vehicle_nifs_forklift_spoonlift_cereal_loop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\02\rollout-2026-11-02T19-57-46-01a193e9-abeb-77d3-afb3-3d01761d28fa_01a19d69-004c-7b81-a22d-74bf4c2c8db8.jsonl, updated_at=2026-11-16T23:28:20+00:00, thread_id=01a193e9-abeb-77d3-afb3-3d01761d28fa)

### keywords

- spoons instead of forks, Spoonlift, 44.nif, 47.nif, closed concave, installed_nif_reimport_verification.json

## Task 4: Add cereal and looping six-seven animation, success in Blender

### rollout_summary_files

- rollout_summaries/2026-10-31T21-42-07-6GxA-fallout_vehicle_nifs_forklift_spoonlift_cereal_loop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\02\rollout-2026-11-02T19-57-46-01a193e9-abeb-77d3-afb3-3d01761d28fa_01a19d69-004c-7b81-a22d-74bf4c2c8db8.jsonl, updated_at=2026-11-16T23:28:20+00:00, thread_id=01a193e9-abeb-77d3-afb3-3d01761d28fa)

### keywords

- 67 animation, six-seven gesture, alternating spoons, cereal, 48-frame loop, animation_verification.json, imageio-ffmpeg

## Task 5: Post-apocalyptic steamroller request, completion uncertain

### rollout_summary_files

- rollout_summaries/2026-10-31T21-42-07-6GxA-fallout_vehicle_nifs_forklift_spoonlift_cereal_loop.md (cwd=\\?\E:\000UEProjects, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\11\02\rollout-2026-11-02T19-57-46-01a193e9-abeb-77d3-afb3-3d01761d28fa_01a19d69-004c-7b81-a22d-74bf4c2c8db8.jsonl, updated_at=2026-11-16T23:28:20+00:00, thread_id=01a193e9-abeb-77d3-afb3-3d01761d28fa, steamroller completion not established)

### keywords

- post-apocalyptic steamroller, Repeat the process, UPTMAIN_Steamroller_2026-11-03, unique component groups, textures

## User preferences

- For truck exports, the user specified NIF groups 10 body, 11 tires and 12 doors, with doors separate for later animations and scripts -> preserve requested numbering, collision, independent groups and animation-ready pivots. [Task 1]
- For the forklift, the user asked to research appearance, label every unique component, match the truck style and interior, keep body/mast/forks/doors separate, and route exhaust logically -> retain clear component-level authoring and mechanical placement. [Task 1]
- When the user said “Fixed mesh inconsistencies. Re-export.” the live scene was dirty -> capture the actual live scene and back up prior exports before exporting; never rebuild over manual corrections. [Task 2]
- When asked to “Open the forklift NIF files in Blender” and make “spoons instead of forks,” import installed assets and keep a distinct variant. “67 animation” needed clarification; the user selected the six-seven gesture with alternating spoons -> disambiguate materially different animation interpretations. [Task 3][Task 4]

- When requesting cereal and a repeating spoon animation, the user wanted an actual loop -> create an editable cyclic Blender action and preview, and verify seam continuity and object relationships. [Task 4]

- For “Repeat the process” on a realistic post-apocalyptic steamroller, the user requested unique component groups and textures/materials per component -> retain the vehicle research, labeling, export and verification workflow. [Task 5]

## Reusable knowledge

- Project root is `C:\Users\taavi\.codex\visualizations\2026\10\31\01a193e9-abeb-77d3-afb3-3d01761d28fa`; installation is `D:\SteamLibrary\steamapps\common\Fallout 4\Data\Meshes\000UPTMAIN`. Standalone Blender 5.2.3 with `--factory-startup` loaded pinned PyNifly 29.1 at `C:\Users\taavi\Documents\FalloutAnimationPipeline-Recovery-20261022\dependencies\pynifly-29.1.0`. Check the live bridge process/listener at `127.0.0.1:9876`; `UPTMAIN_2026-11-01\run_blender.py` executes scripts in the live session and availability can be transient. [Task 1]
- Independently reimport installed NIFs; check render triangles, hierarchy-aware bounds, materials/textures and collision, then hash-check unrelated assets. Truck groups 10–12 and forklift groups 13–16 passed reimport; inspect `installed_nif_reimport_verification.json` and forklift `RESEARCH_AND_DESIGN.md`. [Task 1]
- For user edits, snapshot dirty `.blend`, previous NIFs and manifests; compare component world geometry, export from the captured source, reimport installed files, hash-check unrelated assets, then refresh ZIP and receipts. Crawler verification covered 13 NIFs and 56 components; `latest_reexport.json` and `reexport_verification.json` record six changed components. [Task 2]
- Spoonlift NIFs 44–47 were built from installed forklift 13–16, retained 32 components, reused textures and preserved originals. Closed concave spoons replaced the tines; see `UPTMAIN_Spoonlift_2026-11-07` and source/NIF verification receipts. [Task 3]
- Cereal loop used 24 fps, 48 frames, matching frame 1/49 values, cyclic actions and food parented to spoon controllers; sample the loop, clearance and seam, and confirm playback. GIF/MP4 previews were encoded and checked. The animation remained Blender-only: static NIF reimport does not prove Creation Kit or game behavior. [Task 4]

## Failures and how to do differently

- The steamroller request was followed by recovery-crawler work; that does not establish steamroller completion. Inspect `UPTMAIN_Steamroller_2026-11-03` before claiming it was delivered. [Task 5]

- PyNifly can write a valid NIF while returning an empty operator status -> check for `CANCELLED`, file existence and independent read-back instead of requiring `FINISHED`. Compose parent and node-local transforms recursively for world bounds; direct `global_transform` was misleading. [Task 1]
- A procedural rebuild can discard manual scene edits -> snapshot the live scene and export that captured source. [Task 2]
- System ffmpeg gave `Unrecognized option 'start_number'` -> use project-local `imageio-ffmpeg`, then verify preview frame count and duration. [Task 4]

# Task Group: Fallout 4 carrying-test platform pull-down and controller repair

scope: Investigate the carrying probe pulling the player below a platform; controller/startup repairs are offline-validated but gameplay remains unverified.
applies_to: cwd=D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline; reuse_rule=use the evidence and stop-testing constraint for this study; inspect current code, staged study, profile and DLL state before further work.

## Task 1: Repair carrying-test platform pull-down, partial

### rollout_summary_files

- rollout_summaries/2026-10-21T11-21-19-3fBF-fallout4_carrying_controller_repair_and_menu_stall.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\10\21\rollout-2026-10-21T23-12-07-01a15e31-b843-7222-8dee-c5141d1c4d53_01a16017-aed2-7312-aa60-c427d38e4d1c.jsonl, updated_at=2026-11-14T10:07:47+00:00, thread_id=01a15e31-b843-7222-8dee-c5141d1c4d53)

### keywords

- carrying.py, experiment_startup.py, Papyrus, SetMotionType, MoveTo, SetPosition, controller_revision, BlockFixed13, rider below deck before start, CERemake.dll

## User preferences

- After repeated live comparisons the user said “Stop making useless tests. Problem clearly with scripts and code controlling physics” and “Find issue, fix” -> inspect and repair controlling code rather than requesting more near-duplicate observations; do not launch another game test without fresh permission. [Task 1]
- User reported ordinary jumping in QASmoke, the train cell without the carrying package, and a cell-only override, but pull-down with the probe -> investigate added references and scripts rather than assuming global gravity. [Task 1]

## Reusable knowledge

- `carrying.py` controller revision 2 removes `SetMotionType`, player `.MoveTo`, and platform `SetPosition` snapping; queued/starting/running state and a generation counter guard re-entrant starts and cancellation. `carrying.playtest` rejects studies with an outdated `controller_revision`. `experiment_startup.py` requests placement once after player and target 3D load, then cancels on 3D loss rather than teleporting again. [Task 1]
- 81 focused offline tests passed (`tests/test_carrying.py`, `tests/test_support_startup.py`; `test-output/support-followup-20261113/controller-repair-regression-final.log`). `object-projects/carry-study-20261111/build/carry-package-BlockFixed13/study.json` was compiled and staged outside Data, not installed or run in-game. `verification.json` records `repaired_runtime_verified: false`, restored profile/DLLs, no active game/session and unchanged Metro at that time. [Task 1]
- A transactional restore preserved an external `CERemake.dll` update and reapplied it after restoring the test profile; see `test-output/support-followup-20261113/dll-recovery/recovery.json` and `install-history/20261113-060856-8f03e603/receipt.json`. Do not overwrite the updated DLL with an older test backup. [Task 1]

## Failures and how to do differently

- Earlier native concrete-block comparisons also loaded the generated baked collision deck, so did not isolate the block; the byte-identical CELL-only override was normal. Ensure controls differ only in the factor being tested. [Task 1]
- Evidence narrows the fault toward probe additions but does not prove global gravity, water, collision, Havok, or any particular runtime cause; do not claim the offline repair fixed gameplay. Repeated live tests caused explicit dissatisfaction; honor the stop and pivot to code inspection. [Task 1]

# Task Group: Fallout 4 main-menu stall triage

scope: Unresolved main-menu loading report following carrying-test work; route to non-invasive current diagnostics.
applies_to: cwd=D:\SteamLibrary\steamapps\common\Fallout 4; reuse_rule=incident-specific hypotheses and prior tool failures are not a diagnosis; check current state before conclusions.

## Task 1: Diagnose stuck loading at main menu, unresolved

### rollout_summary_files

- rollout_summaries/2026-10-21T11-21-19-3fBF-fallout4_carrying_controller_repair_and_menu_stall.md (cwd=\\?\D:\SteamLibrary\steamapps\common\Fallout 4, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\10\21\rollout-2026-10-21T23-12-07-01a15e31-b843-7222-8dee-c5141d1c4d53_01a16017-aed2-7312-aa60-c427d38e4d1c.jsonl, updated_at=2026-11-14T10:07:47+00:00, thread_id=01a15e31-b843-7222-8dee-c5141d1c4d53)

### keywords

- Stuckloading at main menu screen, sStartingConsoleCommand, CERemake.dll, Fallout4.ini, f4se.log, HighFPSPhysicsFix.log, Papyrus.0.log, test-sessions/active.json, registered runtime ownership is missing

## Reusable knowledge

- Start with read-only process and profile state, `%USERPROFILE%\Documents\My Games\Fallout4\Fallout4.ini`, `Fallout4Custom.ini`, F4SE and HighFPSPhysicsFix logs, `Logs\Script\Papyrus.0.log`, and `Tools\FalloutAnimationPipeline\test-sessions\active.json`. The prior assistant did not launch or close the game; obtain authorization before such state-changing tests. [Task 1]

## Failures and how to do differently

- Diagnostics failed with `registered runtime ownership is missing` and `trusted Node process exited unexpectedly; kernel reset`; no cause was confirmed. Restore working diagnostics and inspect current evidence. A leftover `sStartingConsoleCommand=coc ...` or updated `CERemake.dll` was only a hypothesis. [Task 1]

# Task Group: E:\000UEProjects\Meshes Blender railway and tram asset production

scope: Build Western European railway/tram modular mesh assets in Blender, export per-asset FBX deliveries, and prove source/FBX/static-fit integrity; do not infer Unreal or gameplay validation.
applies_to: cwd=E:\000UEProjects\Meshes; reuse_rule=reuse the per-asset delivery and verification sequence for comparable local Blender builds only after confirming the active bridge endpoint, script paths, requested output folders, and asset-specific geometry requirements.

## Task 1: Build and verify modular railway and tram assets in Blender, success with an unconfirmed railway sub-batch

### rollout_summary_files

- rollout_summaries/2026-10-20T20-28-41-XptS-blender_railway_and_tram_asset_kit_production.md (cwd=\\?\E:\000UEProjects\Meshes, rollout_path=\\?\C:\Users\taavi\.codex\sessions\2026\10\20\rollout-2026-10-20T23-28-41-01a15b00-7ce9-7c00-8cc1-07da1a62a798.jsonl, updated_at=2026-10-24T19:45:08+00:00, thread_id=01a15b00-7ce9-7c00-8cc1-07da1a62a798, RailwayTrackKit assets 1–5 and TramSystemKit verified; RailwayTrackKit assets 6–15 remain unconfirmed)

### keywords

- Blender 5.2.2 LTS, RailwayTrackKit, TramSystemKit, 60E1, UIC60, B70, 1435mm-gauge, FBX, blender_bridge.py, 127.0.0.1:9876, verify_exports.py, verification.json, assembly_verification.json, delivery_sha256.json, empty-scene

- Related skill: skills/blender-static-mesh-delivery-verification/SKILL.md

## User preferences

- when creating railway/tram assets, the user explicitly requested: “create assets in Blender, export them to the meshes folder as `.fbx`, clear the Blender viewport/scene, and repeat the process for subsequent assets” -> use a per-asset save/export/preview/clear batch loop, not one final cleanup. [Task 1]
- when requesting Western European references and “blueprint inspiration” -> preserve metric units, 1,435 mm gauge, named 60E1/UIC60 and B70-style references/specifications in README/manifests, and distinguish approximation from exact manufacture geometry. [Task 1]

## Reusable knowledge

- Keep source `.blend`, mesh-only FBX, previews, JSON manifest, route/connection metadata, and a README together per asset folder. Independently reopen every source and import every FBX into a fresh Blender scene; check names/counts, vertices/triangles, bounds, UV layers, finite coordinates, positive volume, closed/non-manifold topology, end gauge, and special geometry constraints. [Task 1]
- Final cleanup must audit objects, collections, meshes, materials, cameras, lights, hidden leftovers, and orphan datablocks; save an explicit empty-scene file and receipt. `RailwayTrackKit` assets 1–5 passed this: five modules, 1.435 m imported end gauge, and zero objects/meshes/cameras/lights/materials in the final scene. [Task 1]
- In this checkout, `RailwayTrackKit\Tools\blender_bridge.py` sends complete script files through the Blender MCP add-on at `127.0.0.1:9876`; use standalone scripts for substantial Blender Python. Useful railway scripts are `Tools\build_tracks.py`, `Tools\verify_exports.py`, and `Tools\clear_live_scene.py`. [Task 1]
- `TramSystemKit` delivery verified 20 asset families / 250 mesh parts / 20 FBXs / 22 blend files. `verification.json`, `assembly_verification.json`, `live_empty_scene.json`, and `delivery_sha256.json` recorded `passed=true`, empty scene, static 12-wheel/platform/pantograph-fit checks, and 0 hash failures across 172 read-back files. [Task 1]
- Railway assets 6–15 have `Tools\build_tracks_06_15.py`, `Tools\verify_exports_06_15.py`, `README_06_15.md`, `build_manifest_06_15.json`, and `route_paths.json`, but no final successful `verification_06_15.json` was evidenced. Treat them as visual mesh/routing metadata only and recheck before claiming completion. [Task 1]

## Failures and how to do differently

- Symptom: gradient endpoint assertion fails at `1e-9` -> Blender/FBX roundoff needs a realistic tolerance such as `1e-7`. [Task 1]
- Symptom: previews reveal smooth ballast or overlapping crossing plates -> inspect previews before final verification; use a triangulated irregular ballast surface plus aggregate geometry, and partition shared crossing/frog geometry rather than stacking coplanar plates. [Task 1]
- Do not claim engine import, dynamic swept-path, gameplay, vehicle rigging/driving, signalling, passenger logic, wheel-flange simulation, or switch animation from source/FBX reimport and static-fit checks. [Task 1]

# Task Group: PSH project helper tools and UModel trilogy-export continuation

scope: Continue or inspect the current UE 5.8 PSH project and its local helper/export workflow; use for truthful status checks, UModel Mass Effect trilogy exports, and preserving unverified input requirements.
applies_to: cwd=E:\000UEProjects\PSH; reuse_rule=the current project is PSH, not the older ProjectSH checkout; recheck process/log status and explicit paths before acting because this evidence is a dated ad-hoc note, not a completed rollout. [ad-hoc note]

## Task 1: Preserve PSH helpers and export continuation state, status unverified

### rollout_summary_files

- extensions/ad_hoc/notes/20260915-psh-project-helper.md (cwd=E:\000UEProjects\PSH, rollout_path=not applicable (authoritative ad-hoc note), updated_at=2026-09-15 (date from note filename), thread_id=not applicable; no restart performed and current export completion unknown) [ad-hoc note]

### keywords

- E:\000UEProjects\PSH\PSH.uproject, UE 5.8, ProjectHelper.cmd, Export-Trilogy.ps1, I:\UEViewerExports, D:\UEViewerExports\ME1, umodel_win32 (3), exit 2, exit 3, ME1 package 5230, I inventory, Q wheel, J journal, X bypass

## User preferences

- when preserving project tooling, the note records that the user explicitly requested "reusable applications and notes for future efficiency" -> retain lightweight helper entrypoints, their documentation, and clear continuation state rather than rediscovering the workflow. [Task 1] [ad-hoc note]

## Reusable knowledge

- The current inspected UE 5.8 project is `E:\000UEProjects\PSH\PSH.uproject`, distinct from `E:\000UEProjects\ProjectSH`. The local helper entrypoint is `E:\000UEProjects\PSH\Tools\ProjectHelper\ProjectHelper.cmd`; read-only scripts cover export status/free space, Unreal log diagnostics, and project/plugin/source snapshots. Optional JSON reporting is the only stated write. README, HANDOFF.md, and `Tests\Test-Helpers.ps1` are colocated. [Task 1] [ad-hoc note]
- UModel-side helpers live at `C:\Users\taavi\Downloads\umodel_win32 (3)`. `Export-Trilogy.ps1` queues ME1/ME2/ME3 to `I:\UEViewerExports`; it reads ME1's old completion markers from `D:\UEViewerExports\ME1`, where successful ME1 assets remain. The single-game helper defaults to E:, so always pass an explicit output path. Keep each game's source isolated to avoid texture-cache collisions. [Task 1] [ad-hoc note]
- The stated gameplay inputs are requirements, not implementation evidence: I inventory, Q wheel, J journal, Enter menu advance, X bypass; E sprint may conflict with dialogue. Keep source/build/runtime evidence distinct. [Task 1] [ad-hoc note]

## Failures and how to do differently

- A queue pass may finish with failures (exit 2); it stops on low space (exit 3) or fatal errors. Completion does not mean every package exported -> inspect the final summary/failure record rather than treating queue advancement as success. [Task 1] [ad-hoc note]
- At the recorded validation, no queue/export process was running and the latest I: launcher log ended at ME1 package 5230 without a final summary; cause was unknown and no restart was performed -> refresh status next time and do not assume the export is running or complete. [Task 1] [ad-hoc note]

