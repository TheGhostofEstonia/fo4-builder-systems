# Production tools — current implementation

This release expands the remaining roadmap with usable offline tools and compiled runtime prototypes. Creature authoring now supports independent skeletons, generated ground-creature role graphs and native ragdolls. Native CK animation metadata and gameplay remain separate validation gates. Native CK mesh painting, reliable train passengers, general NPC locomotion integration, frame-accurate paired interactions and true live engine reload remain unresolved.

## Start here

Restart **Launch Animation Pipeline.cmd**. **Checks and projects** now includes **Production build JSON** and **Build production project**. The included `examples/production-build.json` builds an interaction controller, a door mechanism, its distributable package and a locomotion-controller fixture. The fixture deliberately uses the same clip in every slot to exercise compilation; use `examples/production-locomotion-vanilla.json` for the five actual donor movement clips.

**Behavior subgraphs → Edit state graph** opens the new state-transition designer. Clip creation and editing remain in **Edit clips**. The graph editor saves changes with an exact-byte rollback receipt and rejects concurrent project edits. A valid graph file still needs Build & check and a game test before publication.

The production-suite examples write to `test-output/production`; building them does not install or activate them. Creature Studio and the separately installed Rat Lab have their own workflow and evidence below.

## Feature coverage

| Roadmap feature | Current deliverable | Remaining work |
|---|---|---|
| Contact correction and calibration | Previous milestone: conservative offline foot locks, limb-scale calibration, authored wrist offsets | Hand/body penetration, grip inference and runtime terrain contact |
| Complete locomotion | Five-role project generator plus optional Jog/Sprint tiers and StartWalk/StopWalk transitions; a compiled controller with smoothing, hysteresis and hold times; thresholds derived from clip speeds; clip checks in `locomotion-report.json`; real donor-clip rebaking with events; a packed linked graph | Blend spaces, AI integration, intent-based turns, directional (strafe/back) roles and fresh game validation |
| Behavior authoring | Visual state/transition editor plus creature-specific role authoring for locomotion, repeatable attacks and native ragdoll; real HKX pack/readback | Freeform conditions/layers, flying/swimming routes and ordinary human gameplay graph integration |
| Creature authoring | Saved-copy Blender export, independent skeleton/ground graph/native ragdoll, Race/NPC/skin/body-part records, AI presets/stats, typed record searches, native CK speed/offset metadata generation and validation, checked package and asset-only updates | Per-creature gameplay validation, multi-addon donor skin mapping and more movement families |
| Character/object interactions | Compiled multi-role playback controller and explicit CK property-binding instructions | Frame synchronization, AI reservation, safe mid-scene interruption and save/load recovery |
| Moving passengers | Compiled ride probe and route-relative drift analysis | Actual carrying solution for activator-based trains, collision/contact and passenger navigation |
| Interactive mechanisms | Named-state controller, automatic per-part pose export, four-sequence NIF and activator package | Moving collision, production persistence/interruption tests and richer mechanical constraints |
| Collision/ragdolls | Static collision exporter with NIF readback; editable fitting prototypes; native Havok skeleton/controller/capsule ragdoll builder and decoded audit | Anatomical tuning and each new creature's solver/gameplay validation |
| Event validation | Required-event, count and timestamp audit of decoded HKX | Engine-delivery capture correlated to gameplay effects |
| Visual regression | Repeatable saved-preview renders and pixel-difference measurements | Semantic defect detection and matching in-game captures |
| Incremental builds | Dependency graph, file/tool hashes, changed-output detection, exclusive process lock | Broader semantic dependency extraction and production-scale performance tuning |
| Iteration bridge | Local watch mode rebuilds changed inputs using existing pipeline APIs | Blender save integration and controlled game/cell/actor reload |
| Mod packaging | Data ZIP, ESP master/model/script checks, binary asset-path scan, guarded install and rollback | Exhaustive dependency resolution, automatic repair, BA2 generation and platform distribution testing |
| Native CK mesh painter | Native boundary investigated; existing Blender painter retained | Verified paint-hit hook, stroke/undo/save integration and texture refresh |

