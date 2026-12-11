UPT ASSET TEST HALL

Plugin: Data\000UPT_AssetTest.esp
Master: Fallout4.esm only
Interior cell: UPTAssetTest
Game console entry, after enabling the plugin: coc UPTAssetTest

Open the plugin as the active file in Creation Kit. Select Interiors in Cell
View, locate UPTAssetTest, and double-click the cell. The floor, lighting,
COC marker and vanilla human scale reference are reusable for future objects.
Add new objects to this plugin and save it; do not rebuild the initial plugin.
The build script refuses to overwrite an existing test plugin.

TRUCK ASSEMBLY
97 independent statics, UPTTruck0001_* through UPTTruck0097_*.
All truck references use scale 1 and zero rotation. Their common position is:
X -349.95625446, Y 13.15835704, Z 36.88538111 game units.
The meshes contain their Blender world-space offsets. Always move/rotate all
97 references together. Centering each component independently breaks assembly.
Full dimensions including mirrors: approximately 3.29 x 9.18 x 4.02 metres.
This common placement centers the assembly and places the lowest tyre at Z=0.

Files in this directory:
- assembly.json: stable form IDs, shared placement and original bounds.
- source_geometry_audit.json: per-component installed-file geometry and
  collision-structure checks, with installed NIF hashes.
- audit_source.py: read-only audit against the saved Blender source.
- 000UPT_AssetTest.esp: original generated plugin backup.

VALIDATION STATUS
All 97 installed render meshes match the saved Blender components. Maximum
bidirectional nearest-vertex error: 0.00006824 game units.
All 97 installed collision bodies pass the native compressed-mesh traversal
and material contract checks, with STATIC collision layer and non-dynamic bodies.
The largest decoded collision vertex distance to a render vertex is below
0.28 game units (4 mm); four components deliberately omit decorative bevels.
All 97 material references resolve to the corresponding installed BGSM files.

The user subsequently verified the original truck by hand and reported that
all checks passed. This is user-reported validation, not an automated game test.

LOGGING TRUCK ADDED 2026-11-29
The logging truck stands 600 game units to the right of the original box truck.
Its 99 references reuse 88 verified shared truck meshes and add 11 new assets:
0098 Subframe; 0099 Headboard; 0100 Bunks; 0101 Stakes; 0102 StrapWinches;
0103 Logs; 0104 Straps; 0105 RUP_Brace_+1; 0106 RUP_Brace_-1;
0107 Rear_Underrun; 0108 PlateText_R.
All references have scale 1, zero rotation, and the common position:
X 250.04373169, Y 13.15835667, Z 36.88537979.
The original truck, floor and human reference records were preserved.
Two additional lights cover the logging-truck bay.

New runtime assets: 11 NIFs, 11 BGSMs, 34 mipmapped DDS maps (including rear-light
glow), 11 static collision
bodies with 47,144 triangles. The subframe and headboard use their underlying
meshes without decorative bevels for collision; full visible detail is retained.
Geometry, compressed collision structures, DDS formats/mips, material paths,
plugin references and installed file hashes passed automated checks.
Texture Lab's temporary bake-mesh material assignments were repaired, and game
UVs now use larger islands to avoid undersampling the logs. Editable paint UVs
remain unchanged. Source material assignments and UV preservation passed regression
checks. The new logging assets were rebaked with these fixes.
Asset 0103 was rebuilt from one individually textured master log after the
full-load normal bake remained uneven. All 41 copies retain their original
individual bounding boxes and share one 2048px DDS atlas. Corner normals are
preserved through copying, scaling and NIF export. The installed DDS render
was visually reviewed; the whole load has updated static collision.
Latest authoring scene: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\LoggingTrailer\Truck_Logging_Rebuilt.blend
Editable master: LoggingTrailer\FalloutExport\Log_Master_Editable.blend
Original weathered scene and previous installed exports remain backed up.
The new logging exports have not yet been verified in CK or in-game.
logging_assembly.json records the component mapping, transforms and plugin hashes.
000UPT_AssetTest.before_logging.esp preserves the plugin before this addition.

