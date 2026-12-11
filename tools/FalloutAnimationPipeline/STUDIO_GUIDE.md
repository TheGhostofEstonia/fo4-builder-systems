# Animation Studio 3.5

**Creature authoring v3:** open **CK WORLD TOOLS > Creature Studio...**, `Launch Creature Studio.cmd`, or Blender's **Fallout > Creature authoring > Open Creature Studio**. Use **Author a new ground-creature graph** for your own bone names, hierarchy and animations. Existing projects keep their inherited-graph route. See [the complete creature workflow](PRODUCTION_TOOLS.md#new-creature-authoring).

Blender's **Create > New ground creature** starts the same draft with a name, identifier and AI preset. Legacy donor FormIDs are under **Advanced template settings** when **Reuse existing creature graph** is chosen. Export selection and live scene edits are retained; selection checks establish export readiness only.

Creature Studio has six main tabs: **Start**, **Animations**, **Physics**, **AI**, **Review** and **Advanced**. Start creates the project without requiring native record IDs. Animations assigns roles and attack events; Physics edits capsule bodies/controller settings; AI provides presets, stats and record-name searches. Review contains readiness, attachments, CK handoff, reports and logs. Advanced retains project fields, full CK data and extra assets.

Begin with **Idle**, **Walk**, optional **Run**, and an **Attack** clip. Add more attacks with unique engine events and a hit time or authored `HitFrame`. Walk/run clips need forward root-bone travel. The role preview groups locomotion and attacks; native death can enter the ragdoll directly, so an optional death clip is not a guaranteed phase before collapse.

Build automatically creates graph-specific native action-to-event registrations for movement, available turns, initialization and ragdoll/death. These supported mappings need no manual Animation Manager setup. New ground graphs receive a native walk/run movement default and disable inherited warning-radius behavior, since they have no warning states. Existing donor graphs retain those original settings. Walk/run gait selection remains controlled by the graph's native variables and speed data.

The generated graph handles native equip/unequip notifications and connections between calm movement, combat readiness and attacks. These use native AI without a Papyrus movement driver; validate visible movement and attack poses for each build. Review inventory, death items and other gameplay attachments in Advanced/native CK for each creature.

The publication sequence is **Build staged creature → Generate CK animation data → Install checked creature → Install CK animation data**. Each step checks current inputs. A successful asset build alone does not establish CK speed/offset metadata or gameplay. Rebuild and regenerate metadata after changing inputs.

The current full reference is [FullCreature](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/FullCreature/FullCreature.creature.json), with its [Blender source](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/FullCreature/FullCreature.blend), complete rat art/rig and a new Idle/Walk/Run/Bite graph. BPTD Root18 restored visibility, and the movement-flag correction is built and installed with fresh CK data. The [latest passive runtime report](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/full-restage-20261118-153716/runtime-proof.json) confirms autonomous approach toward a stationary player, 80 Bite entries, 80 HitFrames and 84 player-health damage. The user confirmed other systems function but did not notice whether the legs moved. Leg motion and complete visual poses remain unconfirmed; no new visual ragdoll or player-blocking check is claimed. Earlier invisible-actor telemetry, including the old 65-Bite run, did not establish long-range pursuit.

**Skeletons and ragdolls:** generate a physical draft from the exported rig, choose an optional head bone, then review capsule sizes, masses, joints and controller clearance. Generic drafts support the new-graph route; inherited graphs retain their semantic bone requirements. See [native rig authoring](NATIVE_RIGS.md). `Launch Rat Lab.cmd` remains the separate inherited-graph test room, launched through F4SE in borderless mode with profile restoration on exit.

For the expanded production build, graph editor, interaction/mechanism controllers, donor-creature staging, visual comparisons and packaging tools, see [PRODUCTION_TOOLS.md](PRODUCTION_TOOLS.md). That guide tracks runtime prototypes and unresolved native/game features separately from verified offline tooling.

## Contact correction milestone — 7 November 2026

Saved projects can now add `"corrections": "contact-corrections.json"`. The optional pass runs on an isolated FBX before timing compensation and Havok conversion. Existing projects keep corrections off. Start with `examples/contact-wave.project.json` in **Checks and projects**: **Check project**, then **Run project**. It exports to `test-output/contact-demo`, builds a scrubbable preview and has no NPC publication target.

