# Verdant Wrap 1.2

## 1. Goal

Automatically wrap a selected Blender mesh with leafy vines, generate roots and
branches, and add moss and dirt to its surface. Each effect is separate and removable; the original mesh,
materials, modifier stack, and transforms are preserved.

## 2. Concept

Vines trace helical paths projected onto the evaluated object surface. They become
tapered tube meshes, with individually varied, closed leaf meshes along the stems.
Large surface jumps split the vine into separate paths instead of drawing a long
stem across an empty gap. A nearest-surface fallback supports flat/open meshes.

Moss and dirt are slightly offset copies of the evaluated surface. Their procedural
materials use noise patches, surface orientation, height, and fine bump detail.
Moss can favor upward faces; dirt can favor lower areas. They do not overwrite the
original materials. Use **Material Preview** or **Rendered** view to see the patch
masks; ordinary Solid view does not evaluate these materials.

This is a procedural authoring tool, not a biological growth simulation. It follows
the exterior surface and does not promise a vine in every recess of arbitrary
geometry. Inspect thin surfaces, very sharp corners, disconnected parts, and small
openings. Increase Path Samples, change Wrap Axis, or use separate objects where
appropriate. Surface-intersection avoidance for all leaf tips is not guaranteed.

## 3. Install and use

1. In Blender open **Edit > Preferences > Add-ons > menu > Install from Disk**.
   Install `dist/verdant_wrap-1.2.0.zip` and enable **Verdant Wrap - Vines, Moss and Dirt**.
   There are no third-party dependencies or AI/API services.
2. Select the original mesh in **Object Mode**. Open **Object Properties > Verdant Wrap**.
3. Check **Automatic Overgrowth**. Vines, leaves, moss, and dirt are generated immediately.
4. Use the **Vines / Leaves / Moss / Dirt** toggles to include only the desired layers.
   Layer toggles rebuild immediately. Other settings take effect on **Rebuild Overgrowth**.
   Enable the new **Roots** and **Branches** toggles separately; both default off.
5. Adjust the settings and click **Rebuild Overgrowth**. Rebuild after mesh edits or
   modifier/deformation changes; the add-on does not continuously watch edits.
6. Uncheck **Automatic Overgrowth** to remove only the layers owned by this object.

### Roots and branches

Enable **Roots** and/or **Branches** on the original object, then open
**Generation Settings** to adjust their controls:

- **Roots** start on lower surface regions, crawl downward, and spread outward near
  the base. Control count, length, radius, forks, outward spread, and ground height.
  The ground plane is the object's minimum **world Z**, plus Ground Height Offset
  multiplied by its longest dimension. It is a virtual plane, not a detected
  terrain/ground mesh. Adjust the offset for your scene's ground height.
- **Branches** emerge from upper regions, grow outward/upward, and split into
  secondary limbs. Control count, length, radius, forks, and upward growth.
  Branch paths stop when they encounter the source mesh.
- **Leaves on Branches** uses the main **Leaves** toggle, shared leaf size/spacing,
  and the Leaves material. Branches can grow leaves even when Vines is disabled.
  Turn off Leaves on Branches and rebuild for bare branches.
- **Samples per Woody Path**, **Woody Tube Sides**, and **Growth Variation** control
  resolution and variation for both new layers. Random Seed makes the result
  repeatable. Length and radius values are fractions of the object's longest
  evaluated world dimension. Counts describe starting stems; forks add more paths.

Roots and branches are capped, tapered mesh tubes with cylindrical UVs. Forks are
overlapping tube components rather than a welded/smoothly blended branch junction.
Source obstruction can shorten a path, so requested counts and lengths are targets.
Inspect intersections on complex meshes; roots are decorative geometry rather than
a terrain collision or botanical simulation. They follow source object transforms,
and require a rebuild after source geometry/deformation changes.

### Live materials and textures

Expand **Verdant Wrap > Live Materials and Textures** in Object Properties. There
are separate boxes for **Leaves**, **Vines**, and **Moss**, plus **Roots** and
**Branches** when enabled (or when an override is already selected):