REUSE CHECKLIST
1. Keep this ESP as the active test plugin; preserve the hall and scale actor.
2. Place the next object at scale 1. For modular objects, retain shared origin.
3. Inspect all sides, joins, undersides, transparency and normal-map shading.
4. Compare dimensions against source and the human reference.
5. Show collision and check its alignment and intended openings.
6. Enable the plugin for a game test when needed. Use coc UPTAssetTest and test
   walking/shooting against the asset. Record CK and game results separately.
7. Save this plugin for later assets; keep completed test assemblies together.

FUEL TANKER ADDED 2026-11-29
The fuel tanker stands 600 game units to the left of the original box truck.
Its 116 references reuse 88 truck parts and add 28 cistern components, 0109-0136.
All use scale 1, zero rotation and common position [-949.9562683105469, 13.158356666564941, 36.885379791259766].
Installed: 28 NIFs, 28 BGSMs, 85 mipmapped DDS textures and 28 static
collision bodies (89,400 triangles).
The rear cabinet, underrun bar, subframe and tank patches use cleaned underlying
meshes for collision, welded at 1 mm; visible geometry and painted materials remain
unchanged. Mesh dimensions, collision structures, material paths, DDS formats/mips,
installed hashes and plugin references passed automated checks. Front and rear
renders of the installed DDS materials were visually reviewed.
Texture Lab DDS conversion now preserves linear normal/smoothness channels via
untagged TGA input. Blender tags even Non-Color PNGs as sRGB; the installed
texconv had converted a neutral 0.5 normal channel to 0.214. All 56 tanker data
maps were regenerated from their saved bakes and numerically verified. Colour,
normal and smoothness conversion regression checks passed. Older asset files
were preserved. The exporter fix is active for subsequent exports.
The existing box-truck and logging-truck records were preserved. Two lights were
added for the tanker bay. No new CK or in-game validation has been performed.
Source and export receipts: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\FuelTanker\FalloutExport
tanker_assembly.json records the component mapping and plugin hashes.
000UPT_AssetTest.before_tanker.esp preserves the plugin before this addition.

DUMP TRUCK ADDED 2026-11-29
The dump truck occupies a second row, 1000 game units along Y from the original
box truck. Its 109 references reuse 88 truck parts and add assets 0137-0157.
All use scale 1, zero rotation and common position [-349.9562683105469, 1013.1583566665649, 36.885379791259766].
Four floor tiles extend the hall to Y=1536; two lights cover the new bay.
Installed: 21 NIFs, 21 BGSMs, 64 mipmapped DDS textures and 21 static
collision bodies (68,286 triangles).
Cleaned collision copies (1 mm weld; original visible mesh retained): TR_Rear_Underrun, TR_Subframe, TR_Dump_Floor, TR_Dump_Walls, TR_Dump_Frame.
Geometry, collision structures, material paths, DDS formats/mips, installed hashes
and plugin references passed automated checks. All 42 normal/smoothness maps
were compared with the bake sources to verify numeric channel preservation.
Rendered installed materials were reviewed from the front, rear and tailgate.
Existing assemblies and their records were preserved. No new CK or in-game
validation has been performed.
Source and export receipts: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\DumpTruck\FalloutExport
dump_assembly.json records the component mapping and plugin hashes.
000UPT_AssetTest.before_dump.esp preserves the plugin before this addition.

GARBAGE TRUCK ADDED 2026-11-29
The garbage truck stands beside the dump truck in the second row, at +600 X
and +1000 Y relative to the original box truck. The 107 component references
reuse 87 original truck meshes and add 20 assets, 0158-0177. The mudflaps differ
from the original mesh, so this assembly uses new asset 0177; asset 0054 and
all previous test assemblies remain unchanged.
All references use scale 1, zero rotation and common position [250.04373168945312, 1013.1583862304688, 36.885379791259766].
Two lights were added; the existing extended floor already covers this bay.
Installed: 20 NIFs, 20 BGSMs, 60 mipmapped DDS textures and 20 static
collision bodies (115,651 triangles).
Cleaned collision copies (1 mm weld; visible meshes retained): TR_Garb_Rear, TR_Garb_BodyDetails, TR_Subframe.
Geometry, collision structures, material paths, DDS formats/mips, installed
hashes and plugin references passed automated checks. All 40 normal/smoothness
maps were compared with their bake sources to verify numeric channel preservation.
Installed materials were reviewed in front, rear and hopper renders. No new
CK or in-game validation has been performed.
Source and export receipts: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\GarbageTruck\FalloutExport
garbage_assembly.json records component mapping and plugin hashes.
000UPT_AssetTest.before_garbage.esp preserves the plugin before this addition.

