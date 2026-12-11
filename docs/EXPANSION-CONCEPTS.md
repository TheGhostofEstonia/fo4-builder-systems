# Expansion concepts and agent briefs

Fourteen ideas for taking the toolkit further, each with a ready-to-use brief for an Opus 5.5 agent.
They are grouped by how far they reach:

- **Tier A, groundwork (A1–A4):** closes known gaps. Likely to work.
- **Tier B, ambitious (B1–B6):** new capability. Feasible, with real unknowns.
- **Tier C, long shots (C1–C4):** interesting first, practical second. Each may end in "it cannot be done this way", and that is an acceptable result.

Written 11 November 2026. Nothing here is built yet.

## How to use this file

1. Pick a concept. Check its **Depends on** line.
2. Start one Opus 5.5 agent with the **Shared preamble** below followed by that concept's **Brief**. Paste both, in that order.
3. Every brief has two phases with a gate between them. The agent stops after Phase 1 and reports. Read the report, then send "Go to Phase 2" (or stop there).
4. Run concepts that touch the same files one at a time. The **Owns** line in each brief says which files it may edit.

Suggested effort: medium for Tier A, high for Tiers B and C. The research phases are where the extra effort pays off.

### Suggested order

| Order | Concept | Why here |
|---|---|---|
| 1 | A1 Load-order crash finder | Until this is solved, nothing can be tested in the normal game, only in the isolated profile |
| 2 | A2 Passenger carrying study | Decides which later train concepts are worth building |
| 3 | A3 Light plugins and stable form IDs | Cheap, and every later plugin benefits |
| 4 | A4 Live route monitor | Makes every later in-game test faster to read |
| 5 | B1, B2, B3 in any order | Independent of each other |
| 6 | B4, B5, B6 | B4 and B5 lean on A2's result |
| 7 | Tier C | Pick by interest |

## Shared preamble (paste before every brief)

```text
You are working in a Fallout 4 modding toolkit at
D:\SteamLibrary\steamapps\common\Fallout 4\Tools (no git). Python is C:\Python314\python.exe.
Blender 5.2 is C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe. Only Windows
PowerShell 5.1 is installed.

READ FIRST, in this order:
- Tools\TUTORIALS.md (what every subsystem does, from the user's side)
- Tools\FalloutAnimationPipeline\CONTINUATION.md (what was built when, what is and is not
  verified in game, what is installed in Data right now)
- Tools\FalloutAnimationPipeline\README.md, top sections

WHAT EXISTS (so you do not rebuild it):
- Animation: pipeline.py (FBX to HKX, retarget, root motion, annotations, batch/watch),
  behavior_*.py (behavior subgraphs), creature.py, production_authoring.py (locomotion).
- Meshes: blender_object_export.py, blender_mechanism.py, blender_model_export.py, and the
  Blender add-ons in Tools\BlenderAutoCollision and Tools\BlenderOvergrowth. PyNifly 29.1 is
  vendored under Tools\BlenderAutoCollision\reference.
- Trains: object_route.py (route maths), route_plan.py + route_planner.py (plan files and the
  planner window), train_setup.py (one-button build/stage/install/test), object_project.py
  (plugin staging, install, rollback), train_runtime.py (generated Papyrus), train_operations.py
  (reports and diagrams). Tools\FAPTrainDemo is an older train driven by Papyrus TranslateToRef.
- Plugin records: game_test\plugin_records.py reads and writes ESP records.
- Game testing: test_session.py launches Fallout4.exe with only chosen plugins and restores the
  user's plugin lists and INIs afterwards. windows_debug.py can attach to a process it launched
  and read C++ exception messages.
- Also in Tools: CKWorldTools (heightmap worlds, a native CK bridge DLL), LipGen, Elric,
  Archive2, RailwayTrackKitIntegration, Papyrus compiler under the game folder.

KNOWN FACTS:
- The metro example ran one full timetable cycle in game on 10 November 2026 in the isolated
  profile. Not verified in game: carrying the player, door collision, sounds, departure boards,
  commuters, depot moves.
- With F4SE AND the user's full plugin list, `coc FAPtraintest` crashes, with or without any
  toolkit plugin. F4SE alone is fine; the full list without F4SE is fine. Cause unknown. Idle
  Life was ruled out. No crash logger is installed.
- Data\FAPObj_FAPMetro.esp was edited by the user in the Creation Kit. Do not overwrite it.

RULES:
- Before editing an existing file, copy it to <tool>\backups\pre-claude-<topic>-<yyyymmdd>\.
- Never write into the game Data folder, the user's plugin lists or INIs, except through the
  existing transactional paths (object_project.install, asset_package, test_session), and only
  in Phase 2 when the brief says a game test is part of the work.
- Launching the game is allowed only through test_session (it restores the profile). Tell the
  user before the first launch. Never launch the Creation Kit unless the brief says so.
- Do not download or run executables from the internet. If a third-party tool would help, name
  it, give its source, and let the user decide.
- New behaviour is opt-in. A project that does not use the new keys must build exactly as
  before; the existing tests compare against earlier output.
- Match the code style of the file you edit. Add tests beside the existing ones and run
  `C:\Python314\python.exe -m unittest discover -s tests` in FalloutAnimationPipeline before
  you report (451 tests pass today, about 4 minutes).
- Say plainly what you verified and how: read back offline, compiled, or seen in game. Never
  describe something as working in game unless a game run showed it.

TWO PHASES:
- Phase 1, research: answer the brief's questions with evidence (file and line, record dumps,
  measurements, log lines). Change nothing in the project. Write your findings to
  Tools\research\<concept-id>-findings.md and stop. End with a recommendation: build as
  briefed, build a smaller version (say which), or do not build (say why).
- Phase 2, build: only after the user says "Go to Phase 2". Build the smallest version that
  delivers the outcome, test it, and update TUTORIALS.md and CONTINUATION.md.
```

