# Fallout 4 Animation Pipeline - version 3.3

## Metro and railway tools update - 13 November 2026

The **Network Planner** now has guided shuttle creation, node-anchored stations, draggable rail bends, service highlighting/removal, cursor-centred zoom, middle-button pan and a background timetable check. The Metro controller processes delayed events in timestamp order and stops when an animation is rejected. A script-only update preserves the CK-edited Metro plugin. See [METRO_TOOLS.md](METRO_TOOLS.md) for the workflow, example, verification and rollback instructions.

## Expansion development update - 11 November 2026

See [REMAINING_FEATURES.md](REMAINING_FEATURES.md) for the new network planner, measured scenery, experimental platform navmesh, per-leg hold/release, driven-train package and video/landmark capture. Restart the launcher to see **Video capture** and **Open network planner**. All new route features are opt-in.

The guide separates built/compiled/staged results from game evidence. Player carrying, moving-seat retention, a custom train Actor and exterior streaming are still experiments. Actual video inference needs a separately installed local pose model and SDK; no model was downloaded. Temporary carrying test files were removed transactionally and the game profile was restored; the CK-edited Metro plugin was preserved. Current evidence is recorded at the top of [CONTINUATION.md](CONTINUATION.md).

## Quick start

1. Double-click **Launch Animation Pipeline.cmd**. The log reports any missing tool at startup (**Check tools** repeats the check).
2. Choose an FBX and click **Check FBX**. It reports frames/fps, ranks the installed skeleton profiles, and fills in the suggested profile, retargeting and motion mode.
3. Click **Convert FBX / folder**. Choosing a folder converts every FBX in it and skips files whose validated HKX is already up to date.

From Blender: install `dist/FalloutAnimationStudio-3.3.0.zip` (or restart Blender if version 3.0 was installed by the pipeline), select the armature, pick a profile in the **Fallout** sidebar tab and click **Export, convert and check animation**.

### Route planner (10 November 2026)

Draw your own line and let the pipeline set it up. Open it with **Launch Route Planner.cmd**, or **Open route planner** on the Animated objects tab. Full step-by-step tutorials are in `..\TUTORIALS.md` Part 3 (also under **Help > How to use the planner**).

1. **Start.** The quick-start dialog offers ready-made shapes (oval, rounded rectangle, L-shape, long straight, shuttle line) with cars, stations and trains. It can also open a plan or import an existing project JSON. The track is sized so every platform sits on straight track.
2. **Follow the numbered strip** above the map: 1 Shape → 2 Train → 3 Stations → 4 Crossings → 5 Check → 6 Set up.
3. **Shape the line.** Drag the square handles. *Add point* (A) adds corners, and corners round automatically. Raise or lower a point with Alt+wheel or +/-; the track is coloured by slope. Set *Banking in curves* if you want lean.
4. **Pick the train.** Choose cars and trains, then press **Scan .blend** to find the body, door and wheel meshes in your train file and tick them in the picker.
5. **Mark the line.** Use *Auto-place stations*, or *Station* (T), *Crossing* (C), *Signal* (G), *Speed zone* (S: click start, then end) and *Depot* (D, loops only). Marks snap to the track and slide along it with *Select* (V). Automatic signals are drawn hollow.
6. **Check.** Click a problem in the Summary to find it on the map. Press **Fix** or **Fix all** for a one-click repair. Under Placement, **Find a free spot** moves the line off other routes.
7. **One big button.** It reads **Set everything up** (build, check, stage), then **Install and test in game**, then **Test in game again**. Badges show Saved / Built / Staged / Installed and warn when the plan changed since the last build. The ▾ menu beside it has the single steps, including **Remove from game**. A test starts Fallout 4 with only this plugin and its masters, without F4SE, and restores your profile when you quit. In the console, `bat <identifier>` puts you on the first platform, and the log then says how many departures and arrivals happened and whether the game crashed.

Keys: V A X T C G S D pick tools, Delete removes, Ctrl+Z / Ctrl+Y undo and redo, F fits, the wheel zooms, middle-drag pans, Shift gives 45° drags, and F1 lists all shortcuts. Right-click a point or mark for its menu.

**Files.** A plan is a `*.routeplan.json` and is never saved inside the game Data folder. Setup writes `<name>.project.json` and a `<name>-build` folder beside it. The command line does the same without the window:
- `python route_plan.py new PATH` writes a default plan.
- `python route_plan.py check PATH` lists a plan's problems.
- `python train_setup.py setup PLAN [--install]`
- `python train_setup.py playtest PLAN`
- `python train_setup.py uninstall PLAN`

**Ground.** With *Ground floor* on (`ground: true` in a project), staging lays scaled vanilla `AirportFloor01` tiles under the route plus a 10 m margin, 1 unit below the sleepers. The floor is flat, so on a graded route it sits under the lowest point.

**Sample.** `route-plans/TownLine.routeplan.json` is an 868 m L-shaped loop with 3 cars, three stations and two crossings. It is built and staged, not installed, with no problems reported.