- Drag a loaded **Material datablock** from the Outliner/material controls into its
  **Material** slot, or choose it from the picker.
- Drag a loaded **Image datablock** into **Base Color Image**, or use the folder
  button to load a texture image from disk. Raw files use the file picker; these
  native drop slots accept Blender datablocks. Image choices also have Texture Scale.
- The material changes immediately on existing generated meshes. No geometry
  rebuild is needed. Switch the viewport to **Material Preview** or **Rendered**
  mode to see the result.
- Choose a material alone to use its shader network. Adding an image overrides its
  base color/alpha on a private copy. With no chosen material, the image overrides
  the default shader. Image overrides require a top-level Principled BSDF; custom
  materials built entirely from groups/other shaders work as material-only choices.
- Moss keeps Verdant's coverage/directional mask around the selected material.
  Material and image source datablocks are never edited. Clear the image to return
  to the selected material; use the reset arrow to restore the procedural default.
- Choices survive rebuilds, toggling layers, and saving/reopening the .blend file.
  Geometry controls are now under the collapsible **Generation Settings** panel.

Generated leaves have a separate UV layout per blade; stems have cylindrical UVs.
Weathering copies the evaluated source UVs when present. A moss image on a source
without UVs uses box projection with Generated coordinates. An arbitrary selected
material uses its own texture-coordinate nodes, so UV-dependent custom moss
materials need UVs on the source. Image overrides here are base color textures;
configure normal/roughness maps inside your custom material.

For an existing 1.0 scene, click **Rebuild Overgrowth** once after upgrading to add
the leaf/stem UVs before assigning UV-based textures. Install 1.2 over the same
add-on folder and restart Blender after replacing the files. Version 1.0 and 1.1
backups are retained in `backups`, and previous ZIPs are retained in `dist`.

The generated objects are parented to the source, so ordinary object transforms
move them together. Their surface geometry is a snapshot; an armature, shape key,
animated modifier, or later edit requires rebuilding at the desired frame.

The input must be a mesh with usable faces. Convert text, curves, or other geometry
types to Mesh first; cameras, lights, and Empty objects have no paintable surface.
Realize Geometry Nodes instances before generation. Linked/library assets must be
made local first. Generation refuses zero-scale objects and evaluated inputs above
200,000 vertices or faces, with the previous generated result preserved.

## 4. Controls and automation

| Control | Effect |
| --- | --- |
| Random Seed | Repeatable variation in paths, leaves, and weathering patches |
| Vine Count | Number of wrapping starts; gaps can produce multiple segments |
| Wrap Turns | Number of revolutions around the selected axis |
| Wrap Axis | World X, Y, Z, or longest evaluated world dimension |
| Stem Radius | Stem thickness as a fraction of the object's longest dimension |
| Path Samples | Surface-following resolution; increase for detailed/sharp geometry |
| Stem Sides | Tube polygon resolution |
| Leaf Size / Spacing | Leaf length and spacing, as fractions of object size |
| Roots / Branches | Enable independent woody growth layers |
| Root / Branch Count, Length, Radius, Forks | Starting stems, target size, thickness and secondary limbs |
| Ground Height Offset | Root spreading plane offset from the object's minimum world Z |
| Leaves on Branches | Share leaf settings and material with the vines |
| Moss / Dirt Coverage | Noise-mask coverage; zero omits the corresponding layer |
| Moss Upward Bias | Preference for upward-facing surfaces |
| Dirt Lower Bias | Preference for lower areas of the object |
| Patch Frequency | Higher values create smaller weathering patches |
| Surface Offset | Weathering shell separation; increase to address surface flicker |

Disable a directional bias for more uniform weathering. Set coverage to 100% and
bias to zero for a complete surface coating. At lower coverage, patch distributions
are organic noise thresholds rather than an exact percentage of surface area.

