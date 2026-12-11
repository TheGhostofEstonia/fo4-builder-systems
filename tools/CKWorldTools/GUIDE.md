# CK World Tools

**Lighting Lab:** open `Launch Lighting Lab.cmd` or choose **Lighting Lab** in
the standalone terrain editor. It audits saved cell lighting and material
dependencies, stages an isolated comparison room, and records comparable frame
captures. See [the Lighting Lab guide](lighting_lab/README.md) for launch commands,
renderer settings, validation boundaries and rollback receipts.

Start **CKWorldTools.exe** in the Fallout 4 folder to launch Creation Kit with the extension. If CK is already open, the launcher attaches the bridge to that session. Use **CK WORLD TOOLS** in the CK menu. The standalone terrain editor is also available through `Launch CK World Tools.cmd` and Animation Studio's CK World Tools tab.

The installed Fallout CKPE library predates API plugin loading, so the launcher is needed on this installation. It loads only the local bridge into the CreationKit.exe beside it. The bridge checks that the host is CreationKit.exe and installs its controls on the editor's UI thread. It also exposes the CKPE API for future compatible CKPE builds. Neither CKPE nor CreationKit.exe is replaced.

## Scale extent

The installed CKPE bridge expands the native reference scale clamp from **0.01–10 to 0.01–100**. Enter the absolute scale in the reference's 3D Data page; 100 means 100 times the original size. The minimum remains 0.01 (one hundredth). The clamp is found by its instruction pattern (version 1.3), not by a fixed address or an executable hash. Any Creation Kit 1.11.x build is accepted if the pattern occurs exactly once in its executable sections together with the minimum-of-one load just before it. No match, or more than one, leaves the native limits in place and writes a log line; nothing is patched on a guess. The log reports the RVA that was patched. `install.py` runs the same scan on the executable file before installing and prints the result. The executable on disk is unchanged. Quit CK and remove `CKPEPlugins/CKWorldTools.dll` to remove the extension.

## New worldspace

1. Open **CK WORLD TOOLS → New Worldspace**. Choose `heightmap` or `mesh` in **Terrain system**. The native World Spaces window's right-click **New** also offers a terrain choice; Native continues into the usual CK dialog, Mesh opens this editor.
2. Set a unique ID using letters, digits and underscores. Choose **worldspace** output.
3. For **heightmap**, browse a PNG or little-endian RAW16 image, set its height range in meters and native cell count. Blank input generates flat LAND. RAW16 needs width and height. Native cells are 4096 game units with 33×33 height samples; heights quantize to 8 game units. Steep discontinuities exceeding the native format are rejected.
4. For **mesh**, choose a grid, heightmap or imported `.blend`, `.fbx`, `.obj` base. Width, depth, thickness and section size use meters. Imported mesh units per meter is explicit. Default output is 70 game units per meter; there is no hidden 75× multiplication.
5. On **Shapes, paint & materials**, add volume, tunnel, noise or paint presets and edit the small JSON recipe. Operations apply in order. Volume operations support ADD, SUBTRACT and INTERSECT with BOX, SPHERE and CYLINDER shapes. Materials reference existing game-relative BGSM files.
6. **Build & stage** saves the project, runs Blender if needed, validates collision and writes a plugin into the project staging directory. Read build errors in the displayed `blender.log` path. The game Data directory is updated only by **Publish**.
7. Close CK and Fallout 4, then **Publish to Data**. Reopen CK, load the new ESP, select the worldspace and inspect its cells. The editor displays the `cow` preview command for the game console.

The native landscape choice produces actual LAND records. The mesh choice sets the native No Landscape flag and uses ordinary STAT/REFR records with section NIFs. Save the project when changing terrain mode; rebuild and publish before reloading the ESP. A mesh world has no background heightfield beneath it.

Included examples: `CKWHeightDemo.esp` (native hills), `CKWMeshDemo.esp` (mesh ground, tunnel and overhang), and `CKWBlendDemo.esp` (STAT palette with boundaries conformed to the heightmap demo). The first two have game console preview commands `cow CKWHeightDemo 0 0` and `cow CKWMeshDemo 0 0`. Generated collision readback is tested; in-game navigation/contact is a separate check.