**Project-only settings.** Setup rewrites `<name>.project.json` from the plan every time. These settings are not in the plan, so to use them, build a hand-made project with `object_project.py` (TUTORIALS.md 3.11):
- sound choices
- commuter templates
- door and wheel axes
- announcement and squeal radii
- platform and track dimensions
- signal clear time
- flash rate

### Operations, depot, lights, sounds and commuters (10 November 2026)

Every key is optional; projects without them export and stage as before.

**Operations analysis** (`train_operations.py`, runs on every build and as `python train_operations.py PROJECT.json`):
- `operations-report.json` / `.md` list findings with a severity:
  - minimum headway
  - signals passed at danger (a train passing a signal that is red because of another train)
  - signals that are always or never red
  - whether crossing booms are down long enough before each train arrives
  - crossings placed inside platforms or under stopped trains
  - doors that overhang a platform
  - dwell margin and schedule slack
- `route-plan.svg`: track plan with stations, platforms, signals, crossings and speed-coloured track.
- `timetable-diagram.svg`: time-distance diagram with one line per train, dwell bands, red-signal and crossing shading, and the game-clock departures.
- `speed-profile.svg`: speed against distance with the speed caps and lateral acceleration.
- Errors and warnings are printed during the build. They never fail it.

**Exported meshes:**
- `lights: {}` adds two white headlights and two red tail lamps per train. On shuttle routes they swap at each reversal.
- `crossings[i].flashers: true` adds alternating red lamps on each crossing post while the booms are moving or down (`flash_hz`, default 1).
- `depot: {"path_m": [...], "from_station": 0, "slot_gap_m": 3}` adds a siding that leaves the loop just past that station's starter signal. Loop routes only.
  - Each train gets a stabling slot on the spur.
  - `FAPObjectToDepot` runs the trains in one at a time. `FAPObjectStabled` holds them there. `FAPObjectFromDepot` brings them back by reversing along the same path.
  - With `track` set, the rails extend along the spur.

**In game:**
- **Sound events.** A rolling loop while moving, a whistle before each crossing, an alarm loop while the booms are down, and a squeal in curves tighter than `squeal_radius_m` (60).
  - Defaults are the vanilla sounds `OBJTrainMoveLPM`, `WPNRifleRailwayWhistle`, `OBJSpotlightAlarmYellowLP` and `WPNMinigunMountSqueak`.
  - Override them with `sounds: {"rolling"|"horn"|"crossing_bell"|"squeal": EditorID}`, or set `sound_events: false`.
  - Sounds play from fixed speaker markers at stations, crossings and curve entries. The rolling sound switches from one station's speaker to the next mid-leg; it does not follow the train.
- **Depot schedule.** With a `schedule` and a `depot`, trains run to the depot after the last departure and come out before the first. Loading the cell outside service hours shows them stabled.
- **Commuters.** `commuters: {"per_platform": 2}` places NPCs on each platform, copied from vanilla wastelanders (`template` picks others).
  - Every second commuter "rides": it fades out when the train departs and reappears on the next platform after it arrives. The engine cannot carry actors on the train.
  - Navmesh the platforms in the CK yourself; none is generated.
- **Command line.** `python object_project.py build|check|stage|install|rollback ...` does everything the Animated objects tab does.

`examples/metro-loop.json` now turns all of this on. Its plugin has 28 records, its depot moves take about 63 s in and 55 s out, and its operations report has no errors or warnings.

Verified offline only, as before. Unknown until tried in game: whether sounds play from the markers, how the commuters behave, and how the engine plays the one-shot depot sequences. Pre-change sources are in `backups/pre-claude-depot-20261109/`.

### Real-train behavior in the Creation Kit (9 November 2026)

Every key is optional. A project without them stages a working plugin as before; tests compare its export with the previous exporter.

**In game (generated scripts and staged records):**
- **Timetable-aware controller.** Staging generates and compiles `FAPTrain_<identifier>` and attaches it to the train in place of `FAPObjectMotion`. The controller knows the timetable. It logs `FAP_TRAIN|arrive|<stop>|<station>|<time>` and `|depart|` lines, measures the loop with game time (which pauses in menus like the animation), and resyncs after waiting, sleeping or a cell reload. Activating the train no longer restarts it.
- **Game-clock schedule and service hours.**
  - Format: `schedule: {"first_departure": "06:00", "every_minutes": 60, "last_departure": "23:00"}`.
  - The train runs one cycle from each departure slot. Between slots and outside service hours it waits in the new `FAPObjectParked` pose at its first station with the doors closed.
  - `every_minutes` must be at least the cycle length in game minutes at TimeScale 20. The plan warns above which TimeScale slots would be skipped.
  - The NIF sequence can't be started partway, so loading mid-cycle parks the train until the next slot.
- **Platform announcements.** A player within `announce_radius_m` (15) of a platform sees:
  - "Next train to … in N s"
  - "Train arriving at …"
  - "Doors closing"
  - "This is …. Next stop: …"

  Set station names with `station_names`.
