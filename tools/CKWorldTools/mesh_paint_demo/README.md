# CK Mesh Paint

Paint additional materials on a static Blender mesh, then bake the result into ordinary Fallout 4 DDS/BGSM/NIF assets. No landscape flag is needed. The authoring palette has **no hard-coded layer count**; memory, shader complexity, vertex density and bake resolution remain practical limits. This does not modify the game's native LAND limit or add brushes to the Creation Kit viewport.

Open **Launch Mesh Paint Demo.cmd** in `Tools/CKWorldTools`. It opens a separate Blender session with the painter loaded. Press **N** in the 3D View and open **CK Mesh Paint**. The included terrain sample still has its original fifteen presets and now supports adding more. Blender preferences and the game load order are not changed.

## Prepare your mesh

1. Import or append a static mesh into this session and select it in Object Mode.
2. Click **Prepare Paint Copy**. The tool duplicates the mesh, captures its supported base materials, and hides the original. The new **Original surface** layer starts at full weight; added layers start empty. Multiple source material slots are supported.
3. Choose a preset or click **Add Material**. Set a loaded color image, tint, texture scale and roughness, then click **Apply Material Changes**. Image controls include a file-open button.
4. Save to your own `.blend`. Reopen through a session launched with this tool so its controls are registered.

Supported bases are opaque, nonmetallic materials with a Principled BSDF directly connected to Material Output, or simple non-node materials. Base color, roughness and normals can use texture/procedural nodes; constant IOR and specular level are retained through the baked specular channel. Shader groups, transparency, emission, metal, volume/displacement, coat, sheen, subsurface, anisotropy and unsupported shading features are rejected before preparation rather than silently flattened. Convert those surfaces into a supported material first. Armatures, shape keys and rigid bodies are unsupported. Apply modifiers to a separate copy first.

The original object's geometry, UVs and materials are retained. Painting uses vertex masks, so small marks require sufficient mesh subdivision. Export creates a separate UV atlas while keeping source UV sampling intact. Source UV overlaps therefore do not force paint marks to repeat; source images still repeat wherever the original UVs repeat.

## Paint and blend

- **Paint** adds the selected material with normalized weights. Radius, strength and hardness control the stroke. Zero hardness gives a soft edge.
- **Erase selected layer** transfers only that layer's weight back to the base, leaving other weights alone. It does not reconstruct paint history hidden by previous strokes.
- **Smooth blend** averages masks along connected mesh edges without changing geometry.
- **Shift + drag** restores the base. **[ / ]** changes radius. Middle mouse navigation remains available.
- **Ctrl Z / Ctrl Shift Z** undo/redo up to twenty strokes in the current session. **Esc** finishes; Blender's normal Undo can then undo the painting session.
- **Remove Material** returns its weight to the base and shifts the remaining masks with their materials. The base cannot be removed. Finish painting before adding/removing layers, refreshing materials, restoring or exporting.

The brush filters back-facing and obscured parts of the selected mesh. Other scene objects do not occlude it. Smoothing uses connected edges, so nearby disconnected surfaces are not used in the averaging.

## Texture channels

Each added material supports color, roughness and either height or normal detail. Color, roughness, specular intensity and surface normals blend with the same masks.

- **Box projection** supports color, roughness and height without source UVs. Height produces bump detail. Procedural presets provide a starting point without an image.
- **Source UV** uses the original active UV map and is required for tangent-space normal images. A normal image takes priority over height/procedural bump.
- Set roughness, height and normal images to **Non-Color** in Blender. The tool checks this without modifying shared image settings.
- Enable **Fallout 4 / DirectX normal** for a DirectX image; leave it off for an OpenGL image. Export writes Fallout 4 normals in either case.
- A roughness texture is grayscale roughness multiplied by the layer's Roughness value. Convert a packed Fallout 4 `_s` texture to roughness first; it is not a grayscale roughness map.

Match texture scale and roughness as well as color when joining surfaces. Brush hardness and smoothing soften transitions. Resolution still limits close-up detail on large meshes; divide large terrain into manageable pieces.

## Texture library