Generated objects normally ignore selection clicks so the original remains easy to
select. **Select Generated Meshes** unlocks and selects them for inspection, editing,
or export preparation. Return to the source to change settings. Rebuilding replaces
generated objects, including any manual edits made to them. Duplicate a generated
object and clear its `verdant_source` custom pointer to keep a manually edited copy
independent of future rebuilds. You can also disable/uninstall the add-on to retain
the currently saved geometry and materials without generation controls.

Automated Blender tools can call:

```python
import bpy
import verdant_wrap

obj = bpy.context.object
obj.verdant.vine_count = 8
obj.verdant.seed = 42
obj.verdant.enabled = True  # builds immediately
obj.verdant.moss_coverage = 0.6
verdant_wrap.rebuild(obj, bpy.context)  # apply changed numeric settings
# obj.verdant.enabled = False  # remove generated layers
```

All generation runs locally. Geometry has a maximum of 20,000 individual leaves
per build. Use moderate counts for large scenes; high counts can pause Blender
while generation runs. Normals should face outward for the intended moss bias and
surface offset. Input UVs and materials are preserved. Leaf and stem UVs repeat for
texturing; they are not a unique, non-overlapping baking atlas.

## 5. Verification and example

Tested in a separate **Blender 5.2.2 LTS** background process. See
`test-output/test-report.json` for the exact check count and checks, covering all
four layers, deterministic seeds, surface distance, closed leaf topology, source
preservation, material cleanup, independent duplication, negative/non-uniform
transforms, save/reload, plane and torus fixtures, and coexistence with the earlier
Auto Collision add-on.

- `test-output/verdant-demo.blend`: editable stone doorway example, including camera/lights.
- `test-output/verdant-preview.png`: actual Blender render of the generated example.
- `test-output/roots-branches-demo.blend`: all six layers on the stone doorway.
- `test-output/roots-branches-detail.blend`: uncluttered woody growth on a stone cylinder.
- `test-output/roots-branches-preview.png`: actual Blender render of the woody detail scene.
- `test-blender.log`: execution log in this project's root.

The add-on ZIP is also checked independently for registration and generation without
third-party modules. The source mesh and user preferences/startup file are not
modified by the tests. The running Blender session is not controlled by the tests.

Version 1.1 adds `test-output/material-report.json` for the live material/image,
UV, cleanup, reset, and persistence checks. A separate disposable GUI session was
used to review the panel and verify picker assignment plus Blender's native
material/image drop-name operators. Automated mouse-drag gestures did not confirm
assignment, so a complete native drag gesture is not claimed as verified; see
`test-output/ui-report.json`. The controls use Blender's standard RNA ID pointer
fields and its [native drop-name handler](https://github.com/blender/blender/blob/main/source/blender/editors/interface/interface_dropboxes.cc).

Version 1.2 adds `test-output/woody-report.json` for the root/branch generation,
forking, taper, closed topology, UVs, live materials/images, independent toggles,
save/reload, mirrored transforms, and combined six-layer example. The older UI drag
report remains evidence from version 1.1; a new drag gesture test is not claimed.

Run `./Test.ps1` to repeat the tests and render, and `./Build.ps1` to package the add-on.

## 6. Next step for Fallout 4

This add-on creates Blender assets. It does not export a NIF, bake textures, create
BGSM/BGEM materials, generate collision, or create an ESP. **The moss/dirt noise and
transparent shader networks do not transfer directly into Fallout 4.**

For game use, create a baking UV atlas as needed and bake the desired source-plus-weathering surface
appearance into texture maps, then create the corresponding Fallout materials.
Vines and leaves are real meshes, but also need an appropriate UV/material setup,
polygon budget, and NIF export. For thin surface layers, favor baking into the base
object's textures over exporting overlapping shells. Validate the exported asset in
the Creation Kit and Fallout 4. No in-game export or runtime verification is claimed.

The earlier Auto Collision add-on can remain installed; each add-on manages only
its own generated objects. Avoid including decorative leaves in collision unless
the specific gameplay requires it.