## Incremental builds and local watch

Run from the pipeline folder:

```powershell
& 'C:\Python314\python.exe' production_build.py examples/production-build.json
```

Run again to reuse checked outputs. Add `--watch` to keep this local process watching for changes; Ctrl+C stops it. `--iterations 2` bounds a smoke test. Nothing schedules a background automation or modifies game settings.

Tasks have unique `id`, `kind`, `inputs`, `outputs`, optional `depends`, and a `project`. Available kinds are `animation`, `object`, `behavior`, `author`, `physics`, `visual`, `events`, `package` and explicit `command` argv. List all source assets/folders in `inputs` and all deliverables in `outputs`; files inventoried by the authoring backend are checked too. Dependency cycles, missing inputs, outputs inside source inputs and competing builds are rejected. A watch build may regenerate its own staged output, so keep manual asset editing in source folders.

`command` executes explicit argv without a shell. It is intended for locally authored build steps; only put commands you intend to execute in a project. Cached outputs are reusable only while hashes match. Receipt/log files are in the configured build-cache directory.

## State graphs

A behavior project can add:

```json
"transitions": [{"from": "Idle", "to": "Wave", "event": "FAP_Greet"}]
```

The backend writes this into the source state's transition array. One source-state/event pair may have one destination. Reserved probe/completion event names are rejected. Set `external_entry: false` on a state to omit its global wildcard entry. Default global entry and existing one-shot `return_to` behavior are preserved. The graph compiler does not yet provide conditional blend spaces or layered animation graphs.

## Interactive door demo

Build `examples/production-mechanism.json` with `production_authoring.py`. This compiles `FAPDoorDemoMechanism.pex`, exports `Mechanism.nif` with Closed/Opening/Open/Closing sequences and creates `FAPMechanism_FAPDoorDemo.esp`. The activator has the controller script attached. Part poses specify translations in meters and rotations in XYZ degrees. State `from` identifies the starting pose; `duration` controls transition time. The demo generates simple geometry; for custom applied mesh parts add `source` and matching part names. A source part turns around its own object origin, so place that origin on the hinge. Its pose `location` is an offset from that origin. Mirrored (negative-scale) parts are exported right side out. The NIF, preview and report are built in a `.fap-staging-*` folder and replace the previous outputs only after the sequence/controller read-back passes (since 8 November 2026).

The build produces `package-spec.json`. Package it with:

```powershell
& 'C:\Python314\python.exe' asset_package.py stage test-output/production/mechanism/package-spec.json test-output/production/mechanism-package
```

`asset_package.py install <package.json>` performs the reversible install; close the game and CK first. Installation does not enable a plugin. Load the generated ESP in CK, find **FAPDoorDemoActivator**, and place it in your test cell. The sample has visual movement without moving collision. Installed-file edits cause an update refusal. Roll back using `workflow.py rollback <receipt.json>`; receipts are under `Tools/FAPPackageHistory` in the chosen game directory.

## Coordinated interactions

`examples/production-interaction.json` generates a compiled controller and `bindings.json`. Attach the generated script to an activator in CK. Assign each role's Actor/ObjectReference and Anchor, and each actor's start/stop Idle properties. An object role needs both `sequence` and `stop_sequence`. Activation aligns all participants, requests playback, then stops after the configured duration; another activation or cell detach cancels it. The code checks role availability, actor death/combat and playback acceptance before continuing. Calls are sequential Papyrus operations: this does not establish frame-accurate synchronization or a complete interruption/reservation system.

## Creature staging (legacy donor wizard)

`examples/production-creature.json` builds an independent molerat donor clone and Race/NPC plugin. It currently has an empty FBX input directory, so it retains the donor animations. Put matching donor clip FBXs into its `animations` folder to replace clips. `donor_race` and `donor_npc` must identify a matching vanilla Race and untemplated NPC. The wizard rewrites textual donor-relative paths and behavior-project slots, preserves opaque donor data and does not overwrite vanilla records. It does not solve custom armor/skin/ragdoll registration. The staged molerat plugin has not been loaded or tested in game.