The library is configured to **E:\\000EXTRACT** in `library-settings.json`. Open the launcher again to load the new controls. Select a prepared mesh and a paint layer above **Original surface**, then use **Texture library > Color / Roughness / Height / Normal** to browse the exported folders and load the chosen channel. **Set Texture Library Folder** saves a different folder for future sessions.

The library preserves the Unreal Content folder structure. `unreal-export.json` records the source package, texture settings, and material references. Materials are Unreal shader graphs, not images: the 134 material records are reference information, not converted Blender or Fallout 4 shaders. Glass and other unsupported shader effects are not reproduced by loading their textures.

Native DDS files retain their source resolution and precision. Blender can load most directly. For unsupported scalar/16-bit encodings, the loader uses the existing `Tools/Elric/texconv.exe` to create compatible copies in `.blender-cache`; 16-bit data uses TIFF. The original DDS files remain intact. Color space and normal-map orientation are taken from the export manifest. Loading a normal map selects Source UV mapping. The two TextureCube assets export their 8192-by-4096 environment source images; they are rejected by the surface-paint buttons.

Use a grayscale map for Roughness. Packed ORM/metallic-roughness textures keep their original channels; extract the roughness channel before using them here. Their channel layout depends on the source material. The library does not convert metallic materials into the painter's supported nonmetallic shading model.

`unreadable-packages.txt` lists the 51 source packages with invalid, zeroed headers. They could not be converted; restore those source assets from a working copy before attempting them again. `blender-validation.json` records decoding and painter-binding checks for the exported 2D textures.

## Bake and use in Creation Kit

1. Finish painting. Choose a unique **Asset name**, **Build folder**, **Bake size** and **Game units per scene unit**. The sample uses 70; use your project's scale.
2. Click **Bake and Export Fallout 4 Copy**. A fresh folder receives `PaintSource.blend`, PNG bake sources, mipmapped DDS maps, one BGSM, a static NIF with collision, and `manifest.json`. Source material slots are baked into one runtime material/atlas. Source images remain external if they were not packed in Blender.
3. Close CK and Fallout 4, then click **Publish Last Build to CK**. Publishing checks hashes, refuses unowned or subsequently edited targets, and creates a STAT-only ESP plus a rollback receipt. It does not enable plugins in load-order lists.
4. Open CK, load the exported ESP with `Fallout4.esm`, and locate the asset under **WorldObjects > Static**. Preview it or place it in a test cell at scale 1. Save placement to your own test plugin.

The game uses the baked texture set, without evaluating every authoring layer. Export uses the installed PyNifly writer and Auto Collision's matching native collision validation. The archived reader in the animation configuration is not substituted for that writer. No CK executable, shader or native DLL is patched.

## Restore and rollback

**Discard Paint Copy / Restore Original** removes the selected paint copy and restores the original's visibility. It is a Blender Undo operation. Removing a layer is also undoable; a failed material rebuild restores the removed layer and masks.

**Revert Mesh Paint Demo.cmd** reverses the most recent published asset transaction after CK/game are closed. It restores prior bytes or removes newly installed files, refusing to overwrite later edits. For an older transaction use `manage.py rollback --receipt <absolute receipt.json path>`. References in your own plugins are outside the publisher's ownership; remove them separately before removing their assets.

## Validation

`python test_layers_blender.py` runs Blender and a second fresh process. It exercises 33 layers, painting above the former limit, erase/smooth normalization, removal/failure rollback, source material/UV preservation, 32-layer baking, DDS/NIF/collision readback, a baked DDS preview, save/reopen, and the old fifteen-layer sample. Outputs default to `test-output/layers`; `CKMP_TEST_OUTPUT` selects a test artifact directory. `layers-verification.json` records the latest completed extension validation.

`python test_delivery.py -v` tests DDS formats/mips and publishing/rollback against temporary directories. `CKMP_TEST_MANIFEST` selects a tested export. Without it, the original demo manifest is used. Publication tests do not install assets into the real game.

`verification.json` and `demo/ui-smoke.json` describe the earlier demo, not the new extension. The new tests establish Blender and file-export behavior. Manual mouse interaction, native CK brush support, in-game appearance and collision gameplay remain unverified.
