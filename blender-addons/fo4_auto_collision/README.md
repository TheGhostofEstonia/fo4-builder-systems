# Fallout 4 Auto Collision 1.1

## 1. Goal

Select a mesh in Blender, check **Automatic Collision**, and generate a separate,
concave collision mesh for a Fallout 4 **static** object. The default **Reduced**
collider uses as few triangles as it can while staying within a set distance of
the visible mesh, and is rejected if it closes an opening the visible mesh has.
**Full detail** (every source triangle, the 1.0 behaviour) and **Convex pieces**
are the other two choices.

## 2. Concept

The add-on evaluates the mesh's modifiers and creates a triangulated wireframe
preview without editing the visible mesh. It exports Fallout 4 native
`bhkNPCollisionObject` / `bhkPhysicsSystem` compressed-mesh physics through PyNifly.
No AI service, API key, external collision executable, or paid software is needed.

This version supports one selected static mesh per NIF, including disconnected
parts inside that mesh. It does not generate moving/animated collision or collision
for characters, armor, ragdolls, doors that animate, or movable clutter. Those need
different physics shapes and body setup. It does not generate navigation meshes.

## 3. Install and use

1. In Blender, open **Edit > Preferences > Add-ons > menu > Install from Disk**.
   Choose `dist/fo4_auto_collision-1.2.0.zip`, then enable **Fallout 4 Auto Collision**.
2. Export requires an enabled **PyNifly with native Fallout 4 physics**.
   The customized 28.0.0 installation needs the three narrowly scoped native
   physics fixes included as source under `dependency-fixes`. Its DLL and all
   unrelated customizations are preserved. The companion manifest records exact
   original hashes; do not overwrite a different customized build. These fixes
   write the body index and native material relocation/key at their owning
   serializers. The add-on validates the finished file before atomic commit;
   no collision bytes are repaired after export or after native-build enqueue.
3. Select your original mesh in **Object Mode**. Open **Object Properties >
   Fallout 4 Auto Collision** and check **Automatic Collision**.
4. Keep **Collider = Reduced**, **Max Deviation = 2** and **Planar Cleanup = 0**
   initially. The status lines report the triangle count against your budget and
   what the opening check found. The green wireframe shows the collision, follows
   the original object's transforms, is excluded from renders, and cannot
   intercept selection of the original mesh.
5. After mesh/modifier edits or changing the collision settings, click **Rebuild
   Collision**. Generation happens when checked; it does not continuously watch
   edits. Export automatically rebuilds from the current evaluated mesh.
6. Use **Export Fallout 4 NIF in this panel**. This export path creates the correct
   root attachment, sets Havok BSX flags and static layer 1, and reads the file back
   before accepting it. Directly exporting the visible mesh through another menu
   bypasses this setup and its checks.
7. **Also Export as LOD** (1.2): choose LOD1 (250 m), LOD2 (500 m), LOD3 (1 km),
   LOD4 (2.5 km) or LOD5 (always drawn) before exporting into the game's
   `Data\Meshes` folder. The original mesh is then listed in
   `Tools\CKWorldTools\lod-assets.json`; `lod_from_plugin.py instances` turns the
   placed references of that mesh into the Safe Haven object LOD build. "No LOD"
   removes an earlier listing on the next export.
8. Uncheck **Automatic Collision** to remove the generated collider. Your original
   mesh, materials, and transforms remain available.

The included `test-output/collision-demo.blend` demonstrates a doorway. Enable the
add-on before opening it. `test-output/collision-demo.nif` is its exported NIF.
These are collision fixtures, not finished textured game assets.

Blender coordinates are treated as NIF units. The add-on does not guess a meter to
Fallout-unit conversion: model at your existing Fallout export scale, or import a
known-size Fallout reference through PyNifly. The export bakes world placement,
rotation, and scale into temporary geometry. Put an asset at the intended local
origin before export if you do not want its scene offset baked into the asset.

## 4. Settings and automation

- **Collider: Reduced** (default). Tries decimation ratios on the cleaned source
  (binary search, eight candidates) and keeps the one with the fewest triangles
  that passes two checks. Each candidate is shrink-wrapped back onto the source
  surface first.
  - *Deviation:* sampled two-sided distance between collider and source, at most
    **Max Deviation** NIF units (about 1.4 cm per unit at 70 units per meter).
  - *Openings:* 3 × 40 × 40 axis-aligned rays across the bounding box. A ray that
    passes through the source cleanly, together with four neighbours offset by
    Max Deviation, must also pass through the collider; a ray whose five copies
    all hit the source must hit the collider (no leaks through walls). Rays
    grazing an edge are not judged, and openings that only run diagonally are
    not probed.
  - *Voxel Proxy for Closed Meshes:* for watertight sources, a voxel remesh
    (voxel size = Max Deviation, at most 200 voxels along the diagonal) is
    searched as well, and the smaller passing result wins. Open shells such as a
    building or vehicle body skip it automatically.
  - Full detail always passes both checks, so Reduced never returns something
    worse than the source; at worst it returns the full mesh.