---

## Tier A: groundwork

### A1. Load-order crash finder

**Idea.** A tool that finds which plugins or F4SE DLLs crash a cell, by bisecting automatically: it launches the game with half the list, sees whether it survives, and narrows down.

**Why.** The user's normal game crashes in the test cell and the cause is still unknown. Six manual runs took an hour and only ruled things out. Every later concept needs in-game testing, and today that only works in the isolated profile.

**What makes it hard.** The crash needs F4SE *and* the plugin list together, so there are two lists to bisect, and plugins have masters that must stay enabled. A run takes 1–4 minutes and the crash time varies (39 s to 160 s seen), so "survived" needs a careful definition.

**Depends on.** Nothing.

**Brief.**

```text
CONCEPT A1: Load-order crash finder.
OUTCOME: one command that reports the smallest set of plugins and F4SE DLLs that reproduces a
crash in a given cell, with the evidence for each step.

PHASE 1 QUESTIONS:
1. How does test_session.run choose plugins and masters, and how did the earlier F4SE probe
   launch f4se_loader.exe and track the game process? (CONTINUATION.md "FAPtraintest crash
   investigation" lists the six runs and their results.)
2. Can windows_debug.py attach to the game started by f4se_loader (the loader exits at once and
   the game is a child process)? If it can, what does it capture at the crash: exception code,
   faulting module, C++ message?
3. How can F4SE DLLs be disabled per run without touching the user's files permanently?
   Options to weigh: renaming inside Data\F4SE\Plugins with a journal that is always restored,
   or a per-run plugin directory. Check what the F4SE loader actually supports in this version
   (f4se_readme.txt, f4se_whatsnew.txt in the game folder).
4. What is a sound "survived" rule, given crashes at 39 s to 160 s? Propose a run length and a
   retry rule, and estimate total time for 87 plugins and 28 DLLs.
5. Which crash-logging F4SE plugins exist for game version 1.11.240 that the user could install
   instead? Name them and where they come from. Do not install anything.

PHASE 2 BUILD: crash_finder.py in FalloutAnimationPipeline. Delta-debugging over two sets
(plugins with master closure, DLLs), resumable from a journal, every run through the same
restore guarantees as test_session, a plain report at the end. Tests use a fake launcher that
"crashes" for a chosen pair. Then run it for real on FAPtraintest, with the user told first.

OWNS: new crash_finder.py, tests\test_crash_finder.py, small additions to test_session.py.
STOP AND REPORT IF: DLLs cannot be disabled reversibly, or a run cannot be made to restore the
profile after a hard kill.
```

### A2. Passenger carrying study

**Idea.** Find out, with measurements, how the player and NPCs can actually ride a moving train, and pick one method to build on.

**Why.** The trains look and behave like trains, but nobody knows whether you can stand in one as it moves. Half the later concepts depend on the answer.

**What makes it hard.** Four different mechanisms might work, each with a catch:
- **Keyframed collision** on the moving car, copied from the vanilla Institute cart. Built already, never ridden.
- **A moving reference**: the car is its own object moved by `TranslateTo`, as FAPTrainDemo does, so the engine moves its collision.
- **Seats as furniture**: the player sits and is held in place.
- **`SetVehicle`**: the engine's own mount system, which today only accepts an Actor.