- **Departure boards.** Each platform gets a board using the vanilla `TransitStationSignage01.nif`. Activating it lists the next three departures in game-clock time.
- **Station sounds.** The door chime (`OBJLoadElevatorUtilityDing`), departure bell (`QSTBoxingRingBell`) and arrival tone (`AMBSubwayAnnouncementTone`) are vanilla Fallout4.esm sounds. They play at the station boards, and each can be replaced with `sounds: {"doors"|"departure"|"arrival": "<SNDR EditorID>"}`.
- **AI station markers.** `<identifier>Station<NN>Marker` XMarkerHeadings stand on each platform facing the direction of travel, for NPC sandbox and travel packages.

**In the exported meshes:**
- **Platforms.** `platforms: {height_m 1.1, edge_offset_m 1.6, width_m 4.0, length_m (consist length + 4)}` adds platforms on the side where the doors actually are, following the route, with static collision. They replace the station cubes. A station with doors `none` keeps its cube.
- **Block signals.** `signals: {}` puts a starter signal 5 m past each stopped train's front. Use `{"positions_m": [...]}` to place signals yourself; a signal that is the first one ahead of a stopped train becomes that station's starter. A signal shows red while any train occupies its block, and a starter also stays red while a train dwells behind it, until `clear_before_departure_s` (5) before departure. Use more signals than trains, or every block always holds a train.
- **Door collision.** `door_collision: true` (with `moving_collision`) gives each door its own moving collision body, so closed doors block and open doors let you board.
- **Level crossings.** `crossings: [{"at_m": d, "warning_s": 15, "road_width_m": 6}]` adds booms that spend 4 s lowering, starting `warning_s` before any train reaches the road. They rise 3 s after the last car clears, in either direction. They are visual only.

**Example:** `examples/metro-loop.json` turns everything on:
- stations named Park Street and Fens
- hourly service from 06:00 to 23:00
- platforms, six block signals and a crossing at 140 m
- moving and door collision

Its staged plugin has 13 records: the train, two boards, two markers, the stations and the track. Signals show red 27–66% of the cycle, and the crossing closes twice per cycle for about 23 s each time.

**Verified offline only:**
- the generated scripts compile with the installed Papyrus compiler
- staged records parse back: script properties hold the Fallout4.esm sound forms, the boards and the markers
- NIF read-back: the parked pose, platform collision, signal lamp and boom keys, and door bodies

**Not yet checked in game or the CK:**
- whether the player is carried, or blocked by the doors
- which way the boards face, and whether the sounds play
- the controller's runtime timing
- how the 2-frame parked sequence plays

Pre-change sources are in `backups/pre-claude-cktrains-20261109/`.

### Trains and locomotion (8 November 2026)

Every new key is optional. Projects without them build exactly as before; tests compare their output against the previous code.

**Animated-object routes** (object project JSON):
- `max_lateral_m_s2`: trains slow for curves so that the uncompensated lateral acceleration (v²·curvature − g·tan bank) stays at or below this value. Requires `max_accel_m_s2`. `max_decel_m_s2` sets braking and defaults to the acceleration.
- `speed_limits`: `[{"from_m": a, "to_m": b, "speed_m_s": v}, ...]` restricts speed along stretches of the route, in both directions. The limit applies at the lead point.
- `corner_radius_m`: rounds each `path_m` corner into an arc. Where segments are too short, the radius shrinks and the route report says so. Stations and speed zones measure along the rounded path.
- `route-report.json` gains `speed_profile`: per-leg time, peak speed and which caps limit the speed.
- Every build writes `timetable.json` and `timetable.csv`: arrival, departure, dwell, door side and next leg time for each stop, in the same timing as the baked NIF loop. Stop 0 arrives at 0 s.
- `trains: N` (loop routes only) runs N copies of the consist, evenly spaced in time. Train k's nodes are prefixed `Tk_`. The build fails if the gap from any train's front to the rear of the train ahead ever drops below `min_headway_m` (default 10). Moving collision applies to every car of every train.
- `track: {}` writes a static `Track.nif`: two rails and sleepers following the route's plan, grade and banking, with the rail tops where the wheels run. Optional keys:
  - `gauge_m` (1.435)
  - `sleeper_spacing_m` (0.6)
  - `rail_width_m`, `rail_height_m`
  - `sleeper_length_m`, `sleeper_width_m`, `sleeper_height_m`
  - `segment_m`, `uv_repeat_m`
- Staging places the track as its own static reference at the route centre. Publishing installs and guards it like the other meshes. The track has no material and no collision.
- **Example: `examples/metro-loop.json`** uses all of these options.
  - **Route:** a 200 × 80 m loop with 25 m rounded corners, a 5% climb on one side and a 5% descent on the other, and 4° banking.
  - **Service:** two stations with 20 s dwell, a 6 m/s zone and curve limits at 0.8 m/s².
  - **Trains:** two trains of two cars each, using the FAPTrainDemo car, half a cycle apart, on a generated track.
  - **Building:** open it on the **Animated objects** tab and click **Build**, or run `python -c "from object_project import build; build('examples/metro-loop.json')"`. The build takes about 40 s and writes to `test-output/metro-loop`.
  - **Result:** a 126.9 s cycle with peak speed 9.9 m/s. Speed drops to about 5.5 m/s in the corners and to 6 m/s in the zone. The trains never come closer than 229 m, and the route report has no warnings.
  - **In game:** stage it into a test cell like any object project. Its envelope is 7420 units, within the record bound.