- **Collider: Full detail.** Retains the evaluated triangles, apart from removal
  of unusable zero-area faces.
- **Collider: Convex pieces.** Convex decomposition, with every piece merged into
  one compressed mesh. PyNifly 29.1 cannot write a compound shape and a static
  physics system takes one body, so separate convex bodies are not an option.
  The backend is chosen automatically: **CoACD** if the `coacd` module is
  importable in Blender's Python, then **V-HACD** (`vhacdx`), then a built-in
  splitter (hull each connected part, then halve the worst piece along its
  longest axis until it is within Max Deviation or **Max Pieces** is reached).
  CoACD and V-HACD pieces are limited to 32 vertices. Convex pieces fill
  concave gaps by design, so the opening check reports instead of rejecting,
  and the deviation is measured one way (source to collider), because
  overlapping pieces leave internal faces.
- **Triangle Budget:** default 4,000. Reported after every rebuild as a
  percentage; exceeding it adds OVER BUDGET to the status and still builds. The
  full report is stored as JSON in the object's `f4ac.report` property. The
  default is a starting point, not a measured Fallout 4 figure.
- **Planar Cleanup:** optional dissolution of nearly coplanar interior edges.
  Boundary loops are preserved, but use zero for strict geometric preservation.
- **Triangle Limit:** defaults to 50,000. A larger result is refused instead of
  silently degrading it. This is a hard guardrail; the budget above is the soft
  target.
- Existing foreign collision links are refused. Rebuild only replaces objects
  whose stored owner pointer identifies the selected mesh. A failed generation
  leaves the previous generated collider available.
- Linked assets, skinned meshes, shape keys, animated objects/parents, Blender
  rigid bodies, zero-scale transforms, and unrealized instances are refused.
- When duplicating a source mesh, disable the copied checkbox and explicitly
  remove its copied `pynCollisionTarget` custom property before generating its own
  collision. This prevents overwriting the original object's collision.

For an automated Blender tool, the same public entry points are:

```python
import bpy
import fo4_auto_collision

mesh = bpy.context.object   # selected mesh, Object Mode
mesh.f4ac.mode = 'REDUCED' # or 'FULL', 'CONVEX'
mesh.f4ac.enabled = True   # generate now
fo4_auto_collision.rebuild(mesh, bpy.context)  # refresh after edits
fo4_auto_collision.export_nif(mesh, bpy.context, r"C:\MyMod\MyMesh.nif")
```

`export_nif(mesh, context, path, visible=other_object)` exports `other_object` as the
visible mesh while still building collision from `mesh`. Verdant Wrap uses this to
export its baked game copy with collision from the original surface only.

The output directory must already exist. The function exports one mesh, validates
the saved geometry/body ID/static layer/Havok flag, then replaces the destination.
Failed validation preserves an existing destination. Temporary export copies are
removed and the original selection is restored.

## 5. Verification result

### 8 November 2026 update

- Reduced-collider search samples the full collider once per build, not once per
  candidate. It stops measuring a candidate as soon as the candidate exceeds Max
  Deviation. The chosen collider and its reported deviation are unchanged:
  all 14 reductions in `tests/blender_smoke.py` gave identical results.
- `Test.ps1` runs on Windows PowerShell 5.1 as well as PowerShell 7. Blender's
  stderr is merged into the UTF-8 log and no longer aborts the run; only
  Blender's exit code decides pass or fail. `Build.ps1` removes its temporary
  `dist\stage-*` folder. Older stage folders from previous builds can be deleted
  by hand.

### Version 1.1

The 1.0 suite was extended to 48 checks (bpy 5.2.2 module with PyNifly 29.1.0 on
Linux; the Windows Blender run is pending). New checks: Reduced is the default and
keeps every probed opening; the triangle budget warns without blocking; a
2,048-triangle torus reduces to 588 triangles at a measured 1.79-unit deviation
with its centre open and tube solid; the built-in splitter makes 24 convex pieces
that leave the centre open and export as one compressed-mesh body; a thin hollow
box with a doorway (1,144 triangles, open shell) reduces to 18 triangles with the
doorway open and the back wall solid. Every exported NIF is read back and
validated as before.

