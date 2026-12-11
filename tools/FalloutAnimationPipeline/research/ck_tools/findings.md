# Local converter and Creation Kit findings

Verified 2026-10-21 by local file reads and bounded CLI help. No installed source files were modified. No game or Creation Kit GUI test was performed. Exact file identities and SHA256 digests are in `tools_inventory.json` beside this file.

## Roles and boundaries

* `C:\Users\taavi\Downloads\havok2fbx_release_0.1a\readme.txt` explicitly identifies Havok2FBX 0.1a as an **importer** of Havok 2014-1-0 x32 `.hkt`, `.hkx`, and `.xml`, exporting FBX 2014.2.1. Its documented command is `havok2fbx.exe -hk_skeleton PATH [-hk_anim PATH] [-fbx PATH]`. It cannot directly consume the game's x64 HKX. A `-help` probe returned code 1 without useful output; rely on shipped README syntax.
* `C:\Program Files\Autodesk\FBX\FBX Converter\2013.2\bin\FbxConverter.exe /?` ran successfully and printed CLI syntax. It converts FBX/DXF/OBJ/3DS/COLLADA, not HKX. For FBX-to-FBX, `/f201300` is mandatory to select FBX 7.3; `/ascii` selects text output, `/v` enables console logs, `/l` creates destination log if messages occur. Other documented versions: `/f201200` (7.2), `/f201100` (7.1), and older 6.x profiles.
* `D:\SteamLibrary\steamapps\common\Fallout 4\CreationKit.exe` has Windows FileVersion/ProductVersion `1.11.137.0`. No direct FBX-to-animation CLI is demonstrated here. Installed Papyrus source `Data\Scripts\Source\Base\Actor.psc:517-523` exposes `bool Function PlayIdle(Idle akIdle) native`, `PlayIdleAction`, and `PlayIdleWithTarget`; creating a usable animation involves a game Idle/action/behavior link in addition to a converted file.
* `D:\SteamLibrary\steamapps\common\Fallout 4\Tools\Elric\README.txt` describes NIF, TGA, and DDS optimization. Its Havok conversion statement refers to data **inside an exported NIF**, so it is not evidence of a standalone character-animation HKX writer. README's command syntax is `Elrich.exe PCMeshes.esf -ElricOptions.ConvertTarget="fullpath1,fullpath2" -ElricOptions.OutputDirectory="fulloutputpath"`.

## Fallout 4 Animation Kit 1.0.5 evidence

Root: `C:\Users\taavi\Downloads\Fallout4_AnimationKit_v1-0-5-16694-1-0-5`.

`HCT_Presets\F4Animation.hko` contains configurations `AnimationExport1stPerson`, `ConvertAnimation_x32`, and `AnimationExport3rdPerson`. The animation export stack includes Align Scene To Node, Create Skeletons, Create Animations, Extract Motion, Spline Compression, Prune Types, Write to Platform. The game writer uses `tagfile=false`, `preset=MSVC_AMD64`, `bytesInPointer=8`, `littleEndian=1`, `reusePaddingOptimized=0`, `emptyBaseClassOptimized=1`, `removeMetadata=true`, and `xmlFormat=false`. Prune Types removes scene/mesh/skeleton data but retains animation and annotations. The x32 conversion configuration uses Merge Asset followed by Prune Types and a writer with `bytesInPointer=4`.

The preset contains author-specific absolute input/output paths. A pipeline must generate a fresh configuration with its own absolute paths; do not execute the shipped configuration unchanged.

`F4AK_AnimationGuide.pdf` was parsed with bundled Python `pypdf`; the following statements describe that shipped historical guide, not current game-runtime validation:

* Pages 4-8: skeleton names, order, and hierarchy must match. `FO4_Human_3rd_Rig.txt` and `FO4_Human_1st_Rig.txt` define the correct order. Do not rely on automatic skeleton discovery.
* Pages 7-8: Fallout 4 animations use 64-bit HCT output, but Havok2FBX requires a separate x32 conversion. Skeleton must also be x32 for reverse conversion.
* Pages 10-11: author in Blender, export FBX, then pass through HCT-supporting software. This is historical 2016 workflow guidance, not evidence that modern direct converters cannot exist.
* Page 12: legacy replacement test writes `PoseA_JetUse.hkx` under `Data\Meshes\Actors\Character\Animations\MT\Neutral` and triggers console `player.playidle IdleUseJet`. It mentions `[Archive] bInvalidateOlderFiles=1` and blank `sResourceDataDirsFinal=` for loose files. Do not alter live game INI or animation files during a build smoke test.
* Pages 13-14: annotation events go on Root's Transformation Note track; they trigger footsteps, visibility, and other events. Preserving annotations matters separately from pose transforms.
* Page 25: kit 1.0.5 fixed missing right IK bones that previously caused in-game stretching. Missing-bone validation should fail visibly.

`Tools\F4AK_HKXPackUI\f4ak_hkxpack_UI.py:184-210` corroborates the reverse Havok2FBX command and invokes `java -jar hkxpack-cli.jar unpack INPUT` or `pack INPUT`. Its rig-list generator extracts `bones/name` in skeleton order and writes `[HAVOK SKELETON DEFINITION FILE]`, `[BONES START]`, one bone per line, then `[END]`.

## Smoke-test samples

1. `FBX\VanillaAnimations\WPNUnequip_32.fbx`: 1,832,738 bytes, ASCII FBX 7.4 header. The only supplied vanilla-animation FBX in this kit. Suitable for a real conversion smoke test; game playback not established here.
2. `FBX\Human_Rig.FBX`: 32,741,706 bytes, ASCII FBX 7.4 header. Rig/preview reference.
3. `Tools\havok2fbx_release_0.1a\skeleton.hkx`: 8,816 bytes. Header read confirms `hk_2014.1.0-r1`, 4-byte pointers. Use only as x32 reverse-converter input, not as the target game's skeleton output.

## Existing source fallback discovery

The previously downloaded local PyNifly source at `Tools\BlenderAutoCollision\reference\pynifly-29.1.0\io_scene_nifly\hkx\anim_fo4.py` has a standalone `write_fo4_animation` at line 2125 and builds 64-bit `hk_2014.1.0-r1` spline-compressed HKX. Its Blender extraction helper is in `hkx\import_hkx.py:1009`; it uses the stored bone list and only animates selected pose bones when any are selected. This was source inspection only and is not proof of runtime validity. `export_hkx.py:250` contains a return-set intersection that produces an empty set; calling the low-level writer directly avoids that operator return issue.