**Depends on.** A1 helps but is not required; the isolated profile is enough.

**Brief.**

```text
CONCEPT A2: Passenger carrying study.
OUTCOME: a measured answer to "what carries a rider on a moving train in Fallout 4", and one
recommended method with its limits.

PHASE 1 QUESTIONS:
1. How does vanilla carry the player on moving things? Read the records and NIFs, do not guess:
   the Institute cart (PowerLiftMiniCart01.nif), elevators, the vertibird (an Actor with
   SetVehicle and furniture keywords), any Nuka-World ride. Fallout4.esm and the BA2s are
   readable with game_test\plugin_records.py and ba2_assets.py. Report record types, scripts,
   keywords and collision layers for each.
2. What do Actor.psc and ObjectReference.psc in Data\Scripts\Source\Base say about SetVehicle,
   AttachTo, TranslateTo, SetMotionType and furniture? Quote the declarations and comments.
3. What did passenger_probe.py measure so far, and what can it measure? (It compares logged
   rider positions with the route.)
4. Design four small test rigs, one per mechanism, each a short straight shuttle with one car:
   (a) baked NIF with keyframed collision (exists: moving_collision), (b) a car reference moved
   by TranslateTo along the same route samples, (c) a furniture seat on the car, (d) a train
   built as an Actor so SetVehicle applies. Say what each needs that does not exist yet.

PHASE 2 BUILD: build rigs (a) and (b) first (both are mostly existing code), run each in the
isolated profile with passenger_probe logging, and report drift in units per second, whether
the rider falls through, and what happens at acceleration and at the turnaround. Build (c) and
(d) only if (a) and (b) both fail. The user must stand on the car for these runs: write exact
console steps for them and ask before each launch.

OWNS: passenger_probe.py, new research rigs under object-projects\carry-*, new
tests\test_carrying.py. Do not change blender_object_export.py defaults.
STOP AND REPORT IF: no mechanism holds the rider within 10 units over a 30 s ride.
```

### A3. Light plugins and stable form IDs

**Idea.** Stage train plugins as light plugins (ESL-flagged), and keep form IDs the same when a plan changes, so an update never breaks a save.

**Why.** Each line takes a full plugin slot today, and the game allows about 250. Re-staging after adding a station can renumber references, and a save that remembers the old numbers then points at the wrong objects.

**What makes it hard.** Light plugins have a small form ID range and the source plugin for cell placement must not be light itself (staging already rejects that). Stable IDs need a ledger that survives rebuilds.

**Depends on.** Nothing.

**Brief.**

```text
CONCEPT A3: Light plugins and stable form IDs.
OUTCOME: `stage` can write an ESL-flagged plugin, and re-staging a changed plan keeps every
existing record's form ID.

PHASE 1 QUESTIONS:
1. How does object_project.stage allocate form IDs today (order, start, HEDR next ID), and what
   changes when stations, crossings, commuters or ground tiles are added or removed?
2. What are the exact rules for light plugins in game version 1.11.240: header flag, form ID
   range, record limit, restrictions on overriding a cell from a non-light master? Find them in
   vanilla data (the Creation Club .esl files in Data are examples to read) and in the Creation
   Kit's own behaviour as documented in the game folder. Count how many records the metro and
   TownLine plugins use.
3. What breaks in a save when a persistent reference changes form ID or disappears? Find what
   the engine stores for scripted references (the train controller keeps state).

PHASE 2 BUILD: an ID ledger file beside the plan (name to form ID, never reused), `light: true`
in the plan's placement with validation of the range, tests that re-stage after edits and
compare IDs, and a check that refuses a change which would retire an ID a controller property
points at without warning.

OWNS: object_project.py, route_plan.py (placement key only), train_setup.py,
tests\test_train_runtime.py, tests\test_route_plan.py.
```

### A4. Live route monitor

**Idea.** While the game runs, the planner shows the train moving on the map, reads the game's log as it is written, and marks each arrival against the timetable.

**Why.** Today you learn what happened after you quit. Watching early, late and missing events as they happen makes every test readable.

**What makes it hard.** Papyrus writes its log in bursts, not line by line, and the script only logs station events, so position between stations has to be predicted from the route and corrected at each event.

**Depends on.** Nothing.

**Brief.**