## Landscape textures, colours and normals

Heightmap worlds can carry landscape texture layers and vertex colours. Add them to the `landscape` block of the project JSON (paths are relative to the project file):

```json
"landscape": {
  "heightmap": "hills.png",
  "textures": {
    "base": "0x00021336",
    "layers": [
      {"texture": "0x000AB123", "mask": "grass_mask.png"},
      {"texture": "0x000AB456", "mask": "rock_mask.png"}
    ]
  },
  "vertex_colors": "tint.png"
}
```

- `base` is drawn under everything (BTXT in all four quadrants). The older `texture_form_id` key is still read when `textures.base` is absent.
- Each layer is an LTEX form ID from Fallout4.esm and a grayscale mask covering the same area as the heightmap; white is full opacity. Layers are drawn in list order. Every form ID is checked against the LTEX group of Fallout4.esm before building.
- Each cell quadrant (17×17 samples) gets an ATXT/VTXT pair for every layer with any opacity there. Samples with opacity below 1/255 are left out. More than 8 layers in one quadrant is refused; 8 is the most Fallout4.esm itself uses.
- `vertex_colors` is an RGB (or grayscale) PNG written to VCLR, 33×33 per cell. Without it VCLR stays white.

Normals are now computed with centred differences over a 35×35 window (the cell plus one sample from each neighbour, sampled from the same heightmap), so neighbouring cells write identical normals on their shared edge. Earlier builds used one-sided differences at the edge, which produced a lighting line along cell borders. Cells on the outer edge of the generated area sample the clamped image border.

Not yet verified in CK or in game: the VTXT row/column orientation (written as row × 17 + column with row 0 at the south edge, matching the height rows), and how the CK displays imported layers in its landscape editor.

## Blend meshes into an existing landscape

Choose **mesh** and **palette** output. Set the mesh origin to the intended X/Y/Z location in game units. Enable **Conform mesh boundary to existing LAND**, choose the master/plugin that defines the worldspace and its editor ID, and set the blend width. Build captures the rectangular terrain footprint from native LAND into a 16-bit heightmap and adds a boundary modifier.

Publish the palette, reopen CK and load its ESP. Find the generated STATs by the project ID. Drag the sections into the existing worldspace, then set their exact positions from the staging directory's `placements.json`, with rotation 0,0,0 and scale 1. The palette deliberately contains no edits to the existing worldspace. Landscape capture reads LAND in the selected defining file; it does not resolve a full mod load order or landscape overrides from other plugins.

Boundary conformance affects the original upward-facing outer surface near the rectangular footprint. It preserves internal tunnels. For irregular imported silhouettes, capture or supply a suitable target heightmap and preprocess the footprint in Blender. Matching heights alone does not guarantee matching normals, materials or an invisible visual seam.

## Editing and rebuilding

**Open Blender source** opens the retained `Terrain.blend`, including the editable Boolean/noise/boundary modifiers and paint attributes. Recipe rebuilds start from the recipe's base: to reuse manual sculpt changes, save a separate Blender source and select it as an imported mesh base. Do not select a generated build as its own output.

Projects live in `Tools/CKWorldTools/projects/<ID>`. Builds and staging folders are unique and retain diagnostics. Publishing records backups and hashes under `install-history`; edited or unowned target assets are refused. Plugin lists are updated to enable the published ESP. Do not publish over a plugin modified in CK without first preserving that edited version and using a separate project ID.

## Boundaries

This is a Fallout mesh-authoring workflow inspired by Mesh Terrain. It does not add Unreal's rendering engine, Nanite, RVT, automatic navmesh, terrain LOD or a new native CK sculpt brush. Mesh terrain is edited in Blender and returned to CK as sections. Paint exports weight channels, face material slots and vertex colors; runtime appearance depends on the BGSM. Navigation and in-game contact quality require separate validation. Large reference scales can also expose asset-specific collision, culling and navmesh limitations.

## Verification on this installation

Twelve Python tests and the native scale guard test passed. Blender tests decoded the exported collision and verified an open tunnel, solid neighboring terrain, overhang collision, shared heightmap orientation, boundary conformance and preserved source modifiers. Fresh builds matched all three installed example plugins and their meshes byte for byte. CK loaded the heightmap and mesh examples together; the extension's native menu and successful scale patch were observed.

