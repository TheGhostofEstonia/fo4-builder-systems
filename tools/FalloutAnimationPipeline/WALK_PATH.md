# Walking path demo

To see the installed demo, double-click **Launch Walking Demo.cmd**. It opens `FAPAnimationLab` for up to five minutes with the published walking NPC. Exit Fallout 4 normally when finished; the original INIs and plugin lists are restored. This launcher uses the verified test sandbox and its matching published animation files, leaving the main game installation intact.

To rebuild it, open **Launch Animation Pipeline.cmd > Behavior subgraphs > Build walking example**. This reads `examples/walk-path.json`, reuses a walking cycle from your installed Fallout 4 archive, saves a Blender scene and FBX, and converts the result with Havok Content Tools. The walking behavior project is then selected automatically. Choose **Build & test** to run it in the isolated `FAPAnimationLab` test cell.

The route starts at the actor's placement, walks forward, turns right, then turns left and walks forward again. The test actor initially faces into the room so the complete route remains visible from the spawn view. It is about 9.55 meters long at the configured 70 game units per meter. Corners are rounded. Travel accelerates and decelerates; gait phase follows distance so the authored stride stays tied to speed.

The animation is a one-shot with extracted planar translation and turning. The linked graph sets animation-driven movement and allows rotation. At completion it blends to Idle; the demo script then restores the starting XYZ and heading. It repeats the command cycle automatically. No AI pathfinding or scripted translation is used to move the actor along this authored route.

Edit `examples/walk-path.json` to change `points_m`, `speed_m_s`, `corner_radius_m`, or `units_per_meter`, then rebuild the walking example. Points are open-path XY coordinates in meters, beginning at `[0, 0]`; the first segment should face the actor's local +Y direction. Keep the route inside the test room. This does not generate navmesh or automatically avoid obstacles.

Generated files are `examples/PathWalk/PathWalk.blend`, `PathWalk.fbx`, `PathWalk.hkx`, and `path-walk-report.json`. The Blender scene contains the native 95-bone armature and an editable path overlay. Only the armature is exported. Preserve a separate copy before hand-editing generated examples.

For your own traveling FBX, use the clip editor with **FBX root motion: planar**, disable **Loop**, select a return state, and enable **Reset actor to start after finishing**. Existing HKXs must already contain extracted motion; choosing an FBX extraction mode does not rewrite them.

Runtime reports keep graph/clip events separate from measured actor positions and headings. A reset project must complete two cycles, with travel and turn magnitudes compared against its authored motion. Endpoint tolerance scales with route length, up to 75 game units; reset tolerance is 2 units and 2 degrees. This does not establish foot contact, collision quality or general AI movement.

CLI:

```powershell
python walk_path.py examples/walk-path.json
python behavior_workflow.py examples/behavior-path-walk.json --test
```

The published plugin is `Data/FAPPathWalkTest.esp`. In a working normal game session, `coc FAPAnimationLab` reaches the same cell. The walker is **Subgraph Test Actor**, beside the original two test actors. The direct walking launcher is provided because the main directory's direct executable launch previously stalled even after the earlier demo was removed.

Current verification: `behavior-projects/FAPPathWalk/final-verification.json`. Keep the game window focused while it starts. The original lab actors can display a PlayIdle notification because their separate demonstration assets are not included in this walking sandbox. The walker uses its own linked graph.
