# Metro and railway authoring update — 13 November 2026

Restart **Launch Network Planner.cmd** to use the new tools. The ordinary **Launch Route Planner.cmd** still handles a single rounded route, stations, grades, crossings and setup as before.

## Shape existing rails

Choose **Shape rails**. Click a rail to insert a square bend handle, then drag it. Existing handles can also be dragged. Select a handle and press Delete, or use the Delete button, to remove it. Inserting and dragging a new handle is one Undo step. Graph endpoints stay connected to their nodes; adding bends does not create a junction or change any service's edge list.

These are authored polylines, not automatic spline easements. Use enough points for the intended curve and review the exported train's heading and platform alignment. Circle edges must first use the explicit **Convert selected circle to polyline** command.

The mouse wheel now zooms around the cursor. Hold the middle mouse button to pan. **Fit** returns the whole graph to view.

## Create a service without writing JSON

1. Open the **New service** tab. Enter a unique service name, top speed in metres/second and station dwell in seconds.
2. Pick each station node and click **Add station node** in travel order. Up/Down reorders the list; Remove removes a draft stop.
3. Click **Create shuttle service**. The planner follows the shortest existing rails by 3D length between the requested nodes, then the train returns along the same path. It does not draw missing rails. The highlighted path shows the selected service.
4. If replacing an example service, choose it under **Highlight service path**, then **Remove highlighted service**. At least one valid service is retained. Undo restores the complete removal.
5. Review the path and check its timetable. Advanced JSON remains available for a different branch, a loop, individual dwell times, door sides and custom service settings.

New guided services store `station_nodes`. The network derives their stop distances from the current edge geometry, so their stations follow the same nodes after a bend is moved or an edge is split. Imported older services retain their existing numeric stop distances. A node intended as a station should sit on a sufficiently long straight section. Check the train's front/rear overhang and platform alignment; the tool does not create a buffer beyond a terminal automatically.

## Check a timetable before exporting

Open **Timetable**, enter the whole consist's **front extent** and **rear extent** relative to its lead route point, then click **Check timetable**. Include every car and coupler: rear extent is often much larger than front extent. For example, the existing two-car Metro build reaches about 6 m forward and 19 m rearward; these are planning hints for that specific build, not defaults for every train.

The check runs in the background and reports a common cycle, departure offsets and terminal padding, or the contested resource when it cannot schedule the services. A graph or dimension change invalidates the result. Supplied dimensions are provisional: the exporter always checks again using its measured meshes. This check does not verify collisions or game playback.

When **rail_network.py project** imports a train mesh project, its old distance-based speed zones are now removed along with the old route. Author any new speed zones in the appropriate service config. Exact legacy route import still retains the original service settings.

## Metro controller changes

- Overdue arrival, door, departure and sound events now run in timestamp order. A delayed timer can no longer process an arrival before an earlier departure and leave a faded commuter waiting to alight at a stop already processed.
- Rejected loop, parked or depot animations stop the controller, stop its sound loops and settle faded commuters. It does not continue advancing the timetable as though motion succeeded. A later cell reload can initialize the controller again.
- New ordinary route exports use these fixes automatically.

The compiled `FAPTrain_FAPMetro.pex` and its source were installed using an edit-protected transaction after Fallout 4 was closed. The installed Metro ESP, NIFs, plugin lists and INIs were preserved. The Metro is still in **FAPtraintest**, reached with `coc FAPtraintest`, then `bat metro` after loading. Use the isolated test profile for regression testing; the historical full F4SE load-order crash has not been diagnosed by this update.

To revert, close Fallout 4, then run **Revert Metro Update.cmd** under `test-output/metro-tools-20261113/metro-script-update`, or run from this folder:

```powershell
& C:\Python314\python.exe metro_update.py rollback
```

The rollback refuses to overwrite subsequent script edits. Revert this patch before rolling back an older whole-Metro installation receipt. The patch was compiled and its installed hashes checked; its new behavior has not been visually verified in game. Passenger carrying remains unresolved.

## Example and verification

`test-output/metro-tools-20261113/MetroLocal.network.json` was made through the guided editor model, using the existing Metro mesh project. The actual Blender/NIF build and staged `FAPObj_MetroToolsDemo.esp` are under `MetroLocal.project-build`. They are outside Data and are not installed. The build reports terminal train-overhang warnings; review them before using the example as a playable route. Network staging does not provide the ordinary Metro's departure boards, sounds or commuters.

Regression run: 67 tests, 65 passed and two optional Blender fixtures skipped. The new example was separately exported through real Blender and staged with a compiled controller. The installer was exercised against a temporary game root for live-game refusal, edit protection, idempotence and exact rollback. The 12 new focused tests were rerun after the installer cleanup. Logs, installation proof and the source-hash receipt are in `test-output/metro-tools-20261113/`.

Original files are preserved in `backups/pre-metro-tools-20261113/`.