```text
CONCEPT A4: Live route monitor.
OUTCOME: during "Test in game", the planner draws each train's predicted position, ticks off
arrivals and departures against the timetable, and shows how late each one was.

PHASE 1 QUESTIONS:
1. How often does Fallout 4 flush Papyrus.0.log? Measure it: read the timestamps and file sizes
   in the saved logs under test-sessions, and state how you would measure it live.
2. Which lines does the generated controller write (train_runtime.py: FAP_TRAIN|arrive, depart,
   park, loop, depot, skip) and what time base do they carry?
3. Could the controller cheaply log a heartbeat (game time and loop phase every few seconds)
   without flooding the log? What does a Debug.Trace cost per call?
4. Is there a faster channel than the log that needs no F4SE: for example a script writing to
   an INI or a file the game exposes? Check the base script sources for file functions before
   assuming there is none.

PHASE 2 BUILD: a log follower in train_setup (thread, tolerant of partial lines and log
rotation), a monitor panel in route_planner.py that animates trains from Route.sample and
snaps to each logged event, and a lateness table. Tests feed a recorded log at speed.

OWNS: train_setup.py, route_planner.py, train_runtime.py (heartbeat only),
tests\test_route_planner.py, tests\test_train_runtime.py.
```

---

## Tier B: ambitious

### B1. Junctions and a rail network

**Idea.** More than one line: track that branches at switches, several services sharing track, and signals that protect the junctions.

**Why.** Today a route is one closed loop or one out-and-back line. Real networks have branches, passing loops and terminals.

**What makes it hard.** The whole timing model assumes one path and one cycle. A network needs a track graph, routes as paths through it, and a timetable solver that stops two services using one stretch at once. The baked animation also needs one common cycle length for every service.

**Depends on.** Nothing, but it is the largest change to `object_route.py` yet.

**Brief.**

```text
CONCEPT B1: Junctions and a rail network.
OUTCOME: a plan can hold a track graph with switches and several services; the build bakes all
services into one synchronized animation with switch blades and junction signals that are
provably conflict-free.

PHASE 1 QUESTIONS:
1. Which parts of object_route.Route assume a single path (stations, legs, timeline, signal
   blocks, depot)? List each with file and line. The depot spur (depot_spur, depot_plan,
   journey_pose) is the one existing case of a second path: how far does it generalise?
2. What is the smallest data model for a network: nodes, edges with geometry, services as
   ordered edge lists with stops? Show the metro example expressed in it unchanged.
3. How do several services with different round-trip times share one cyclic animation? Work
   out the common cycle (least common multiple with padding at terminals) and its cost in
   frames and NIF size for two and three services.
4. What is the simplest correct conflict rule: reserve each edge and junction for a time
   window, as train_operations already does for blocks? Show how a timetable is found (greedy
   offsets first, search only if needed) and how a failure is explained to the user.

PHASE 2 BUILD in slices, each tested before the next: (1) track graph and one service on it
giving identical output to today for existing plans; (2) a passing loop on a shuttle so two
trains can run on single track; (3) a branch with a switch whose blades animate; (4) junction
signals; (5) planner tools for drawing branches. Stop after any slice the user is happy with.

OWNS: object_route.py, blender_object_export.py, route_plan.py, route_planner.py,
train_operations.py and their tests. Run alone: nothing else may edit these meanwhile.
STOP AND REPORT IF: slice 1 cannot reproduce today's output for the metro and TownLine exactly.
```

### B2. Stations and scenery from the game's own kit

**Idea.** Generate real stations: shelters, benches, lamps, signs, stairs, fences, plus bridges and embankments where the track is above or below the ground, all from vanilla pieces.

**Why.** Platforms are plain grey slabs and the track floats. Vanilla subway, airport and roadside kits already contain everything a station needs, with textures, collision and LOD.

**What makes it hard.** Choosing pieces that fit together needs their real sizes and snap points, which are only in the meshes. Placing hundreds of references by script needs care with the cell and with performance.

**Depends on.** Nothing. A3 helps (more records).

**Brief.**

