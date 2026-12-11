# Moon Garden landscape

The fountain is the origin. Positive Y is north. One metre is 70 Fallout units. The player arrives at Y = −2,800 and walks 40 metres to the fountain. The model extends a short distance behind the arrival marker so there is paving underfoot when turning around.

The two winding riverbeds and two smaller channels share one water elevation, 0.61 metres below the path. Fallout renders the water using its Water1024 activator and a garden-specific copy of its calm interior pond type. One noncolliding reflection mesh follows all four centerlines, about 1.6 game units above the 21 native water tiles. It renders in two draws. Broad ripples carry the sky reflection at 0.37 m/s, while the finer broken glints travel independently at 0.27 m/s. Both slow in the tributaries and fade at the banks. Their surface stays level at the waterline. The native water supplies refraction, depth and displacement. The original water record and the player's graphics settings stay intact. The art treatment follows the photographed hexagonal lamp housings and lantern-lined approaches at Kasuga. [Nara National Research Institute photo glossary](https://www.nabunken.go.jp/org/bunka/jgd/pages/KasugaLantern.html) · [Japan Tourism Agency, Kasuga Taisha](https://www.mlit.go.jp/tagengo-db/en/H30-00885.html)

`reflection_maps.py` bakes the two sets of seamless ripple textures. `reflection.py` rebuilds and reads back the two stream-aligned meshes. The rates in `runtime-native/water_surface.h` are UV cycles per second from the speeds and eight- and five-metre texture repeat distances in `reflection.py`. To check a revision, capture West-water and East-water from the same fixed cameras and run `water_pixels.py <capture folder>` from the MoonGarden project. `water-visible-flow.json` reports the signed movement of ordinary surface texture within each water-only region. The comparison cameras use player coordinates `(-697,-1750,-57,270,28)` and `(566,-409,-63,206,39)` in x, y, z, heading and pitch order.

The material authoring script bakes cobble height into tangent-space normals. Rounded cavities contribute ambient occlusion to the diffuse map. Silver-edged iris scrolls follow the coping on both sides. Each hexagonal lantern has black iron ribs, silver botanical metalwork and glazed panels surrounding a gas mantle. A warm point light beneath each cap illuminates the paving. A softer light picks up the fountain dial and offerings. Native ferns and sedges follow the higher, damp banks. Fog uses the base game's slow, dim ambient mist. The luminous beetles have a custom 64-frame atlas and a native looping swarm emitter. [Lantern and coping construction](Ironwork.md)

The inner banks carry an original moss material and 6,008 low plants. Sedge and broadleaf rosettes have individually modeled, folded blades. Their meshes and Fallout's pre-war grasses and fern are grouped by material into 12-metre sections for culling. Roots conform to the bank mesh. The outside edge of the paving, the shrine apron, and the water channels are kept clear. Twenty species occupy 100 original colonies and an additional planted grove behind the shrine. `flora-layout.json` records all 735 patches with their transforms and meadow variants. The forest adds 11,006 grass and fern tufts across 60 spatial sections.

## Rebuild

`river_petals.py` bakes the falling and floating cherry petals. Each reach follows a centerline shared with `garden.py`. A petal flutters down, levels with the ripple surface, drifts downstream and scales away before its loop restarts. Each reach can be culled independently. Every blade owns a separate native effect shader property and shares the petal DDS. Sharing the property itself froze Fallout 4 when West02 was placed in QASmoke. The builder checks this ownership after export.

To change the current, edit the channel curve or the reach speed and rebuild with Blender's bundled Python. The builder emits the placed model contract in `river-petals.json` and verifies each native animation track in `river-petal-tracks.json`. The latter records touchdown time, position and downstream speed for repeatable close-ups.

Four recessed banks gather petals into small eddies. `bank_eddies.py` defines their position, bank side and size in metres. Four ordinary petals approach each pool on separate paths, turn in overlapping ellipses and rejoin the downstream flow. The Cherry Bank and Entry Bend also collect three gust petals apiece. Reopening the exported keyframes checks their direction, angular travel, downstream exit and clearance above the terrain triangles. `petal-eddies.json` lists the placed references, node names, orbit centres, dimensions, periods and cameras for each pocket.

A separate set of 36 petals responds to the shared garden wind. The gust builder samples opaque flower texels on the four placed cherry crowns, computes east-northeast flight to open water, and follows the local channel after contact. Each of the four finite clips spans 22 seconds with hidden endpoints. Rebuild the flowering cherry before these clips when its geometry, UVs or placement changes. `gust-petal-check.json` records each source triangle, flower texel, landing and downstream endpoint.

To film a release, launch `playtest.py <evidence directory> --motion --wind` from the MoonGarden project. After the test enters the garden, run `gust_capture.py <evidence directory> --paired` with the Texture Workshop Python environment. The two cameras follow one natural gust from the east bank blossom to the water. The same run samples eight gust petals and two independent current petals across at least two releases.

From the Fallout 4 directory, run the following PowerShell commands. Building stages output under `Tools/CKWorldTools/MoonGarden/stage/Data`. Installation is a separate project operation.

```powershell
$land = 'Tools/CKWorldTools/MoonGarden/landscape'
$blenderRoot = 'C:/Program Files (x86)/Steam/steamapps/common/Blender'
& Tools/TextureWorkshop/materials49/.venv/Scripts/python.exe "$land/materials.py"
& Tools/TextureWorkshop/materials49/.venv/Scripts/python.exe "$land/reflection_maps.py"
& "$blenderRoot/blender.exe" -b --factory-startup --threads 3 --python-exit-code 1 --python "$land/build_landscape.py"
& Tools/TextureWorkshop/materials49/.venv/Scripts/python.exe "$land/undergrowth_paint.py"
& "$blenderRoot/blender.exe" -b --factory-startup --threads 3 --python-exit-code 1 --python "$land/undergrowth.py"
& "$blenderRoot/5.2/python/bin/python.exe" "$land/fireflies.py"
& "$blenderRoot/5.2/python/bin/python.exe" "$land/reflection.py"
& "$blenderRoot/5.2/python/bin/python.exe" "$land/river_petals.py"
& "$blenderRoot/5.2/python/bin/python.exe" "$land/gust_petals.py"
python "$land/build_plugin.py"
& "$blenderRoot/blender.exe" -b --factory-startup --threads 4 --python-exit-code 1 --python "$land/review_beds.py"
```

`MoonGardenLandscape.blend` contains the editable bank tiles and furnishing meshes. `garden.py` owns the bank heights, shrine origin, and tree siting. Rebuilding the plugin reads `scene-assets.json` supplied by the garden integration script. The executable read-back checks in the mesh builder validate each of the 19 static collision meshes after export. The water settings use the Fallout 4 CELL and WATR fields documented by xEdit. [xEdit Fallout 4 record definitions](https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.5/Core/wbDefinitionsFO4.pas)