`examples/contact-corrections.json` enables conservative automatic foot-plant candidates on human `LLeg_Foot` / `RLeg_Foot` chains. It uses world-space height and speed, blends corrections at the segment boundaries and rejects excessive correction distances or unreachable leg targets. It preserves segment lengths, authored foot orientation and the Root trajectory. A detected contact is a heuristic; inspect the preview before publishing. It assumes a stationary flat support surface during each lock. Stairs, moving vehicles, intentional foot slides and runtime terrain adaptation require different handling. The operation does not solve hand/body penetration or provide runtime IK.

For precise control, set `auto_feet` false and add `"contacts": [{"bone": "LLeg_Foot", "start": 1, "end": 31}]`. Frames are one-based samples relative to the clip at its imported FPS; end is inclusive. Ranges must fit the clip, must not overlap on the same foot, and must allow both blend ramps. Explicit ranges on a foot override its automatic detection. Feet without explicit ranges can still use detection when `auto_feet` is true. The anchor comes from the first fully weighted sample. `max_correction_units` caps the permitted authored drift; out-of-reach legs fail instead of stretching.

Wrist calibration can add `"rotation_offsets_degrees": {"RArm_Hand": [0, 0, 15]}` (or `LArm_Hand`). XYZ angles are relative to the imported bone's local axes. Offsets are authored adjustments, not automatic detection of a correct grip. Begin with small values and inspect the skinned preview. The clip's exact native skeleton preservation path remains active before this optional correction pass.

Automatic retarget scale calibration for other rigs now uses the median of available arm/leg segment-length ratios, falling back to stature when there are too few segments. This reduces dependence on the source's T/A pose. `retarget-report.json` contains the segment ratios and flags proportion differences exceeding 15 percent. Exact native rigs retain their authored transforms without this recalibration.

Conversion receipts include `contact_correction`, input-setting hashes and the correction-code hashes. The detailed report lists contact candidates, before/after lock RMS error and maximum solver error. Folder conversion invalidates a cached corrected export when its settings or solver changes.

Compare decoded clips with `python workflow.py compare before.hkx after.hkx --loop --report comparison.json`. This reports joint movement, foot-slide candidates, warnings and extracted root-motion summaries. A numerical improvement does not establish natural posing or physical contact. Automatic screenshot/mesh-penetration regression testing is still future work.

CLI conversion also accepts `--corrections path/to/settings.json`. Sources and live game assets are not edited by the correction pass. Remove the project field to disable it; normal HKX overwrite backups and installation rollback remain available. Pre-change pipeline sources are in `backups/contact-correction-20261107-135648`.

## Export reliability update — 7 November 2026

On **Checks and projects**, use **Check project** before **Run project**. It resolves saved paths, checks the source, profile, mapping, annotation sidecar, preview files and basic NPC settings, and reports the intended output without starting Blender or writing exports. Runs perform this check automatically. The workflow report includes input hashes; inputs changed during conversion cannot be published through that run.

CLI equivalents: `python workflow.py check examples/studio-project.json` and `python object_project.py check path/to/object-project.json`. These are file/settings checks; FBX rig quality still needs **Check FBX**, conversion and preview.

Object project source/output paths now resolve relative to the JSON file, including desktop preview/report/publish actions. A build retains `resolved-object-project.json` and hashes the source `.blend`, project, model and station mesh. Rebuild after editing any of those inputs. Staging checks both NIFs; publishing also checks the staged compiled script and its source.

Object publishing now protects every mesh/script destination against later edits, and commits its ownership registry in the same reversible transaction as the assets. Older object plans require a fresh build and stage. Existing installation receipts remain usable for rollback. Tests use scratch game directories; this update does not publish new live game content.

For behavior projects, use **Behavior subgraphs > New project / Edit clips > Build & check**. FBXs convert automatically and the saved-project workflow connects graph export, test actor and CK metadata without selecting intermediate receipts. **Build & test** adds the recoverable game probe. See [BEHAVIORS.md](BEHAVIORS.md) for the current experimental integration limits and publication checks.

## Goal and result

