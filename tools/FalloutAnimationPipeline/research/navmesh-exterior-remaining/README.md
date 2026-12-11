# Navmesh and exterior experiment findings - 11 November 2026

These are opt-in experimental authoring tools. No Creation Kit or game launch was performed by this workstream. They do not establish pathfinding, carrying, animated-node visibility, or exterior streaming correctness.

## B3: NAVM/NAVI authoring

Implemented `navmesh.py` with v15 NVNM/NVMI readers and writers, reciprocal edge validation, finite/upward geometry validation, a lookup grid covering every triangle, platform rectangles, and a conservative ground grid with a track strip removed. Disconnected ground components become separate NAVMs. `settings(raw)` validates options without a build manifest.

The binary schema comes from the installed `research/creature-resources/wbDefinitionsFO4.pas` (NVNM declaration around line 4359 and NAVM/NAVI around line 7212). Installed Fallout4.esm supplied the byte layout proof:

- NVNM version 15; pathing-cell CRC `0xA5E9A03C`.
- Vertices are count-prefixed XYZ floats. Triangles are 21 bytes: three uint16 vertex IDs, three int16 neighbour IDs, float clearance, one byte, uint16 flags and cover flags.
- Edge links, doors, cover, cover mappings and waypoints precede the lookup grid. The grid has a divisor, XY step, XYZ bounds and divisor-squared count-prefixed int16 triangle lists.
- Three tiny interior examples are NAVMs `00249B3E`, `00249B61`, `00249B63`: each has 3 vertices, 1 triangle and 143 bytes of NVNM. Their NVMIs are 123 bytes and carry island geometry.
- NAVI is an override of `00000FF1`, rather than an independently allocated form. This is also observed in installed `AAF_BadEnd_Animations.esp`, `ccBGSFO4115-X02.esl`, `ccFSVFO4007-Halloween.esl`, `ccOTMFO4001-Remnants.esl` and `ccSBJFO4003-Grenade.esl`.
- A supplied NAVI template is preserved byte-for-byte outside the newly inserted NVMIs, including NVPP. New standalone maps use the observed two empty count fields for NVPP.

The [current xEdit shared definitions](https://raw.githubusercontent.com/TES5Edit/TES5Edit/dev-4.1.6/Core/wbDefinitionsCommon.pas) identify triangle flag bit 11 as a search `Found` flag and bits 0-2 as external-edge links. Authored triangles use zero flags and no external edge links. No unknown flag semantics are invented.

Proof: 9 focused tests pass. The installed-data test roundtrips 150 NAVMs and 200 NVMIs byte-for-byte. Temporary-game tests stage and package a dependent plugin, retain prior NAVI entries, verify temporary NAVM grouping, and confirm that no live Data file is written.

### Integration

`surfaces(config, manifest, cell_id, center, ground_layout_result)` returns meshes only when `config['navmesh']` is enabled. The route planner can validate `settings()` before export. The stage owner allocates one stable FormID per mesh, then calls `records_for_meshes(meshes, ids, navi_template, cell.tail)`. Put returned NAVMs in the selected CELL's temporary group, and the returned NAVI override in the top-level NAVI group. Any added EDID is owned by the caller so it can match the ID ledger.

Standalone usage from FalloutAnimationPipeline:

```powershell
& C:\Python314\python.exe navmesh.py stage project.json object-manifest.json 'D:\SteamLibrary\steamapps\common\Fallout 4\Data\FAPAnimationLab.esp' FAPtraintest new-navmesh-candidate --identifier FAPNavmeshCandidate
```

The project must opt in with `"navmesh": true` or a settings object. `"ground": true` inside that object requests ground walking surfaces in addition to platforms. All measurements in the NVNM payload are game units; `inset_m`, `grid_m` and `track_half_width_m` are metres.

### Remaining validation and compatibility limits

Open and inspect a separately installed candidate in CK, finalize it, save to a new copy, and compare the NVNM/NVMI fields. Then measure NPC movement in an isolated game profile. Until that is done, both `ck_finalized` and `pathfinding_verified` remain false.

The writer does not merge NAVI/NVPP from the entire active load order. A source/base NAVI template is not a substitute for compatibility review; keep the candidate isolated. There are no automatic stairs, door links, external mesh links, cover generation or collision clearance raycasts. Raised platform islands are intentionally disconnected from the ground, so boarding pathfinding cannot be inferred from this feature.

## C2: three-cell exterior reference handoff

Implemented `exterior_line.py`. It stages a three-cell native LAND world through the existing CKWorldTools authoring code, redirected into the experiment's own output directory. Two persistent ACTI references share a generated GLOB epoch and run a compiled Papyrus controller. Each reference owns a separate half of one straight one-way route; the line resets after a five-second hold. A caller supplies a static car NIF near its local origin. Staging creates an asset package and does not install or launch anything.

The default route runs from X=512 to X=11776 at Y=2048, through exterior cells (0,0), (1,0), (2,0). The handoff is at X=6144. At 5 m/s (350 units/s), travel takes about 32.18 seconds, with the handoff at about 16.09 seconds. Both references are stored under the world's persistent CELL; their nominal start cells are 0 and 1.

This is deliberately a **static-reference, TranslateTo handoff experiment**. It does not implement a baked-NIF segmentation exporter. Reference traces record actual/expected X, game phase, real time and Is3DLoaded. The analyzer reports reference error and the residual difference around the join while keeping `rendered_nif_streaming_verified` and `passenger_carrying_verified` false.

A 0.1-second clock mismatch at 5 m/s is 0.5 metres, or 35 units. The common epoch removes deliberate clock offsets but cannot make two script VM calls atomic in a rendered frame. That overlap or gap must be measured visually.

Pure helpers also conform route points to an existing height sampler and report geometric cuttings versus support/embankment requirements. They use metre coordinates and do not invent civil-engineering tolerances.

Proof: 4 focused tests pass. They check join continuity, bounded reset timing, terrain sampling, log analysis, real Papyrus compilation, three-cell/persistent-reference staging, packaging, output containment and no Data publication.

```powershell
& C:\Python314\python.exe exterior_line.py stage C:\Path\StaticCar.nif new-exterior-experiment --identifier FAPExteriorLine
& C:\Python314\python.exe exterior_line.py analyze C:\Path\Papyrus.0.log FAPExteriorLine
```

Install only through the generated asset package, test through `test_session`, then use the console commands in `exterior-report.json`. Observe the join at X=6144, Y=2048. Stop if the visible geometry disappears or cannot resynchronize after cell detach/attach.

Important limits: three cells may all remain loaded under the default uGridsToLoad, so this experiment does not establish long-distance streaming behavior. Persistence does not prove that a model's 3D remains loaded. The test does not generate distant object LOD, passenger collision, rails, or a production service timetable. Model origin/bounds and existing material dependencies must be reviewed; the reference OBND is a conservative test bound rather than a measured NIF bound. TimeScale should remain constant during a measurement run.

## Commands verified

- `C:\Python314\python.exe -B -m unittest discover -s Tools\FalloutAnimationPipeline\tests -p test_navmesh.py -v` - 9 pass.
- `C:\Python314\python.exe -B -m unittest discover -s Tools\FalloutAnimationPipeline\tests -p test_exterior_line.py -v` - 4 pass.

No changes to shared staging/planner/exporter modules, live plugins, user INIs or load order were made by this workstream.
