# Rail networks and hold/release trains

These features are opt-in. Existing projects without `network` or `leg_sequences` use the old exporter path. User-edited plugins are not replaced by these commands.

**13 November update:** guided shuttle creation, node-anchored stations, rail bend handles, background timetable checks, service highlighting/removal, cursor-centred zoom and pan are available. See [METRO_TOOLS.md](METRO_TOOLS.md) for the button-by-button workflow. The Advanced JSON tab retains the original service editor.

## Graphs and passing loops

Open **Launch Network Planner.cmd** for the graph editor. The initial passing-loop example is editable. **Add node** on an existing rail splits it and updates forward/reversed service paths; **Connect nodes** draws a new branch. Drag nodes or enter XYZ coordinates; every edit supports Undo/Redo. Edit the service JSON on the right to choose paths and stops. Check validates the graph before Save; saved files get backups before replacement. The train build then checks reservations against measured mesh extents. Importing an ordinary object project preserves its exact old geometry until you intentionally edit it; converting a circle to a polyline is an explicit approximation.

`examples/PassingLoop.network.json` is an authored two-track passing loop. Two services start at opposite ends, use different middle tracks, and retrace their own paths. The graph stores XYZ nodes, polyline edges, and ordered service edge paths; `{ "edge": "Name", "reverse": true }` traverses an edge backwards. Each service's `config` supplies its stations, dwell and motion limits. A loop service must close; a shuttle retraces its edge path automatically.

Commands from this folder:

```powershell
& C:\Python314\python.exe rail_network.py check examples\PassingLoop.network.json --front 4 --rear 4
& C:\Python314\python.exe rail_network.py project MyTrain.project.json examples\PassingLoop.network.json MyNetwork.project.json
& C:\Python314\python.exe object_project.py build MyNetwork.project.json
```

The project command writes a new file and keeps the old train source and roles. It removes options that belong to a single route and lists them in its result. Review the car count: a long consist may not fit a short passing loop. The exporter measures actual car extents before scheduling.

Services share one `FAPObjectLoop` on one reference. Their common cycle uses terminal padding rather than an unbounded least common multiple. The schedule reserves each complete edge and junction, sweeps the whole consist between frames, and includes `clearance_s` (two seconds by default). Greedy departure offsets are checked at frame resolution; a failed schedule reports the contested resource. An unmarked crossing/overlap is rejected: represent a physical shared section by the same edge/resource, and a junction by a shared node.

New multi-service builds author track once per graph edge, add visual switch blades and junction lamps, and write reservation evidence to `object-manifest.json`. The lamps are red while the exclusive junction reservation is occupied; the movement authority is the already checked baked timetable. Junctions currently have one stem and two branches. Each service must choose one branch at a junction. Author curved edges as polylines: multi-service automatic corner rounding, depot movement, legacy route signals/crossings, and head/tail lights are rejected rather than silently mapped to the wrong route.

For exact import of an existing route, `rail_network.py from-project PROJECT OUTPUT.network.json` stores the original geometry conventions. A one-service imported graph takes the old exporter path, including existing multi-train/depot behaviour. This preserves the Metro and TownLine config and timing exactly. Geometry edits to that graph remain authoritative.

## Per-leg train with a visible hold/release control

Set `"leg_sequences": true` on a single-train ordinary project, then build it. The NIF contains `FAPDwell00`, `FAPLeg00`, and so on. The exporter splits the old loop at existing frame boundaries; it changes no pose or duration. One independent train reference is required: different trains in a shared NIF cannot play different sequences.

```powershell
& C:\Python314\python.exe rail_consequences.py MyTrain.project.json MyLine MyTrain-build\scripts
```

Attach `FAPRailLegs_MyLine` **instead of** the cyclic train controller. Activating the train toggles `HoldRequested`. The current leg finishes; the train then completes its station dwell and waits with doors closed until released. Its optional `Blocker` property points to an obstacle: departures wait while that reference is enabled and not destroyed. Removing/disabling the obstacle releases the next departure. The game-time timer shares the NIF's menu-pause behaviour.

Save/load or unloading resets the train to stop zero. Seeking into a NIF sequence is unsupported, so the tool does not pretend to resume mid-leg. Do not attach both controllers: they would compete for animation playback. Multi-line dynamic dispatch needs separate train references and is not implemented by this one-reference controller.

## Verification and limits

`tests/test_rail_network.py` checks real Metro/TownLine config and sample equality, graph validation, disjoint passing-loop reservations, cyclic padding, exact leg partitioning, and real Papyrus compilation. With `FAP_NETWORK_BLENDER_TEST=1`, it builds the small train fixture and reads back the NIF: two moving services, four track edges, two animated switch blades, four junction lamps, and every leg/dwell boundary matching the old loop.

Evidence is in `test-output/network/results.json` and `test-output/network/blender.log`. These are actual file builds/read-back checks, not in-game observations. Rider carrying, graphical junction correctness in Fallout 4, script scheduling jitter and visible sequence chaining remain runtime checks. No CK or game launch is performed by these modules.