```text
CONCEPT B2: Stations and scenery from the game's own kit.
OUTCOME: a `scenery` option that dresses each station and the trackside with vanilla statics
placed as references, plus supports wherever the track is more than a set height above ground.

PHASE 1 QUESTIONS:
1. Which vanilla kits suit a station? Search Fallout4.esm STAT/SCOL/MSTT/FURN editor IDs and
   the Meshes BA2 for subway, train, station, platform, bench, lamp, sign, fence, stairs,
   bridge, pillar. For the best 30 candidates read the NIF bounds (OBND and the mesh itself)
   and report size, pivot position and whether it has collision.
2. How did the user place floors by hand (the scaled AirportFloor01 grid in
   Data\FAPObj_FAPMetro.esp) and how does object_project.ground_layout automate it? The same
   pattern is the starting point.
3. What is a sensible layout rule per station: shelter over the middle third of the platform,
   benches under it, a lamp every N metres, a name sign at each end, a fence on the far edge?
   Express it as data so the user can change it.
4. What does a few hundred extra references cost? Check the limits and the persistent versus
   temporary choice already made in stage.
5. Can Tools\BlenderOvergrowth output be placed along the trackside by the same mechanism?

PHASE 2 BUILD: a scenery catalogue file (piece, size, pivot, role), a layout function in pure
Python with tests, staging support, planner checkboxes, and one Blender preview render that
places boxes of the right size so the layout can be checked without the game.

OWNS: new train_scenery.py and scenery catalogue JSON, object_project.py (staging hook),
route_plan.py and route_planner.py (options), tests.
```

### B3. Navmesh for platforms

**Idea.** Write the walking mesh for platforms automatically, so commuters and companions can walk on them.

**Why.** Without navmesh, NPCs on a platform stand still or wander off the edge. Today the tutorials tell the user to paint it by hand in the Creation Kit.

**What makes it hard.** The navmesh record format is intricate: triangles with neighbour links, edge flags, cover data, links to neighbouring meshes, and a grid for fast lookup. A wrong link can crash pathfinding. The Creation Kit also rebuilds some of it on save.

**Depends on.** Nothing. Useful with B2 and B5.

**Brief.**

```text
CONCEPT B3: Navmesh for platforms.
OUTCOME: staging writes a valid navmesh record for each platform (and the ground floor if
enabled) that the Creation Kit opens without warnings and NPCs use in game.

PHASE 1 QUESTIONS:
1. What is the exact layout of the NAVM record in this game version? Derive it from data, not
   memory: dump several small vanilla interior navmeshes from Fallout4.esm with
   game_test\plugin_records.py and decode them field by field. The xEdit definition file kept
   in FalloutAnimationPipeline\research\creature-resources (wbDefinitionsFO4.pas) describes
   the record: use it as the map and the dumps as the proof.
2. Which fields can be written simply (vertices, triangles, neighbour indices) and which must
   be computed (the lookup grid, edge links, cover)? What does the Creation Kit recompute on
   load or on "finalize"?
3. What does the interior cell need besides the record (NAVI entries in the plugin's navmesh
   info map)? Find how a plugin that adds one navmesh to an existing cell looks: build the
   smallest case by hand and compare with a vanilla example.
4. How will a wrong navmesh be detected before the game? Propose offline checks (every
   neighbour link symmetric, no degenerate triangles, grid covers every triangle).

PHASE 2 BUILD: a navmesh writer for flat rectangles first (one platform, two triangles), then
platform plus ground with the track strip cut out. Validate by opening the plugin in the
Creation Kit (ask the user first, this launches the CK) and by a commuter walking test in the
isolated profile.

OWNS: new navmesh.py, object_project.py (staging hook), tests\test_navmesh.py.
STOP AND REPORT IF: the Creation Kit rewrites or rejects the record in a way that cannot be
matched offline.
```

### B4. A train you can drive

**Idea.** A cab control: the player sets throttle and brake, and the train moves along the planned track at whatever speed results, obeying signals and stopping at platforms.

**Why.** Everything so far is a recording that plays back. Driving turns the line into something to do.

**What makes it hard.** A baked animation cannot change speed. The train has to be moved live, as the old FAPTrainDemo does with `TranslateToRef` between markers. That means following curves smoothly at changing speed from script, at script speed, with doors, wheels and collision still in step.

**Depends on.** A2 (the rider must be carried). A4 helps for testing.

**Brief.**