The native World Spaces right-click New chooser and saving/reopening a reference at scale 100 remain unverified. Desktop automation stopped reliably applying mouse/key input after plugin loading, including after reconnecting. Those checks are explicitly false in `verification.json`. The standalone editor's terrain selection, build and staging workflow were tested. There has been no in-game collision/navmesh verification for these new examples.

## Command line

The version 2 performance changes and remaining accessibility hang are documented in [the freeze report](diagnostics/FREEZE_REPORT.md). Window discovery is event-driven, and duplicate CKPE log output is disabled. The original dark theme is preserved. A fresh session reproduced the main stall with codex-computer-use.exe as the only connected accessibility client, before any plugin loaded. The launcher now correctly recognizes CKPE floating workspace panes; its regression test passes. The main accessibility issue remains unresolved. For a manual comparison without reconnecting automation, run `powershell -File Tools\CKWorldTools\diagnose.ps1 -Seconds 90`, close Codex temporarily and try ordinary CK input. The sampler continues recording without sending editor input or saving documents.

Run `C:\Python314\python.exe Tools\CKWorldTools\project.py <project.json>` from the game folder to build and stage. Add `--publish` to install after a successful build with CK/game closed. `native/build.ps1` rebuilds the standalone CKPE bridge and runs its scale-guard test. `install.py` installs the compiled bridge with a backup receipt. The bridge does not require or redistribute the upstream CKPE source/resources under `native/vendor`.


Worldspace record correction (27 October): newly staged worlds now mark their world-level CELL Persistent and validate it before publishing. Old demo corrections are prepared in `diagnostics/persistent-cell-fix.json`; close CK before publishing their plans. A fresh-load dropdown test is still required to determine whether this resolves the reported stutter. The source regression suite now has fifteen passing tests.


The corrected demos did not resolve the reported severe stutter. For the next isolated comparison, run `Test CK without desktop automation.cmd`, fully quit Codex, and follow its two manual phases before reopening Codex. It starts CK without World Tools, then attaches World Tools to the same session. Results are retained under `diagnostics/isolated-*`. Its response-only monitor does not suspend CK or query accessibility elements. Earlier periodic stack-based timing captures may include unmeasured observer pauses and are not clean performance benchmarks.


Verified smooth workflow (27 October, afternoon): the user tested the corrected worldspaces with World Tools loaded and Codex open while the desktop computer-use helper was stopped. Keep CK UI interaction manual and use file/CLI pipeline tools; avoid starting the desktop helper for CK until this accessibility compatibility problem is resolved. No Windows accessibility setting was disabled. See `diagnostics/isolation-conclusion.json` and the freeze report for evidence. Earlier unresolved entries describe prior experiments; the underlying external compatibility defect remains unpatched, while this operating configuration is verified smooth.

Version 1.3 (29 October): pattern-scanned scale clamp for any 1.11.x Creation Kit, seamless border normals, landscape texture layers and vertex colours. Seven new LAND tests pass (seam normals, flat normals, quadrant layers with shared edges, layer limit, vertex colour order, RGB sampling, LTEX scan), and a two-cell build with a real LTEX layer and colour image was checked against Fallout4.esm. The native scale test covers the pattern scan, ambiguity refusal, opcode changes and an already patched site. The rebuilt bridge DLL has not yet been loaded in CK.

## Creature authoring

**CK WORLD TOOLS > Creature Studio...** opens the saved creature project editor. Blender's **Fallout > Creature authoring** panel exports a saved copy of the selected rig, skin and Actions. Creature Studio creates independent records, typed AI/data attachments and packages; **Update assets only** preserves native CK edits. **Create skeleton/ragdoll settings from exported rig** enables new native skeletons, capsule ragdolls, joints, controllers and mappings. Retained graphs require their semantic bone ordering; wholly different hierarchies use separately authored behavior graphs. See [the creature workflow](../FalloutAnimationPipeline/PRODUCTION_TOOLS.md#new-creature-authoring) and [native rig guide](../FalloutAnimationPipeline/NATIVE_RIGS.md). Rat Lab's installed files and verification evidence are recorded in `../FalloutAnimationPipeline/rat-lab-delivery.json`.