## New creature authoring

Open **CK WORLD TOOLS > Creature Studio...**, Animation Studio's **Creatures** tab, `Launch Creature Studio.cmd`, or Blender's **Fallout > Creature authoring > Open Creature Studio**. The workflow creates independent Race, Actor, Skin Armor, Armor Addon and optional body-part records. The native molerat record template supplies compatible record defaults; the new authored-graph route uses your own skeleton names and hierarchy. See [native rig authoring](NATIVE_RIGS.md) for physical limits.

The six main tabs are **Start**, **Animations**, **Physics**, **AI**, **Review** and **Advanced**. Review contains readiness, attachments, CK handoff, full reports and the operation log. Advanced preserves the project fields, full CK data and additional assets.

1. On **Start**, choose **Author a new ground-creature graph**, an identifier and a display name. Alternatively, Blender's **Create > New ground creature** creates the same draft with starting AI. Save outside game Data. No manual FormIDs are needed; legacy donor fields are under **Advanced template settings** with **Reuse existing creature graph**. Existing projects retain their inherited-graph mode.
2. In Blender, select the weighted meshes and rig, choose the same saved project JSON and list/export the rig's Actions. **Export creature from a saved copy** publishes the skinned NIF, animation skeleton/profile and selected FBXs without clearing or rebuilding the live scene. Use **Open Creature Studio** to continue with that project. Mesh export uses authored game units with no implicit 75x scale.
3. On **Animations**, assign **Idle**, **Walk**, optional **Run**, and an **Attack** such as Bite. Add more attacks with distinct names and engine events, such as `meleeStart_1` and `meleeStart_2`. Each attack needs an authored `HitFrame` or a valid hit time. Walk/run clips need forward root-bone travel; cycling legs in place can leave the actor stationary. Optional turns and death clips are supported. The preview shows the fixed native locomotion/attack contract; native death may enter ragdoll directly, so a death clip is not a guaranteed phase before collapse.
4. On **Physics**, read the exported bones, optionally choose a separate head bone, then **Generate from exported rig**. Review the suggested capsule bodies, physical parents, endpoints, radii, masses, joints and controller clearance. This is a heuristic physical draft, not an anatomical fit or solver validation. Full joint settings remain editable in the physics JSON.
5. On **AI**, choose a timid, defensive or hostile preset, set health/damage/speed, and use labelled AI fields or **Inherit**. Typed attachment searches let you choose combat styles, factions, packages, spells, keywords and other records by name. Explicitly applying a preset changes its AI/faction fields; unrelated advanced data remains. On **Advanced > CK data**, omitted fields inherit template values and explicit arrays replace collections, including `[]` to clear. `race_spells` and NPC spells are separate; `attack_spell: null` clears inherited melee effects. Add materials, textures, morphs, audio and scripts through **Advanced > Assets**.
6. Save and **Check project**, then complete **Build staged creature → Generate CK animation data → Install checked creature → Install CK animation data**. Build converts authored clips and produces the native skeleton, graph, ragdoll and linked records in a private staging directory. Metadata generation invokes the native CK process separately. Readiness identifies missing roles, root travel, attack timing and publication requirements. Missing or invalid CK speed/offset metadata must be resolved even if assets pack successfully; an exit code alone is insufficient.
7. Review the attachments and generated `CK-handoff.html`. Installation uses recoverable file transactions and does not activate plugins or change load order. Close the game and CK before replacing installed files. In CK, load the generated ESP and find `<Identifier>Race`, `<Identifier>Actor` and its skin records. Native editors retain the full AI, inventory, dialogue/voice, movement, attack, sound, script and body-part settings. Donor actor scripts are intentionally not copied.
8. Save native CK edits normally. Later, rebuild and use **Update assets only** to preserve Actor/Race/AI edits; full installation refuses to replace an edited ESP. An asset-only update cannot apply changed native record settings, such as a new attack configuration. Apply those changes in CK or use a fresh, unedited full installation.