```text
CONCEPT B4: A train you can drive.
OUTCOME: a `driven` train mode where a cab control sets speed, the train follows the planned
track, stops accurately at platforms on request, and scheduled trains on the same line still
run.

PHASE 1 QUESTIONS:
1. How does Tools\FAPTrainDemo\FAPTrainController.psc move a car (TranslateToRef through a chain
   of markers, speed per segment, OnTranslationAlmostComplete)? What did its runtime logs show
   about position error and timing? (10 November runs logged arrivals within a unit.)
2. How smooth can script-driven motion be? Work out marker spacing against speed and script
   update rate, and what TranslateTo's own speed and rotation parameters allow. Is there a
   spline version of the call in ObjectReference.psc?
3. How does the player give input without F4SE: an activator lever with several positions, a
   terminal, favourites keys? List what the base scripts expose for input.
4. How do a driven train and baked timetable trains share track safely? Reuse the block logic
   in object_route (signal_states): the driven train reads the signal ahead from the same
   timetable the baked trains follow.
5. What from A2 carries the rider on a moving reference?

PHASE 2 BUILD: generate the marker chain from the plan, a driving controller script with a
simple speed model (accelerate, coast, brake, hard stop at a red signal), a cab lever, wheel
and door sequences on the car NIF, and a test line. Game test with the user driving.

OWNS: new train_driving.py, train_runtime.py (new script template), object_project.py (staging
of markers and the car reference), blender_object_export.py (a single-car NIF without baked
travel), tests.
STOP AND REPORT IF: A2 found no way to carry the rider on a moving reference.
```

### B5. Passengers who really board

**Idea.** NPCs walk onto the train, sit down, ride, and get off at their stop.

**Why.** Today commuters fade out when the train leaves and fade in at the next station. It reads as a trick as soon as you watch closely.

**What makes it hard.** It needs three unsolved things at once: carrying an actor (A2), walking onto a moving object's floor (B3 covers the platform, not the car), and holding an actor in a seat that moves.

**Depends on.** A2 and B3.

**Brief.**

```text
CONCEPT B5: Passengers who really board.
OUTCOME: at a station, waiting NPCs walk to a door, take a seat inside, ride to their stop and
walk off, with a fallback to today's fade when any step fails.

PHASE 1 QUESTIONS:
1. Take A2's findings: which mechanism holds an actor on the car? If it is furniture, how does
   an actor enter furniture that is part of, or attached to, a moving object? Read how the
   vertibird seats its passengers (records, keywords, scripts).
2. How do vanilla scenes move NPCs through a door on a schedule: packages with travel and sit
   targets, scenes, or scripted MoveTo? Which works on references the plugin creates?
3. The doors are open for a fixed window (door_s, door_hold_s). How long does an NPC need to
   walk 3 m and sit? What happens to one who is still in the doorway when the doors close?
4. What is the cheapest convincing version: seat the NPC directly from the platform edge the
   moment the doors are fully open (a short blend, no walking inside)?

PHASE 2 BUILD: the cheapest convincing version first, with the fade as fallback, then walking
if the first works. Game test with one commuter and one station pair.

OWNS: train_runtime.py (commuter logic), object_project.py (seat references), tests.
STOP AND REPORT IF: no mechanism keeps a seated actor in place for one leg.
```

### B6. Motion from video

**Idea.** Film a person doing a move on a phone, and get a Fallout 4 animation out.

**Why.** The pipeline already turns any humanoid FBX into a game clip, with retargeting, root motion and footstep detection. The missing piece is getting motion in without animating by hand.

**What makes it hard.** Pose estimation from one camera gives jittery joints, guessed depth and sliding feet. Turning it into clean bone rotations on a skeleton is most of the work. It also needs a model that runs on this PC and is licensed for the use.

**Depends on.** Nothing.

**Brief.**

```text
CONCEPT B6: Motion from video.
OUTCOME: `python pipeline.py capture VIDEO OUTPUT.hkx` produces a validated clip from a single
video of one person, good enough for an idle or a gesture.

PHASE 1 QUESTIONS:
1. Which open pose-estimation models give 3D joints from one video, run on Windows with the
   GPU in this PC, and allow this use? Report licence, size, speed and output format for each.
   Do not download any: list them with sources and let the user choose.
2. What does retarget_fbx.py need as input (bone names, a real rest pose, one armature, a
   supported frame rate)? What is the shortest path from 3D joint positions to that: an FBX
   written through Blender from joint positions with rotations solved per bone?
3. How bad is the raw result? Define measurements the pipeline can already make: foot slide
   from quality.py, contact detection from footsteps.py, joint jitter as high-frequency energy.
4. Which clean-up steps matter most: smoothing, foot locking with contact_correction.py, fixing
   the ground height, limiting joint angles? Order them by measured effect on a test clip.
5. What does the user have to do when filming (camera still, whole body in frame, good light)?

PHASE 2 BUILD: with the user's chosen model installed by the user, a capture step that writes
joint data, a Blender script that builds the armature and bakes rotations, then the existing
convert path. Show before and after measurements and a skinned preview (preview.py).

OWNS: new capture.py, new blender_capture_rig.py, pipeline.py (one subcommand), tests.
STOP AND REPORT IF: no suitable model can be used under its licence on this machine.
```