Comparison on two fixtures (Max Deviation 2, 24 pieces; container timings):

| Fixture | Reduced | CoACD | V-HACD | Built-in |
|---|---|---|---|---|
| Noisy rock, 20,480 tris | 762 tris, 1.97 dev, 9.9 s | 1,440 tris, 7.4 gap, 37.6 s | 1,436 tris, 11.8 gap, 5.5 s | 8,332 tris, 13.5 gap, 1.4 s |
| Torus, 2,048 tris | 588 tris, 1.79 dev, 4.1 s | 720 tris, 5.2 gap, 4.3 s | 1,228 tris, 11.1 gap, 2.4 s | 1,882 tris, 11.2 gap, 0.2 s |

Reduced gave the fewest triangles and the closest fit on both. Convex pieces are
useful when the convex shape itself is wanted (rounded, gap-filling collision
for clutter-like statics), not as a triangle saving.

### Version 1.0

Tested locally with **Blender 5.2.2 LTS** and an isolated official **PyNifly 29.1.0**.
The test report records the individual checks, including checkbox on/off, doorway
ray tests on generated and decoded exported physics, mirrored/parented transforms,
source preservation, save/reload, simplification, and export of a 2,048-triangle
concave mesh with more than 255 vertices. The transformed fixture's largest measured
vertex error after Havok compression was about 0.104 NIF units (tolerance 0.25).

The exported physics is read back using PyNifly's native parser. This establishes
file structure and the tested geometry behavior. **Fallout 4 runtime collision has
not been tested.** The add-on does not create an ESP, place a reference, or modify
the game's Data directory. Compatibility on other Blender/PyNifly versions is not
currently verified.

To use CoACD or V-HACD, install the module into Blender's own Python (Blender
5.2 uses Python 3.13; both projects publish Windows wheels for it, MIT licensed):

```powershell
& "C:\Program Files (x86)\Steam\steamapps\common\Blender\5.2\python\bin\python.exe" -m pip install --target "$env:APPDATA\Blender Foundation\Blender\5.2\scripts\modules" coacd
```

Without either, Convex mode uses the built-in splitter.

Re-run and package from PowerShell:

```powershell
./Test.ps1
./Build.ps1
```

The tests run in a separate background Blender process with factory startup and
do not save user preferences or modify the running Blender session.

## 6. Next step: validate the target asset in Fallout 4

Export the intended static mesh using the panel button, place its NIF under your
mod's `Meshes` folder, assign it to a new static record in the Creation Kit, and
place a test reference. In game, verify player and NPC movement, doorway clearance,
standing on surfaces, projectile impacts, and collision alignment. This is a
required asset-specific validation step before calling it in-game verified.

## Sources and dependencies

- [PyNifly official project](https://github.com/BadDogSkyrim/PyNifly)
- [Official release 29.1.0](https://github.com/BadDogSkyrim/PyNifly/releases/tag/V29.1.0)
- [Official FO4 collision documentation](https://github.com/BadDogSkyrim/PyNifly/wiki/FO4-Collisions)
- [Version-pinned collision implementation](https://github.com/BadDogSkyrim/PyNifly/blob/V29.1.0/io_scene_nifly/nif/collision.py)

PyNifly is a separate third-party add-on, under its own bundled license. Its source
and DLLs are not included in the Auto Collision installation ZIP. The `reference`
folder contains downloaded reference/test material rather than our add-on code.

## Automatic precombine / PreVis handoff

The Object Properties panel includes a per-scene **Build Project** path. Assign
an owning `native_previs_export` recipe from CK World Tools. Each checked export
then hands its final NIF to that game's native-build queue, after existing LOD
registration. A separate LOD listing failure warns but does not skip this handoff.

The recipe owns the source root, plugin and exact placed CELL/REFR mapping. An
unassigned project reports pending; a mesh without a matching placement reports
unplaced. A NIF file alone cannot determine cell visibility. Queue failure warns
without cancelling an already committed, valid NIF export. Queued status is not
proof of generated or runtime-accepted PreVis; native worker execution and
closed-game publication retain their own receipts and validation.

`dependency-fixes` retains the three patched PyNifly source files, their exact
before/after hash manifest, unified diff and GPL license. Apply only to the
matching customized28 owners, keeping their originals for rollback. No PyNifly
native DLL or unrelated source file is replaced. Native CK acceptance and runtime
appearance are recorded separately from artifact readback tests.
