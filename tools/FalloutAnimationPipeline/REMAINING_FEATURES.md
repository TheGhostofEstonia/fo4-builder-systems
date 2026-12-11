# Expansion development release

Restart **Launch Animation Pipeline.cmd**. **Video capture** opens the local capture workflow. **Animated objects → Open network planner** opens graph authoring. The route planner now exposes optional navmesh, per-leg hold/release, fences and elevated supports. These features are opt-in.

Offline validation, compiled scripts, staged plugins and observed game behavior are separate evidence levels. Passenger carrying and a custom train Actor are not verified production features.

Latest: live tests are stopped at the user's request. Controller revision 2 removes probe motion-type coercion, platform snapping, duplicate player placement and reentrant start/cancel races. Native controls no longer load the unrelated generated deck. The revised concrete candidate is staged as BlockFixed13; its in-game pull-down behavior is unverified. Old probe packages must be restaged before playtest will run them. See [current repair and stop state](CARRYING_AND_DRIVING.md).

13 November follow-up: carrying playtests now automatically use the installed matching F4SE/HighFPSPhysicsFix runtime in isolation, reducing the same package's launch-to-startup-quest time from 189.49 seconds to 12.23 and 11.33 seconds. Profile rewrite detection, reversible runtime isolation and a manual E retry window are implemented. Automatic floor entry still fails before motion; passenger carrying, occupied driving and moving-seat boarding remain gated. See [carrying and loading investigation](CARRYING_AND_DRIVING.md).

Verification: 566 tests passed with the real network Blender fixtures enabled. After correcting a scenery measurement's parent transforms, all 10 scenery checks passed again. The synthetic capture test produced a validated HKX and a genuine skinned preview.

Current staged candidates (outside Data):

- Network: test-output/network/passing/FAPObj_FAPNetworkDemo.esp
- Driver: object-projects/driven-demo-20261111-bounds/package/package.json
- Exterior: object-projects/exterior-demo-20261111-bounds/package/package.json
- Corrected carrying B: object-projects/carry-study-20261111/build/carry-package-CarryStaticBounds/package/package.json

Earlier driver/exterior/static-reference candidates are preserved as superseded history. The corrected B car uses a measured interior floor at origin +77.313721 units, with its start height five units above that floor; the original generated test deck still uses its own 20-unit start height.

## Networks and junctions

Open **Launch Network Planner.cmd**. Open the passing-loop example, drag nodes, split a rail with Add node, and Connect nodes to draw a branch. Edit services, validate, then Save. Undo/redo and pre-save backups are supported.

From this folder:

```powershell
C:\Python314\python.exe rail_network.py project BASE.project.json GRAPH.network.json NEW.project.json
C:\Python314\python.exe object_project.py build NEW.project.json
C:\Python314\python.exe object_project.py stage NEW.project.json "D:\SteamLibrary\steamapps\common\Fallout 4\Data\FAPAnimationLab.esp" FAPtraintest MyNetwork --center 0 -50000 0
```

Review the staged `object-plan.json`, operations report and network-track.svg. Publish/rollback use the existing object_project commands. Do not overwrite the CK-edited FAPObj_FAPMetro.esp.

The graph owns physical shared sections. Unmarked crossings are refused. Common-cycle scheduling checks swept whole-consist edge/junction reservations. The initial graph runtime starts one synchronized NIF cycle. Old route-specific boards, sounds, commuters, floor/navmesh, depot and timetables are unsupported in that mode and are explicitly refused. See [RAIL_NETWORK.md](RAIL_NETWORK.md).

## Scenery and navmesh

Vanilla scenery now includes optional fences and elevated supports. Supports require built track and explicit ground. The catalogue contains six active pieces and thirty distinct vanilla models measured through actual transformed NIF vertices, pivots and collision objects. Measurements compose geometry and every parent transform. An earlier claim that the clean bench was about 25% oversized came from an omitted parent transform and is withdrawn; the catalogue and research report now carry corrected composed bounds. Existing default layout remains unchanged. Lamp posts are decorative statics, not generated light forms.

Experimental navmesh stages platform NAVM islands and a NAVI override. Advanced project settings can also request ground with track exclusion:

```json
"navmesh": {"platforms": true, "ground": true, "grid_m": 4, "track_half_width_m": 2, "inset_m": 0.25}
```

Winding, reciprocal neighbors and grid coverage are checked. **Inspect/finalize in CK and run an isolated NPC test before normal-load-order use.** There are no generated stairs, external links, headroom raycasts or complete active-load-order NAVI merge. Independent islands alone do not provide boarding paths. See [navmesh/exterior evidence](research/navmesh-exterior-remaining/README.md).

## Hold/release by leg

For one train without a timetable/depot, enable Hold/release train per leg (project `leg_sequences=true`), rebuild and stage. Only FAPRailLegs_<identifier> is attached; the cyclic controller and board scripts are not bound. Activate the train to request a hold at the next departure, then activate again to release. Its optional Blocker property can reference an enabled obstacle that prevents departure.

Separate dwell/leg sequences have matching boundary poses and total duration in NIF readback. In-game switching is not yet visually verified. Save/load restarts at stop zero. Dynamic multi-service dispatch, old route sounds and commuter/timetable scripts are not supplied by this controller.

## Carrying, driving and boarding

See [CARRYING_AND_DRIVING.md](CARRYING_AND_DRIVING.md). The A/B decks, paired logger, driven car/control package and direct-seat/fade fallback are experiments. Normal driver/boarding builds require measured carrying evidence; experimental mode permits an unoccupied candidate without claiming that evidence.