**NPC locomotion** (production `locomotion` projects):
- **Steadier states.** The controller smooths speed and yaw rate (`smoothing_s`, 0.3). `hysteresis_units_s` now applies to every speed gate in both directions. Walk, Jog, Run and Sprint hold for at least `min_state_s` (0.3). One-shot turns and transitions play to their end and are not requested again partway through, and a turn can repeat.
- **Clip checks.** Each clip's speed and turn are measured and written to `locomotion-report.json`, with warnings:
  - Idle moves.
  - Walk or Run doesn't move forward.
  - A speed tier isn't faster than the one below it.
  - A tier has no footstep events.
  - A turn goes the wrong way.
- **Thresholds from clips.** Gates you leave out come from clip speeds: Walk is 40% of the Walk clip speed, and each later tier is the midpoint between its clip speed and the tier below. Explicit `walk_threshold`, `jog_threshold`, `run_threshold` and `sprint_threshold` still win. **This changes the vanilla example's walk gate from 15 to about 37 units/s.**
- **Optional roles.**
  - `Jog` and `Sprint` are extra speed tiers.
  - `StartWalk` and `StopWalk` are one-shot transitions: from Idle into Walk, and from Walk back to Idle.
  - Vanilla projects turn them on with `extra_roles`. They map to `jogforward`, `sprintforward`, `stand_to_walk` and `walk_to_stand`.
- **Footstep events.** Vanilla clips' footstep and sound events are copied onto the rebaked clips explicitly, and the counts are reported. They were already kept before, through the annotations sidecar.

Verified offline only: route maths, NIF read-back, Papyrus compilation and a staged plugin. Train speed, multiple trains, the track and the new locomotion states have **not** been tried in game. Pre-change sources are in `backups/pre-claude-trains-20261108/`.

### Reliability update (8 November 2026)

- **Batch and watch reconvert when settings change.** A clip is skipped only when the source FBX, the output HKX and the requested settings all match the receipt. The settings are profile name and file contents, motion (as requested, before `auto` resolves), retarget, mapping file contents, translation scale, timing, annotations, footsteps (plus loop when footsteps are on) and corrections. They are stored as `conversion_inputs`. Receipts from older versions are compared only on the settings they recorded.
- **One bad file no longer stops a batch.** A damaged receipt just means that clip converts again, and `batch-summary.json` is always written. An invalid corrections file stops batch before any clip runs. At startup, watch skips clips that are already up to date, and editing `CLIP.annotations.json` triggers a reconvert.
- **Locked or unusual output folders.** If the HKX is open in the Creation Kit, NifSkope or the game, the pipeline retries for about a second and then asks you to close it. No `*.tmp` files are left behind. Drives without hard links (exFAT/FAT, some network shares) work too.
- **`annotate` keeps the receipt in step.** Batch keeps a hand-annotated clip while its FBX is unchanged, and each edit is recorded under `annotation_edits`. If the FBX changes, reconverting replaces the clip and warns that the hand edits are lost; the previous clip is kept in the job folder.
- **A dropped frame now fails conversion.** HCT spreads whatever samples FBXImporter keeps across the whole take, so a lost final frame leaves the duration unchanged and only slows the clip slightly. With exact timing, the HKX must now have exactly the sample count Blender prepared (`timing_detail.hkx_samples`). Duration must match the FBX within 1 ms in every mode; the old tolerance was one whole frame. All 48 existing validated receipts, including root-motion clips, meet both rules.
- **Object/vehicle NIFs keep each part's UV map, material slots and smooth shading.** Only materials used by exported faces are copied from the source .blend. A part without a UV map gets the old planar fallback and is listed in `parts_without_uvs`. `part_sources` records the UV source, materials and mirroring of each part. A NIF shape carries one shader, so a part with several materials is listed in `material_warnings`.
- **Mirrored parts (negative scale)** come out right side out in object and mechanism exports. UVs stay on their corners, and moving collision built from those faces points outward.
- **Mechanism parts from a source .blend turn around their own object origin**, so put the origin on the hinge. Pose `location` is an offset from that origin. Generated demo parts behave as before.
- **No stale or partial NIF counts as success.** Object, mechanism and model exports write and check everything in a `.fap-staging-*` folder inside the output folder. Final files are replaced only after every check passes, and the manifest is written last. A failed build leaves the previous outputs untouched. `model export` still writes `skeleton.hkx` directly.

Verified: the full suite (`python -m unittest discover -s tests`) passes, including the new `tests/test_incremental.py`, `SourceMeshExportTests` and the source-mechanism test. Pre-change sources are in `backups/pre-claude-improvements-20261108/`. Material appearance and the mechanism pivot have **not** been checked in game.