## Body types (Body Studio)

`CK WORLD TOOLS > Body Studio...` opens Body Studio. In an Actor dialog, the `Body...` button beside Cancel opens it for that actor (by Editor ID); `Clothing...` opens its Clothing tab. If Body Studio is already open, the request goes to the open window.

- **Bodies**: create female (CBBE) or male (BodyTalk) bodies with the LooksMenu sliders from `Data\F4SE\Plugins\F4EE\Sliders\*\sliders.json`, grouped by BodySlide's slider categories. Import a BodySlide preset (percent / 100) or an existing BodyGen body (for example Silhouette's) as a starting point.
- **Preview**: your BodySlide-built `FemaleBody.nif`/`MaleBody.nif` with the LooksMenu morphs from its `.tri` applied, front and side. Creation Kit's own preview does not show LooksMenu sliders.
- **Characters**: NPCs come from the saved plugins (base game, DLC, Creation Club, active plugins.txt entries and CK's active file). Save a new actor in CK, then press Rescan. A body is given only to an NPC of the same sex; the Player can have one female and one male body.
- **Save** writes LooksMenu BodyGen files `Data\F4SE\Plugins\F4EE\BodyGen\Loose\zzBodyStudio_templates.ini` and `zzBodyStudio_morphs.ini`. Loose files are read alphabetically and a later line for the same NPC wins, so these override generated bodies such as Silhouette's. Body names that another BodyGen file already uses are refused. LooksMenu applies a body when the NPC first loads in a game.
- Tests: `python -m unittest tests.test_body_studio`; the native button is covered by `native\test_bridge.cpp`.

## Clothing (Clothing Studio)

`CK WORLD TOOLS > Clothing Studio...`, or the `Clothing...` button of an Actor dialog, opens the Clothing tab of Body Studio. It turns one clothing mesh into a working, body-aware outfit item without editing records by hand.

- **Add mesh...**: pick a Fallout 4 NIF and the body (female or male) it is for. It is fitted to your BodySlide-built body:
  - an unskinned mesh gets the body's bones and skin weights from the nearest body vertices; a mesh modelled with the feet at 0 (game space) is moved into the body's skin space;
  - a skinned mesh keeps its skin, segments and shader;
  - every shape gets the body's LooksMenu morphs (nearest body vertices, inverse-distance blended). A mesh that already has a BodySlide `BODYTRI` tri keeps those morphs, and body morphs missing from it are added.
- **Item kind** (the four choices under the item) sets the biped slots, following vanilla clothing: *Clothing* uses the [U] slots it covers (36-40), so the body shows under it and armor fits over it; *Full outfit* is item 33+41-45 / addon 33+36-40 (the mesh must bring its own skin); *Hat* is 30+46 / 30; *Custom* takes any slots 30-61. The kind is suggested from what the mesh covers.
- **Put item on** dresses the selected character. Items sharing a slot replace each other. The character keeps the parts of its default outfit that share no slot with its Clothing Studio items (leveled lists are resolved for the check).
- **Preview**: the character's Body Studio body with its clothing, both with the same LooksMenu morphs.
- **Refit** fits the item again from its source mesh, for example after you rebuild the body in BodySlide.
- **Save** writes:
  - `Data\Meshes\ClothingStudio\<Item>\<Item>.nif` + `.tri` (the NIF names the tri in a `BODYTRI` string, which is how LooksMenu morphs worn clothing);
  - `Data\ClothingStudio.esp`, a light plugin with one armor addon (ARMA) and armor (ARMO) per item and one outfit (OTFT) per dressed character, form IDs kept stable in `Data\Meshes\ClothingStudio\clothing_studio.json`;
  - `Data\ClothingStudio_DISTR.ini`, which tells Spell Perk Item Distributor (F4) to give each character its outfit. No NPC record is edited, so nothing clashes with your plugins;
  - the plugin is enabled in `plugins.txt` and in the Vortex profile whose plugins.txt matches it.
- Outfits apply when an NPC first loads in a game. Load `ClothingStudio.esp` in Creation Kit to see or extend the records.
- Tests: `python -m unittest tests.test_clothing_studio` (the fitting test uses the real BodySlide body when it is there).