---

## Tier C: long shots

### C1. The train as a creature

**Idea.** Build the train as an Actor: a creature whose skeleton is the cars, doors and wheels, animated by HKX clips from the animation pipeline and driven by a behavior graph.

**Why I find it interesting.** It joins the two halves of the toolkit. An Actor can be a vehicle (`SetVehicle` exists for exactly this), can be seen and targeted by AI, has real root motion, and its animation events can fire sounds and effects from the clip itself. It may solve carrying, sounds and events in one move.

**What makes it hard.** Root motion over hundreds of metres in one clip, a custom race and skeleton with behaviors (the creature and behavior tools exist but are only proven on small cases), collision for an actor the size of a train, and AI that must never decide to turn round.

**Depends on.** A2's findings on `SetVehicle`.

**Brief.**

```text
CONCEPT C1: The train as a creature.
OUTCOME: a judgement, backed by a working fragment, on whether a train can be an Actor.

PHASE 1 QUESTIONS:
1. What is the vertibird, exactly? Dump its Race, NPC, skeleton, behavior project and the
   scripts that seat the player. What does SetVehicle require of the vehicle Actor?
2. Can the pipeline produce the pieces: a skeleton with one bone per car, door and wheel
   (blender_model_export.py), clips whose Root travels a full leg (root_motion.py: what is the
   longest travel it has validated, and what limits apply to extracted motion in one clip?),
   a behavior graph that plays them (behavior_pipeline.py, linked-core mode)?
3. How would a 126 s loop be split into clips (one per leg and one per dwell) and chained so
   the Actor ends each leg exactly at the platform? What drift builds up over ten cycles?
4. What stops an Actor this size behaving like one: AI packages, collision capsule, combat,
   being pushed? Find the flags vanilla uses for the vertibird and for turrets.

PHASE 2 BUILD: the smallest fragment only: a one-car "creature" that travels one straight leg
by root motion in the isolated profile, with the player mounted by SetVehicle. Measure the end
position against the plan. Do not build the full train before reporting.

OWNS: research folder only, plus new files; no edits to existing modules in Phase 2.
STOP AND REPORT IF: extracted root motion cannot cover a full leg in one clip or a chain.
```

### C2. Lines in the open world

**Idea.** Run a line across the Commonwealth, or a new worldspace: track that follows the terrain, crosses cell boundaries, and is visible from far away.

**Why I find it interesting.** A train that leaves Sanctuary and arrives in Diamond City is the version of this everyone imagines.

**What makes it hard.** Exterior worlds load only the cells near the player. A baked animation belongs to one reference in one cell, and disappears when that cell unloads. The train would need to be handed from one loaded piece to the next, drawn as distant LOD when far, and laid on terrain that the game stores as heightmaps per cell.

**Depends on.** B1's track graph helps. CKWorldTools already reads and writes heightmaps.

**Brief.**

```text
CONCEPT C2: Lines in the open world.
OUTCOME: a design, with one measured experiment, for a train that crosses exterior cells.

PHASE 1 QUESTIONS:
1. What happens to a reference playing a NIF animation when its cell unloads, and to one whose
   animated parts travel far outside its own cell? Find the limits: object bounds (stage caps
   them at 32767 units), uGridsToLoad, and what "persistent" changes.
2. How does vanilla show large moving things at a distance (vertibirds, the Prydwen)?
3. Can the route be cut into segments about one loaded area long, each its own reference and
   NIF, all started from one shared clock so the train passes from one to the next without a
   seam? What is the error at the join if two controllers start a tenth of a second apart?
4. How does track follow terrain? Tools\CKWorldTools (heightmap.py, worldspace.py,
   terrain_geometry.py) reads heights: can a plan take its point heights from a worldspace and
   report where cuttings, embankments and bridges are needed?
5. What would distant LOD for track and train need (object LOD generation is a Creation Kit
   job: say which parts can be prepared offline)?

PHASE 2 BUILD: one experiment only: a straight line across three cells of a small test
worldspace made with CKWorldTools, in two segments with a shared clock, measured at the join.

OWNS: research folder and new files only.
STOP AND REPORT IF: animated parts stop drawing once they leave the reference's loaded cell.
```

### C3. Route planning inside the Creation Kit