CRANE TRUCK ADDED 2026-11-29
The crane occupies a wider bay to the left of the second row, at -1200 X and
+1100 Y relative to the original box truck. Its 106 references reuse 88 truck
meshes (including mudflaps 0177) and add 18 assets, 0178-0195.
All references use scale 1, zero rotation and common position [-1549.9562683105469, 1113.158356666565, 36.885379791259766].
Three floor tiles extend the left bay beneath the crane and hook; two base
lights and one elevated light illuminate the deployed crane.
Installed: 18 NIFs, 18 BGSMs, 55 mipmapped DDS textures and 18 static
collision bodies (91,514 triangles). Crane-cab glass uses alpha blending.
Cleaned collision copies (1 mm weld; visible meshes retained): TR_Rear_Underrun, TR_Crane_HoistRope, TR_Crane_Boom.
Geometry, collision structures, material paths, DDS formats/mips, installed
hashes and plugin references passed automated checks. All 36 normal/smoothness
maps were compared with their bake sources. Installed materials were reviewed
in wide, superstructure and hook renders. Existing assemblies are preserved.
No new CK or in-game validation has been performed.
Source and export receipts: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\CraneTruck\FalloutExport
crane_assembly.json records component mapping and plugin hashes.
000UPT_AssetTest.before_crane.esp preserves the plugin before this addition.

HOWITZER TRUCK ADDED 2026-11-29
The howitzer truck occupies a new bay at +2100 Y relative to the original truck.
Its 99 components reuse 86 existing meshes and add assets 0196-0208.
Green cab shell 0207 and visor 0208 preserve the original red assets 0063 and 0080.
The current live scene was captured for export; its removed sandbags remain absent.
All references use scale 1, zero rotation and common position [-349.9562683105469, 2113.158356666565, 36.885379791259766].
Installed: 13 NIFs, 13 BGSMs, 40 mipmapped DDS textures and 13 static collision bodies.
Four floor tiles and two lights extend the reusable test hall.
Cleaned collision copies (visible meshes retained): TR_Rear_Underrun, TR_How_AmmoCrates, TR_How_Bed.
Geometry, collision structures, material paths, DDS formats/mips, installed hashes
and plugin references passed automated checks. All 26 normal/smoothness maps
were compared against their bake sources. Three installed DDS renders reviewed.
Existing assemblies and original red assets preserved. No new CK or game verification.
Source and receipts: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\HowitzerTruck\FalloutExport
howitzer_assembly.json records placement and hashes; 000UPT_AssetTest.before_howitzer.esp is the backup.

TROOP TRUCK ADDED 2026-11-30
The troop carrier occupies the bay at +600 X/+2100 Y relative to the original truck.
Its 108 components reuse 92 existing meshes and add assets 0209-0224.
Green cab 0207 and visor 0208 are reused. Modified bed 0224 omits the gun stops.
All references use scale 1, zero rotation and common position [250.04373168945312, 2113.158356666565, 36.885379791259766].
Installed: 16 NIFs, 16 BGSMs, 48 mipmapped DDS textures and 16 static collision bodies.
Two floor tiles and two lights extend the existing test hall.
Cleaned collision copies, visible meshes retained: TR_How_Bed.
Geometry, collision structures, material paths, DDS formats/mips, installed hashes
and plugin references passed automated checks. All 32 normal/smoothness maps
were compared with bake sources. Exterior, interior and front DDS renders reviewed.
Source and reused files preserved. No new Creation Kit or in-game verification.
Source and receipts: E:\000UEProjects\Truck_PostApocalyptic_2026-11-28\TroopTruck\FalloutExport
troop_assembly.json records placement and hashes; 000UPT_AssetTest.before_troop.esp is the backup.