The project remains version 1, `kind: creature_project`. Its optional `behavior` field points to a `creature_behavior` role recipe; clip paths are relative to that recipe's folder. Its optional `physics` field selects native physical settings. Save As copies the behavior recipe and rebases its clip paths. Saving and publication reject conflicting external edits and stale inputs. CLI commands remain available through `python creature_project.py --help`.

Build automatically writes graph-specific native IDLE action-to-event registrations for movement, available turns, initialization and ragdoll/death. Initialization distinguishes living and dead actors. No manual Animation Manager setup is needed for these supported mappings; walk/run gait selection uses native graph variables and speed data.

The generated graph also provides the native equip/unequip handshake, calm/combat movement branches and return from finished attacks to combat readiness. These connections use native AI targeting and pursuit without a Papyrus movement controller; visible movement and pose behavior still require validation. Inventory and typed death-item/loot attachments remain native CK data to author and review, rather than generated loot rules. Handheld weapon, furniture, swimming and flying behavior need their own graph features.

For authored ground graphs, Build retains a valid walk/run Movement Type default or assigns a typed native default, using the stock molerat movement type as a compatible fallback. It disables inherited warning-radius behavior because this graph has no warning states. Inherited donor graphs keep their original movement and warning settings.

The current full reference is the [FullCreature project](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/FullCreature/FullCreature.creature.json) and [editable Blender source](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/FullCreature/FullCreature.blend): complete rat art and a 44-bone rig using a new Idle/Walk/Run/Bite graph. Generated BPTD Root18 restored visibility. The movement-flag correction, build `20261118-153717-125d648a` and fresh CK data are installed. The [latest passive run](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/full-restage-20261118-153716/runtime-proof.json) passed native runtime checks: 96 samples, Run entered at 6.391 seconds, 453.63 game units of approach toward the stationary player, 21 Run entries, 80 Bite entries, 80 HitFrames and 84 player-health damage. Test profile, runtime files and temporary files were restored. The user said, “Did not notice whether legs moved. Other systems function.” Leg motion and complete visual poses remain unconfirmed; no new visual ragdoll or player-blocking result is claimed. Changed inputs require fresh build/metadata and game checks.

The [historical invisible-actor run](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/full-creature-passive-proof-20261118-1456/native-proof.json) recorded 65 Bite entries and 84 damage, with short-range walking only after the player approached. Those earlier metrics did not establish long-range pursuit or rendered poses; the stationary-player evidence comes from the latest run above.

[NewAnatomy](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/NewAnatomy/NewAnatomy.creature.json) remains the historical minimal skeleton-vocabulary example; use FullCreature for the complete asset workflow.

To reuse a vanilla graph, leave `behavior` absent and use the inherited-graph route. Blender's exact donor template remains available. Preserve that graph's semantic animation/physical bone prefixes; custom physics permits changed proportions and appended bones, and retained clips are retargeted. Float/additive fallback clips need authored replacements. The new route currently targets ground creatures; flying, swimming and arbitrary Havok modifier networks need separate development. Material scanning is conservative. Offline checks do not establish navigation, damage, event delivery or game appearance.

The separate **Rat Lab** demonstration is opened through `Launch Rat Lab.cmd`. It uses F4SE in borderless mode, automatically selects its isolated plugin set and restores the previous INIs/load order when the game exits. Its cell is `FAPRatLab`; its editable source and evidence are linked by `rat-lab-delivery.json`. The normal project installer does not enable plugins.

The installed inherited-graph `RatLab` example has an authored 44-bone rig, 20 capsule bodies, 19 joints, 15 replacement animation inputs, custom materials/textures and independent native actor records. Clean Blender/FBX/NIF/HKX readback and 112 regression checks passed. An F4SE game check confirmed native pursuit and repeated bites; a temporary native-death test confirmed the corpse falls, settles and remains visibly supported by the floor. Those earlier checks cover the inherited-graph rat in the open test room; they do not establish appearance or ragdoll results for FullCreature's new graph. Evidence and editable source are linked by `creature-authoring-delivery.json`. Temporary test scripts and cell changes are restored after testing.