**Idea.** Draw the line in the Creation Kit's own render window, on the real terrain and around real buildings, and have the planner follow along.

**Why I find it interesting.** The planner is a blank grid. The place where a line has to fit is the cell, with its walls and clutter, and that only exists in the CK.

**What makes it hard.** The Creation Kit has no plugin interface. The toolkit already has a native bridge DLL for it (CKWorldTools, loaded through CKPE), found by reverse engineering, and earlier notes record that a string search in the CK binary timed out. Each new hook is slow, fragile work tied to one CK build.

**Depends on.** Nothing in this file. Depends on the existing native bridge.

**Brief.**

```text
CONCEPT C3: Route planning inside the Creation Kit.
OUTCOME: the cheapest way to see a plan in the Creation Kit and bring Creation Kit positions
back into the plan, with the native route only if a file-based route fails.

PHASE 1 QUESTIONS:
1. Without any native code, how far does a round trip through plugin files go? The planner
   could stage marker references (one XMarker per control point, already a supported record),
   the user moves them in the CK and saves, and the planner reads the positions back. The user
   already edits staged plugins in the CK: what did their save change, and what would a reader
   need to tolerate? (CONTINUATION.md records the diff.)
2. What does the existing native bridge do and how is it built and tested?
   (Tools\CKWorldTools\native: ckworldtools.cpp, build.ps1, the test executables, README.) What
   CK build is it tied to?
3. What would a live link need: reading the selected reference's position and writing one?
   Which of those does CKPE already expose (the CKPE DLLs and the .toml in the game folder)?
4. What is the failure cost: can a bad hook corrupt a plugin, and how is that prevented?

PHASE 2 BUILD: the file round trip first: "Send points to the Creation Kit" and "Read points
back" in the planner, tested with a plugin edited by hand. Native work only if the user asks
for it after seeing that.

OWNS: route_plan.py, route_planner.py, object_project.py (marker staging and reading), tests.
Do not edit Tools\CKWorldTools\native in this concept without a separate go-ahead.
```

### C4. A line that runs itself

**Idea.** A railway with consequences: trains that run late when something blocks the track, signals that hold them, a dispatcher terminal where the player reroutes or holds trains, settlements supplied by rail, and raiders who stop a train.

**Why I find it interesting.** It turns a scenery piece into a system the player can break and repair.

**What makes it hard.** Everything today is one fixed recording. Lateness means the animation can no longer be one baked loop: it has to be played leg by leg, with each leg started by script when the track ahead is clear. That is a different runtime, sitting between the baked loop and the fully driven train of B4.

**Depends on.** B1 for anything involving more than one line. B4's research on script-driven motion.

**Brief.**

```text
CONCEPT C4: A line that runs itself.
OUTCOME: a runtime where each leg is a separate sequence started by the controller, so a train
can be held, delayed or cancelled, plus one visible consequence built on it.

PHASE 1 QUESTIONS:
1. Can one NIF hold a sequence per leg and per dwell, and can the controller chain them without
   a visible jump? The exporter already writes several sequences on the same nodes (Parked,
   ToDepot, Stabled, FromDepot): how are they switched, and what was the measured gap?
2. With several trains in one NIF, can each be started independently, or does one reference
   play one sequence at a time? If one at a time, each train needs its own reference: what
   does that change in staging and in signal animation?
3. What decides "the track ahead is clear" at run time? The block logic exists in Python
   (object_route.signal_states): which part must move into Papyrus, and how big is it?
4. Which consequence is cheapest and most readable in game: a dispatcher terminal with "hold
   train" and "release", a fallen obstacle the player must clear, or a late train announced on
   the platform? What records does a terminal need (study a simple vanilla terminal)?
5. What happens on save and load mid-leg?

PHASE 2 BUILD: per-leg sequences and a controller that starts each leg when clear, proven
identical in timing to the baked loop when nothing interferes; then one hold-and-release
control at a station. Game test in the isolated profile.

OWNS: object_route.py (leg splitting), blender_object_export.py (per-leg sequences),
train_runtime.py (leg controller), object_project.py, tests. Run alone.
STOP AND REPORT IF: chaining sequences shows a visible jump that cannot be removed.
```

---

## What I would do first, and why

- **A1**, because it unblocks testing in the real game, and the answer may be useful beyond this toolkit.
- **A2**, because whether a rider can be carried decides if B4, B5 and C1 are worth starting.
- **C1** is the one I would most like to see tried. It is the least likely to work, and if it does, carrying, sounds and events all come from the engine's own vehicle system instead of being imitated.