Create an animation, convert it, inspect the decoded result, publish it to a custom NPC or interior, and iterate without replacing your edited source ESP. Start `Launch Animation Pipeline.cmd`. New pages are **Publish to NPC**, **Checks and projects**, **Animated objects**, and **Game test**. Pages scroll on smaller screens; tasks share the log below them.

## Implementation and verification

| Feature | Implemented behavior | Limit |
|---|---|---|
| NPC publisher | Dependent ESP, Idle, compiled playback script, validated HKX, load order | Regular nonlocalized source ESP; binding affects all instances of that NPC base |
| Clip update and rollback | HKX-only update; exact-byte backups and rollback receipts | Repeat timing stays unchanged; rollback refuses later edits or damaged backups |
| Blender integration | Selected rig, active Action, baked FBX export, conversion, QA, optional preview/publishing | Uses your existing authoring controls; does not generate an IK rig |
| Diagnostics | Loop seam, abrupt joint changes, foot-slide candidates, wrist/chest proximity, root travel | Review heuristics, not contact IK or true mesh collision |
| Preview | Full scrubbable clip on real NIF skin weights, male/female or custom meshes, root trajectory | Blender preview; human head is an orientation prop |
| Custom models | Matching skinned NIF, FO4 x64 skeleton and exact profile | Race, behavior graph, physics and game records remain asset-specific |
| Object editor | Parts, origins, axes, units, circular/closed sampled route, acceleration, stations, doors and wheels | Visual mechanism; no moving passenger collider, banking solver or navmesh generation |
| Navigation | Optional destination: walk there using normal pathfinding, then play | Requires reachable navmesh; AI packages can interrupt |
| Root-motion audit | Extracted data, trajectory preview, Papyrus actor-displacement comparison | Experimental custom graphs are available separately; their movement support still needs game verification |
| Game harness | Recursive masters, fresh coc session, backup/recovery of all three INIs and both plugin lists | Standard Fallout4.exe; visual quality still needs a game check |

Tests exercise real Blender export, Havok conversion, Papyrus compilation, NIF controllers/skinning, decoded animation and deformed hand vertices, file transactions and interrupted test-profile recovery. New publications and the generalized object builder have not been played in Fallout 4 during this implementation. Existing lab/train tests are separate evidence.

## 1. Animate in Blender

Install `dist/FalloutAnimationStudio-3.2.0.zip` through Preferences > Add-ons > Install from Disk and enable **Fallout Animation Studio**. The pipeline already updated the installed copy for Blender 5.2 (receipt under `install-history`); restart Blender to load it. Open the 3D View sidebar's **Fallout** panel.

1. Open a copy of `examples/HandWave.blend` or your own rig with a real neutral rest pose.
2. Create an active Action and use a 30 fps scene (24/25/48/50/60/100/120 also work; other rates are rejected). The Action's own frame range is exported unless **Export the Action frame range** is off.
3. Select exactly one armature and apply object scale. FBX export bakes animated constraints.
4. Pick the skeleton profile from the dropdown (or type a profile JSON path) and the root-motion mode; **Auto** detects Root travel. The pipeline folder, Python executable (found on PATH if the configured one is missing) and export scale are under **Options**. Native Fallout rigs normally use scale 1; do not assume every file needs 75x.
5. Select loop checking and preview body, then **Export, convert and check animation**. The status box shows the failure reason when a job fails; **Open log** and **Open output** jump to the files. Output includes FBX, HKX, QA JSON, workflow report and conversion logs.

`in_place` rejects traveling Root motion; `planar` extracts XY travel and Z yaw; `full` also extracts Z travel. Conversions compensate for FBXImporter's dropped terminal sample, so endpoints and loop seams match the source (see README "What changed in 3.1").

## 2. Publish to a custom NPC

1. Save the NPC in a regular nonlocalized ESP inside Data. A unique base is best for a dedicated actor. The existing FAPAnimationLab.esp is supported.
2. Select its source ESP and the converted human third-person HKX on **Publish to NPC**.
3. **Load NPCs**, choose the NPC base and a stable identifier such as `MyGreeting`.
4. Set start delay, repetition and gap. Repeat interval uses decoded duration plus the gap, with a minimum 0.1-second gap.
5. Optionally enter a destination REFR FormID defined in the source ESP. The actor uses normal walking before playing; this does not build a navmesh or locomotion graph.
6. **Stage NPC binding**, then **Review plan**. This writes `published/MyGreeting/FAP_MyGreeting.esp` and compiles its script without modifying the source ESP.
7. **Publish staged plan**. Changed source/staged files and externally edited generated plugins are rejected. Required masters must already be enabled.