Implementation references: the installed game and [xEdit's FO4 record definitions](https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.6/Core/wbDefinitionsFO4.pas) define the native record layouts; [PyNifly's skeleton exporter](https://github.com/BadDogSkyrim/PyNifly/blob/main/io_scene_nifly/hkx/export_hkx.py) documents the supported FO4 skeleton target. The local pinned exporter and Rust CE archive decoder are used rather than changing live archives or upgrading interactive PyNifly implicitly.

## Physics fitting

Run `blender_physics_fit.py` through configured Blender using `--background --factory-startup --python-exit-code 1 --python <script> -- <project.json>`, or a production task with kind `physics`.

Project `kind: static_collision` takes `source`, `output`, `objects` and optional `triangle_limit`, exporting isolated NIF copies through the existing concave-collision backend. `kind: ragdoll_fit` instead takes `armature`, optional `bones`, `density` and `radius_ratio`; it saves editable `RagdollFit.blend` capsule bodies and 30-degree joint-limit prototypes. It **does not write an FO4 Havok ragdoll**. Fit dimensions are Blender scene units. Review units, masses and limits before any physics work.

## Visual and event regressions

`visual_regression.py --before <preview.blend> --after <preview.blend> --frames 1,60 --output <directory>` renders both saved previews and reports pixel RMS and the fraction of pixels over a threshold. Use the same mesh, camera, render settings and intended comparison times. Different cameras/materials also produce differences; the tool does not infer whether the change is good or bad. Tests found zero differences for an identical preview and about 10% changed pixels between two different poses.

`event_audit.py clip.hkx --required HitFrame --report audit.json` checks decoded timing and required event presence. Production `events` tasks can also specify rules such as `{"event":"HitFrame","time":0.4,"count":1,"tolerance":0.03}`. Missing or out-of-range events block that build step. This does not prove the game delivered the event or applied damage.

## Passenger evidence and native limitations

`passenger_probe.py build <output>` compiles a probe. Attach it to a test activator, assign Rider and Platform, and activate it to restart the platform sequence and record rider positions. `passenger_probe.py analyze <Papyrus.log> <object-project.json> --center X Y Z` compares those measurements with the route and the initial seat offset. It detects drift candidates; it does not attach/carry the player and does not certify collision or reliable transport. Use only one recorded run per analysis.

The installed `Actor.psc` declares `SetVehicle(Actor)`, which cannot directly mount a rider to our activator train. `ObjectReference.AttachTo` is documented there as supporting created references only. No new native hook was deployed. REA opened the exact CK binary (SHA256 `222fd0aad949e76721d85c922ae508ada6816ba2f3e1fc11647c7239c24c2e13`), but its Landscape string query timed out after 300 seconds, yielding no function-level evidence. The analysis session was closed. CKPE's source exposes object picking; integrating an actual mesh-paint brush still needs verified undo/save/material update hooks and runtime testing. The stable native bridge is retained.

## Verification and rollback

`test-output/production-suite-verification.json` records the completed checks and unresolved work. Test controllers compile with the installed Papyrus compiler. Explicit graph transitions pass real pack/unpack comparison. The mechanism NIF contains four named sequences, each controlling both parts. Source geometry is preserved through static-collision and ragdoll-fit tests. Packages and process locks are tested in temporary directories. These production-suite offline checks do not establish native CK integration or creature/locomotion/controller gameplay; use each feature's separate current reports and gameplay evidence.

Pre-change UI/behavior sources are under `backups/suite-20261107-140637`; new tools are separate files. Existing game assets were not replaced. Graph-designer edits and explicit package installs use rollback receipts; generated staging directories may be discarded after preserving any manual changes.