### What changed in 3.3 (29 October 2026): annotations

Clips can now carry game events (annotations): `HitFrame`, `FootLeft`/`FootRight`, `SoundPlay.<descriptor>`, `weaponSwing`, `attackStop`, `CameraShake...` and so on. Without `HitFrame` a melee or creature attack deals no damage; without foot events a walk makes no footstep sounds.

- **Lossless writer** (`hkx_annotations.py`): events are written onto annotation track 0, where every vanilla clip keeps them. Only that track's array header, the new event block and the fixup tables change; the compressed animation, binding and extracted root motion keep their exact bytes. Every write is read back and refused if anything else changed. (PyNifly's own writer re-compresses the clip and drops extracted motion, which is why the earlier probe-annotation path stayed off.)
- **From Blender**: name timeline markers (or Action pose markers) after the event, for example `HitFrame` at frame 15. *Export, convert and check animation* writes `NAME.annotations.json` beside the FBX and the conversion applies it. Option **Timeline markers as annotations** (on by default).
- **By hand**: put `NAME.annotations.json` beside the FBX, or pass `--annotations FILE`: `{"fps": 30, "annotations": [{"frame": 15, "text": "HitFrame"}, {"time": 0.9, "text": "attackStop"}]}`. Times are seconds from the first exported frame.
- **Footstep detection** (`footsteps.py`, `--footsteps`, desktop **Detect footsteps**, add-on **Detect footsteps**): contacts from foot heights. Humans use the toe settling (foot flat), which reproduced the vanilla `mt/neutral/walkforward` FootLeft/FootRight times exactly; Dogmeat uses ankle contact and landed within two frames of the vanilla walk/sneak events. Detection can add or miss events on unusual motion: review the receipt's `annotations.events`. Other creatures need a foot map (`footsteps.DEFAULT_FEET`).
- **Creature builds** copy each donor clip's events onto its replacement, scaled to the new duration (`--no-annotations` turns this off; an FBX's own annotations JSON wins). Check HitFrame timing when your clip's pacing differs from the donor's.
- **`python pipeline.py annotate CLIP.hkx`** lists events; `--add 0.5 HitFrame`, `--set events.json`, `--footsteps --profile human_third`, `--clear` and `--output` edit them. In-place edits keep `CLIP.before-annotate.hkx`.
- Batch skips a clip only when its FBX *and* its annotations JSON are unchanged.

Verified: 11 tests in `tests/test_annotations.py` (vanilla readback agrees with PyNifly; pose samples and extracted motion are identical after writing; bad events are refused without touching the file; footstep timing against vanilla). **Not yet verified in game or by Creation Kit `-GenerateAnimInfo`.** Run that and an in-game attack/walk test before relying on it.

### What changed in 3.2 (24 October 2026): vehicles and creatures

**Trains, monorails and other vehicles** (`object_route.py`, `blender_object_export.py`, **Animated objects** tab):

- **Shuttle routes**: `route_type: "shuttle"` runs an open path out and back (point-to-point lines, monorail spurs, lifts). Open Blender splines now export as shuttle routes; closed ones stay loops.
- **Real stations and doors**: `stations_m` places stations at arc distances; `station_dwell_s` and `station_doors` (`left`/`right`/`both`/`none`) set dwell and door side per station. `doors_right` meshes open on right-side platforms.
- **Train-like speed**: `max_accel_m_s2` gives accelerate/cruise/brake at a capped rate (verified never above the limit), instead of the eased curve.
- **Consists**: `car_count` + `coupler_gap_m` repeat one car, or `cars` lists different cars. Each car follows the route behind the lead car; on curves it sits on the chord between its bogies (`bogies` with `offset_m`, own nodes and wheels). Verified from the NIF: 13.0 m spacing on straights, 12.97 m chord in a 60 m curve.
- **Slopes and banking**: `follow_grade` pitches along the grade (3.434 degrees on a 6% climb, = atan 0.06); `bank_max_deg` leans into curves by atan(v²/gR) at `bank_speed_m_s`, clamped; `heading_window_m` smooths turning on sharp polylines.
- **Smaller NIFs**: `reduce_keys` removes keys linear interpolation reproduces (0.05 units / 0.0005 rad). A 3-car route went from 1.62 MB to 0.84 MB, max error 0.055 units / 0.08 degrees.
- **Route report** (`route-report.json`): length, cycle time, peak speed/acceleration, uncompensated lateral acceleration, tightest curve, steepest grade, with warnings (comfort limits, overhanging consist at shuttle ends).
- **Experimental moving collision** (`moving_collision: true`): each car node gets a keyframed collision body copied from the layout of the vanilla rideable Institute cart (`PowerLiftMiniCart01.nif`): compressed-mesh shape, AnimStatic layer 2, motion record with zero inverse mass/inertia, collision-object flag 128, BSX Animated+Havok(+Complex). Every build reads the NIF back and refuses a mismatch. **Not yet tested in game**: whether the player can ride it is unknown.
- Fixed: placed-object bounds used the default 100 m circle even for larger custom routes.