Installed output: `Data/FAP_MyGreeting.esp`, `Data/Meshes/Actors/Character/Animations/FAPPublished/MyGreeting.hkx`, and `Data/Scripts/FAPPublishedAnimation.pex` plus its source under `Scripts/Source/User`.

Unrelated NPC subrecords, AI packages and supported VMAD scripts are retained. Old lab playback scripts are replaced on this override to avoid competing timers. Unsupported VMAD property types fail clearly. Existing saves can retain old script instances/properties; validate in a fresh test session.

Reuse the **same identifier** to update duration/timing. A second publisher binding on the same NPC base is rejected; roll back the first before replacing its identifier.

## 3. Update and roll back

Choose a new HKX, refresh animation slots, select the existing slot and **Update HKX only**. ESPs, scripts, cells and existing repeat timing stay unchanged. Re-publish the generated binding if its new duration needs new timing. Close the game before installing files; restart it to clear cached animations.

Installation receipts are under `install-history`. Select a receipt on **Checks and projects**, then **Roll back installation**. Target and backup hashes are checked before changes. Later edits cause a refusal, so preserve/review them first. Roll back installs in reverse order.

Legacy `game_test/deploy_lab.py` now defaults to clip-only updates; `--dance-animation` updates the dance clip. `--reinstall-lab` explicitly replaces the lab with its original staged ESP and removes later CK edits. It is not needed for iterations.

## 4. Save a project

Copy `examples/studio-project.json`. Relative paths resolve against its directory. It stores source/output, profile, retargeting, motion, mapping, loop checks, preview body and optional NPC binding.

```powershell
python workflow.py run 'C:\Animations\MyProject.json'
python workflow.py run 'C:\Animations\MyProject.json' --publish
```

Without `--publish`, the NPC binding is staged only. In Blender, choosing a project reuses its configuration and overrides its source with the current export. **Publish configured NPC after conversion** enables installation after successful conversion.

Custom preview fields: `preview_meshes` is a list of skinned NIF paths in one directory; `preview_skeleton` is an optional skeleton NIF. `profile` accepts an installed identifier or explicit JSON path, including a matching model-export profile.

## 5. Export a custom skinned model

Select one armature and its skinned meshes. Apply armature translation, rotation and scale so model and skeleton agree. Set a profile identifier/category and **Export selected skinned NIF + skeleton**.

The add-on saves a copy, then uses an isolated background Blender with the pinned PyNifly runtime. Output contains `model.nif`, `skeleton.hkx`, profile JSON and `model-export.json`. NIF skin bone names are read back and checked against the binary skeleton. Import that skeleton profile through the app or use its absolute JSON path in a project.