The initial manual ride produced no valid samples before a harness cutoff. Automatic A later recorded 3D/animation acceptance and catch-floor player height; restarts and input mean the combined log is not a continuous no-input carrying proof. Do not interpret this as successful carrying. The final 153-sample log and rejected analysis are archived under test-output/remaining-carry-tests. Temporary installs and batches were rolled back; all five profile files were hash-verified after restoration. Test profiles remain active while any Fallout instance is running and are restored only after exit.

The corrected root-static B case also failed **initial support**: fresh logs reported rider Z=-100.000122 before movement, below its 72.313721-unit minimum. The new guard cancelled it and the harness deliberately closed the game. No moving ride occurred. Its package was rolled back; INIs match their originals and plugin lists differ only by removal of the disabled temporary test entry. See test-output/remaining-carry-tests/static-b-cleanup.json. This leaves occupied driving and boarding gated.

## Video or saved-landmark capture

Use a stationary camera, one fully visible subject and good light. Export variable-rate footage to a constant rate first. The MediaPipe Pose Landmarker `.task` and mediapipe/opencv-python packages must already be installed; no model is downloaded automatically.

```powershell
C:\Python314\python.exe pipeline.py capture clip.mp4 CapturedGesture.hkx --model C:\Models\pose_landmarker_full.task --preview
C:\Python314\python.exe pipeline.py capture gesture.landmarks.json CapturedGesture.hkx --preview
```

Landmark JSON: version 1; coordinate_space `mediapipe_world` or `blender_z_up` in metres; frames with increasing time_s and 33 XYZ landmarks. Optional per-landmark visibility is checked. Missing/degenerate bodies and non-finite values are rejected.

The baker uses the actual human_third bind pose and native hierarchy, supported frame rates, smoothing and ground-height adjustment. `--corrections PATH` reuses conservative contact/foot-lock correction. Existing HKX outputs are protected unless `--overwrite` is supplied. Reports contain before/after metrics, hashes, diagnostics and preview paths.

A synthetic gesture passed real Blender → FBX → HCT → validated HKX and skinned preview. Actual video inference remains untested here because no pose model/dependencies are installed. Global travel is not recovered from hip-relative landmarks; fingers keep reference articulation and roll is incompletely observable from one camera. [Google output documentation](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?tab=Python), [published model card/licence](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20BlazePose%20GHUM%203D.pdf).

## Actor and exterior experiments

train_actor.py reads actual Vertibird donors, validates extracted leg motion and compiles a SetVehicle/Idle probe. SetVehicle requires an Actor. A custom train Actor with a validated skeleton/behavior/mount path remains unresolved; a compiled donor probe does not establish it.

exterior_line.py stages a three-cell world and two static-model references sharing a game-time epoch, with terrain conformance, cut/fill and handoff measurements. It is not proof of long baked-NIF streaming, passenger carrying or distant LOD. Adjacent cells may all remain loaded at the current uGrids setting, so that alone is not an unload test.

## Backups and verification

Edited sources are backed up under backups/pre-codex-remaining-20261111. New examples are staged outside Data. Publishing uses existing transactional installers and edit-protected rollback. Temporary carrying installations have separate receipts. Readback, compilation and previews must not be presented as in-game verification.

## Coverage and remaining gates

| Concept | Delivered capability | Remaining gate |
|---|---|---|
| A1 crash finder | Repeated plugin/DLL reduction, recovery journals, exception-aware outcomes, safe process tracking | Reproduce the original full-profile crash; the early F4SE exit was inconclusive |
| A2 carrying | Actual A/B deck assets, startup variants, paired logger/analyzer and initial-support guard | Valid supported, uninterrupted rider test; current result is not a pass |
| A3 stable/light IDs | Persistent ID ledger, deletion tombstones, light-plugin limit checks | Normal CK/game release review |
| A4 monitor | Timestamped route events and live monitor | Observe each new route in game |
| B1 networks | Graph authoring, branches, passing-loop scheduling, switches/signals and common-cycle NIFs | Dynamic dispatch and rendered multi-train test |
| B2 scenery | Six layout pieces, thirty measured model candidates, fences/supports | Visual placement review; lamps are decorative |
| B3 navmesh | Native platform/ground NAVM and NAVI staging | CK finalize, links, headroom and actual NPC pathfinding |
| B4 driving | Compiled throttle/brake/stop controller and real unoccupied demo package | Carrying pass, then occupied driving; no automatic reverse/loop in this candidate |
| B5 boarding | Compiled direct-seat/fade candidate with unload recovery and evidence gates | Moving-seat test; walking into a moving train is not implemented |
| B6 video motion | Local video adapter, saved-landmark bake, native rig, HKX and skinned preview | Install a selected compatible pose SDK/model and test real footage |
| C1 train Actor | Vanilla donor analysis, compiled mount probe, extracted-leg checks | Custom skeleton, skin, behavior and full Actor ride remain unbuilt |
| C2 exterior | Native three-cell LAND world, shared-clock reference handoff package and terrain analysis | Actual unload/streaming experiment and distant LOD |
| C3 CK authoring | Named CK route markers with export/import round trip | Verify edits in the current CK session |
| C4 consequences | Independent dwell/leg sequences, hold/release and blocker hook | In-game sequence switching, dispatcher and wider quest/supply consequences |

The experimental columns are deliberate limits. In particular, successful script compilation cannot satisfy the carrying dependency for occupied driving or boarding.