The old single-vehicle projects still produce the same keys (existing tests unchanged).

**Custom creatures** (`creature.py`, **Creatures** tab):

- `python creature.py donors` lists the 31 vanilla actors with clip counts. `python creature.py profile molerat` imports any donor's skeleton as a profile (only 5 were bundled).
- `python creature.py coverage dogmeat FBX_FOLDER` matches your FBX files to the donor's clip paths, gives each clip's root-motion style and lists annotations (foot/sync/attack events) that FBX conversion does not carry.
- `python creature.py build dogmeat FBX_FOLDER OUTPUT --clone-as myhound` converts matching clips with the donor's root-motion style into `Meshes\Actors\myhound\Animations`, copies the donor behaviors, skeleton and (unless `--no-fill`) uncovered clips, and warns when a clip's duration or travel differs from the donor's. It refuses to write a donor's own folder into Data unless `--allow-override`.
- `python pipeline.py mapping RIG.fbx --profile dogmeat` writes an editable bone map for rigs with other names (all 65 Dogmeat bones recovered from Blender-style `DEF-rear_leg1.L` names). `null` entries now mean "keep this bone at rest", so creature maps no longer have to cover every bone.
- `check` now recognizes a rig that contains a complete vanilla creature skeleton and tells you which donor profile to import.

### What changed in 3.1 (23 October 2026)

- **Exact clip timing.** FBXImporter keeps only N of an N-interval take's N+1 frames and HCT spreads them over the full take, so earlier versions lost the final pose and ran each clip 1/N slow (a 90-degree turn ended at 88 degrees; loops had a one-frame seam). Conversion now resamples the take in Blender so the imported samples sit at exact source times. Measured on the moving/turning fixture: final pose error 0.0 degrees (was 1.7), samples within 0.001 units / 0.2 degrees of the source at their true times (was up to 1.9 units / 4.8 degrees), extracted turn 90.00 degrees and travel 126.49 units. `--legacy-timing` restores the old behavior. HKX sample spacing is duration/(N-1) rather than the vanilla 1/30 s; FBXImporter cannot produce N+1 samples over N frames.
- **Motion `auto`** (new default in the app and add-on): planar when the Root moves or turns, full when it also ends higher or lower, in_place otherwise. For rootless rigs (Mixamo) that are retargeted, hips travel counts. The receipt records the decision and reason.
- **Clear errors.** Failures inside Blender now report the actual cause (for example `retarget-fbx: Missing essential mappings: ...` or `the Root moves or turns, which in_place mode does not allow`) instead of "produced no FBX" or "see log".
- **Frame-rate check.** Only 24/25/30/48/50/60/100/120 fps are accepted; FBXImporter resampled a custom 25.56 fps take at 12.5 fps. The add-on checks this before exporting and now bakes exactly the active Action's frame range.
- **`check`, `batch`, `doctor`, `clean` commands** (below). `doctor --vendor` copied FBXImporter and the HKO template from Downloads into `tools/`; `config.json` was backed up under `backups/`.