Model export uses authored game units without implicit 75x scaling. This standalone exporter creates asset files. For independent creature skin/race/actor records, generated ground behavior, native physics and AI attachments, use [Creature authoring](PRODUCTION_TOOLS.md#new-creature-authoring).

## 6. Build an animated object

1. Save separate rigid body, door and wheel meshes in Blender. Put wheel origins on their axles; door origins are retained. The saved source remains unchanged.
2. Select the source and a new output directory on **Animated objects**. Enter mesh names for each role. Any number of bodies, doors or wheels is supported; each mesh has one role.
3. Set radius, station spacing, peak speed, dwell, door timing/travel, wheel radius and axes. Body forward is +Y. Door distance is signed; axes are vehicle-local.
4. Set source and game units per meter. For the original train, use 1 and 70: a 12-unit body exports at 840 game units. If the source already uses game units, use 70 for both.
5. **Save form as project**, then **Build saved project**. Save again after changing form values. To use a hand-edited project, choose its JSON and build directly.
6. Inspect `ObjectDemo.blend` and `object-manifest.json`. Outputs `AnimatedObject.nif` and `Stations.nif` use the shared cyclic `FAPObjectLoop` sequence. Wheel turns are rounded per lap for a clean seam; slip fraction is reported.
7. Select the source ESP containing the interior on the NPC tab. In the object form, set cell EditorID, a unique identifier and route-center XYZ in game units.
8. **Stage in selected source ESP cell**, review `object-plan.json`, then **Publish staged object**. The dependent adds an animated activator and station boxes, preserving the source cell and references. It adds no floors, lighting overrides, navmesh or moving passenger collision.

Vehicle options (same tab, or JSON keys): Route (loop/shuttle), Cars and Coupler gap, Max acceleration (blank = eased), Max bank, Stations m and Door side per station, Pitch along slopes, Reduce keyframes, Experimental moving collision. Saving the form prints the route's length, cycle and peak speed plus any comfort warnings; **Route report** opens `route-report.json` after a build. For different cars or bogies, edit the project JSON: `"cars": [{"body": [...], "doors": [...], "doors_right": [...], "wheels": [...], "bogies": [{"meshes": [...], "wheels": [...], "offset_m": 4}, {"offset_m": -4, ...}]}, ...]`. Car origins are their centres with +Y forward; bogie `offset_m` is along +Y.

For a custom route, select one Bezier or Poly spline in Blender (closed = loop, open = shuttle). Set curve source units per meter, then **Export selected closed route spline**. Choose `route-path.json` in the object form before saving. Bezier samples follow arc distance; Poly corners remain sharp. Height and yaw are supported; pitch/banking is not generated.

Installed files: `Data/FAPObj_<identifier>.esp`, `Data/Meshes/FAPObjects/<identifier>/*.nif`, and the `FAPObjectMotion` script. Activate the object to restart it.

## 7. Test in game

Save CK changes and close Fallout 4. On **Game test**, enter the interior EditorID and test plugins, including your generated publication. Required masters are included automatically. The original train uses `FAPTrainDemo.esp` and `FAPtraintest`.

**Check runtime installation** inventories executable version, running processes, F4SE loader and version-named address-library files. It does not establish full mod compatibility.

**Launch isolated test** sets temporary coc/logging configuration and launches Fallout4.exe directly. Exit normally when finished. **Stop this test** terminates only its launched process. Both plugin lists and Fallout4.ini, Fallout4Custom.ini and Fallout4Prefs.ini are restored and hash checked after game exit.

After interruption: close Fallout 4, then **Recover test profile**, or run `python test_session.py --recover`. Another live pipeline owner is protected against concurrent recovery.

`test-sessions/<run>` contains originals, post-test settings, session metadata and `evidence.json`. Fresh Papyrus logs record idle acceptance and actor displacement. Traveling publications are compared to decoded root-motion endpoint distance. Little actor movement can expose missing behavior support; displacement alone cannot prove it because AI may move the actor too. Report identifier, visible hand/foot behavior, loop/stop behavior and the report path.

Next production work: asset-specific behavior integration, contact IK and moving passenger collision, followed by fresh in-game verification of each new publication.

The supplied creature tutorials and equipment-modification reference are indexed in [the resource review](research/creature-resources/REVIEW.md). It records the additional skeleton, behavior, CK and animation-metadata work, including the tutorial's planar Root / vertical COM convention for character jumps.

The new **Behavior subgraphs** tab builds packed root/core/project/character files, stages a dedicated human test Race/NPC, runs CK metadata generation in a separate application/Data directory, and can run a bounded game probe. Follow [BEHAVIORS.md](BEHAVIORS.md). The linked core has displayed the dance and returned Wave to Idle automatically in game. New projects default to this mode; native MT selection remains experimental. Missing clips/files/bindings, timed one-shot metadata or fresh runtime evidence block publication.


## Creation Kit desktop-automation stability on this PC

On 27 October, CK was smooth in user-operated tests with World Tools loaded and Codex open while the desktop computer-use helper was absent. Earlier severe stalls repeatedly sampled Windows UIAutomationCore processing with that helper connected. Keep CK UI interaction manual and use the pipeline's file/CLI operations for automated work until that compatibility issue is resolved. The revised diagnostic monitor supports response-only operation without thread suspension; earlier periodic stack timing captures may include observer overhead. Evidence and installed launcher/worldspace fixes are in `../CKWorldTools/diagnostics/FREEZE_REPORT.md` and `../CKWorldTools/diagnostics/isolation-conclusion.json`. This does not extend the existing in-game animation, terrain collision or navmesh verification claims.