Animation Studio adds NPC publishing, HKX-only updates with rollback, saved projects, Blender export integration, pose diagnostics, custom skinned NIF/skeleton export, a configurable object route builder, and a recoverable game-test profile. Read [STUDIO_GUIDE.md](STUDIO_GUIDE.md) for the workflow and verification limits. The [creature workflow](PRODUCTION_TOOLS.md#new-creature-authoring) connects Blender skin/rig/Actions, independent records, typed AI attachments and native-edit-preserving asset updates. [Native rig authoring](NATIVE_RIGS.md) now generates new skeletons, articulated ragdolls, controllers and mappings; the separate Rat Lab launcher exercises the creature in an isolated F4SE profile.

The **Behavior subgraphs** tab now has a clip editor and **Build & check / Build & test** for one saved project. It carries conversion, graph export, actor staging and CK reports between steps automatically, remembers the selected project, and reuses unchanged checked outputs. See [BEHAVIORS.md](BEHAVIORS.md). New projects use linked-core integration, now demonstrated with visible dance playback and an automatic one-shot return in game. Native MT selection remains experimental; publication requires matching metadata and runtime evidence.

Create FBX animation in Blender, retarget it onto an exact Fallout 4 skeleton, and export a compressed 64-bit Havok2014 HKX. The desktop application supports single-file conversion and automatic watch folders.

**Launch Walking Demo.cmd** opens the published walking demo through its verified test sandbox. The walking example adds an authored path with two turns, extracted root motion and an automatic reset/repeat. Use **Behavior subgraphs > Build walking example > Build & test**. See [WALK_PATH.md](WALK_PATH.md).

## Use the application

1. Double-click **Launch Animation Pipeline.cmd**.
2. Select an FBX file, output folder and target skeleton profile.
3. Leave **Automatically retarget** enabled for another rig. Common humanoid names from Mixamo, Unreal, Rigify and Bip01 map automatically. Optional JSON maps target bone names to source bone names. Missing essential humanoid bones stop the export; unmapped accessories/twist bones stay at rest. Other asset categories require exact names or a complete explicit map.
4. Choose **auto**, **in_place**, **planar** (XY travel and Z turning), or **full** (also vertical travel).
5. Click **Convert FBX / folder**, or select a source folder and click **Watch folder** to convert existing/new/saved FBX files automatically. Replacements are optional and backed up.

Use one baked animation action/take on one armature. FBX export: selected armature only; Bake Animation and Key All Bones enabled; sampling1/simplification0; Add Leaf Bones, NLA Strips and All Actions disabled. Armature FBX Node Type: Root. The tested coordinate convention is Blender Z-up with default FBX export axes. The old kit's extra coordinate rotation was removed after decoded skeleton-parity checks exposed its axis swap.

The default `examples/HandWave.blend` is an explicit neutral-to-wave-to-neutral test. The older `examples/CharacterAnimation.blend` is a baked weapon-unequip demonstration rig. Save your own copy before editing. It is not a full IK authoring rig. Automatic skeleton handling preserves absolute transforms when every native game bone and parent matches. It retargets other rigs using their real FBX rest pose. A posed first frame is not a valid bind pose for generic retargeting; do not assume legacy Havok2FBX output has a neutral rest pose.

## Supported asset categories

| Category/profile | Current verification |
|---|---|
| Human third person95 / first person94 | Real FBX retarget and HKX decode passed |
| Power armor110 | Real retarget and HKX decode passed |
| Dogmeat65 / supermutant93 | Exact-skeleton synthetic animation conversion and decoded local rest-pose parity passed |
| Animated workbench19 / single-bone prop1 | Rigged prop conversion/decode passed; prop root origins align to zero |
| Custom humanoid, creature, weapon or prop | Import its 64-bit FO4 skeleton in the app; exact/explicit nonhumanoid mappings required. Standalone weapon/game-specific playback has no fixture yet |

The category table describes animation-skeleton support. Version 3 separately exports matching skinned NIF/skeleton pairs from Blender and rigid animated objects through the object builder. The separate Behavior subgraphs workflow creates a small human test Race/graph; general creature AI and moving passenger physics remain separate work. Profiles imported from the installed vanilla Animations.ba2 are under `reference/` and `profiles/`. Original game archives remain intact.

Retargeting matches the reference skeleton's local lengths/rest rotations, transfers rest-pose rotation deltas, aligns humanoid axes, scales root/hips translations, and bakes all target bones. Automatic extracted-motion mode uses a real animated Root when available; otherwise it transfers planar hip travel into Root and compensates COM to avoid double application. Gait hip yaw stays on the body in automatic mode. The lower-level retarget script also offers explicit hips-yaw extraction.

No contact IK/foot locking is implemented. Large proportion/rest-pose differences and unmapped accessories need visual review. This is deterministic retargeting, not a guarantee that every arbitrary rig maps correctly.

## Root motion

HCT Extract Motion creates the actual `hkaDefaultAnimatedReferenceFrame` before compression. The binary validator follows the animation's extractedMotion reference and checks the sampled XY/XYZ translation and unwrapped Z yaw. The pose Root loses its extracted movement, avoiding double application.

Verified fixtures include moving/turning Blender-Z-up Root, a vertical arc, and a Mixamo-like walk whose Hips carries travel. The installed FBXImporter omits the terminal source sample; the default exact timing compensates for it, so the authored 90-degree fixture now yields 90.00 degrees (88 with `--legacy-timing`). Curves are reported in skeleton/game units.

Game behavior/idle settings determine whether extracted motion moves the actor in gameplay. Successful file extraction does not prove actor movement or collision behavior.

## Installed test interior

`FAPAnimationLab.esp` and its NPC script/example are installed and enabled. Use the game console:

```text
coc FAPAnimationLab
```

The male actor requests the four-second hand wave after two seconds and repeats every six seconds. A separate female **Dance Test Actor** stands beside him and requests her eight-second standing dance every eight seconds. Activate either actor to replay her/his own clip and report whether PlayIdle accepted the request. Both clips are in place; root-motion fixtures are exported separately. Full testing instructions and issue-report details are in **game_test/README.md**.

Creation Kit's actual command-line interior visibility build completed successfully (exit0); its generated visibility fields/data were merged into the plugin. The GUI automation could not reliably target the Data dialog, so no editor viewport or gameplay result is claimed. In-game playback remains for the requested user test.

## Command line

```powershell
python pipeline.py doctor                       # every tool, the PyNifly reader, HKO template, profiles, disk space
python pipeline.py doctor --vendor              # copy tools kept in Downloads into tools\ and update config.json
python pipeline.py check 'C:\Animations\Walk.fbx'   # suggested profile, retargeting and motion; nothing is written
python pipeline.py convert 'C:\Animations\Walk.fbx' 'C:\Animations\Walk.hkx' --profile human_third --retarget --motion auto
python pipeline.py batch 'C:\Animations\FBX' 'C:\Animations\Exports' --retarget --motion auto --overwrite [--recursive]
python pipeline.py watch 'C:\Animations\FBX' 'C:\Animations\Exports' --profile human_third --retarget --overwrite
python pipeline.py clean [FOLDER ...] [--days 14] [--apply]   # stale job folders; lists only unless --apply
python pipeline.py annotate 'C:\Animations\Attack.hkx' --add 0.5 HitFrame --add 0.9 attackStop
python pipeline.py convert 'C:\Animations\Walk.fbx' 'C:\Animations\Walk.hkx' --retarget --motion auto --footsteps --loop
python profiles_manager.py list
python profiles_manager.py import 'C:\Assets\skeleton.hkx' --id my_creature --category creature
python game_test/deploy_lab.py --animation 'C:\Animations\MyIdle.hkx' --animation-only
python -m unittest discover -s tests -v
python -m unittest discover -s game_test -p 'test_*.py' -v
```

Custom mapping JSON example: `{"bones":{"COM":"mixamorig:Hips","HEAD":"mixamorig:Head"}}`. Overrides combine with automatic humanoid mapping. `--translation-scale NUMBER` overrides automatic stature matching.

## Validation, outputs and dependencies

Each job preserves the source FBX, normalized binary FBX, retargeted FBX/report (when used), the timing-compensated `prepared.fbx`/`havok-input.fbx`, HKT, generated HKO, logs and JSON receipt under the output folder's `.fo4-animation-jobs/`. `batch` writes `batch-summary.json` in its output folder. `clean` removes only job folders older than the cutoff that no `*.hkx.receipt.json` references. Only validated HKX is published. Original inputs are preserved and previous outputs are backed up before replacement. Stop watch finishes the current conversion.

Checks cover exact hierarchy, one armature/action, finite/unit-scale samples, duration, packfile11/Havok `hk_2014.1.0-r1`/8-byte layout8011, compressed animation/binding, exact track names/order/bone indices, actual binary normal blend hint, decoded frame samples and extracted-motion samples. Additive and float tracks remain unsupported.

`config.json` points to your installed Blender, Autodesk FBX Converter, FBXImporter (now `tools\FBXImporter`), HCT and isolated PyNifly29.1 reader. The reader remains under `Tools/BlenderAutoCollision/reference`; preserve that dependency or update its path. Havok/Autodesk executables are not redistributed. Havok2FBX runs in the reverse direction and only accepts32-bit intermediate assets; it is not the x64 writer. AssetCc cannot read the tested x64 output, so read-back uses the native PyNifly parser instead.

Evidence: `test-output/retarget/category-parity.json`, `test-output/rootmotion/ROOT-MOTION-EVIDENCE.md`, `exports/*.hkx.receipt.json`, and `game_test/ck-output/verification.json`. Source reference for the FO4 format: https://github.com/BadDogSkyrim/PyNifly/blob/main/docs/hkx_skeleton_format_fo4.md .


## Hand-position correction (version 2.1)

The initial weapon-unequip fixture used a posed skeleton as its FBX rest. Applying generic rest-delta retargeting changed its original wrist placement substantially. Complete native skeletons now preserve their authored absolute transforms. The lab now uses an explicitly authored hand-wave clip with neutral arms at both ends, and independent decoded joint-position checks. Backups of the previous installed animation are retained under game_test/backups; diagnosis and validation are under test-output/hand-diagnosis. This correction has passed file/pose tests; in-game appearance still needs the next user test. Restart the game before testing the updated clip.


## Anatomical pose and skin preview (version 2.2)

The first wave generator used the wrong body axes and retained curled reference fingers. It now infers right/forward/up from actual game joints, places the elbow outward and the wrist forward, orients the palm from knuckle/thumb geometry, and opens the fingers explicitly. Tests check that the old backward/clawed fixture fails these wave-specific requirements and the corrected plateau passes. These checks describe this test wave; other authored motions may intentionally bend the arm behind the shoulder.

Use **Preview HKX in Blender** in the desktop application to inspect a decoded human third-person95-bone clip on the vanilla body/hand skinning. The preview is an animated Blender project: scrub the full timeline and inspect from several angles. It does not alter the game or source HKX. Other asset categories need their own preview meshes. Extracted root travel is not applied to this body-pose preview. A simple head form supplies orientation context; this is not an in-game render.

CLI: `python preview.py exports/HandWave.hkx --output exports/previews/HandWave`.

Female preview: `python preview.py exports/FAPDance.hkx --output test-output/dance/preview --gender female`.
The reusable dance source is `examples/FAPDance.blend`, generated by `examples/make_dance.py`.
This standing dance includes sway, knee bends and alternating arm gestures. Its authoring script solves the knees against fixed foot targets; this does not add foot locking to arbitrary retargeted animations.

Numeric joint agreement only establishes export fidelity. It cannot establish that an authored pose is natural, that fingers are open, or that a game behavior displays it correctly. The updated lab clip passed decoded anatomical checks and Blender skin review; the new runtime result still needs an in-game check. Evidence: test-output/visual-check/verification.json.
