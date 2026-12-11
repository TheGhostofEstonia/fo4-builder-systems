# Lanterns and promenade coping

The lanterns and border share an iris motif. On each lantern, narrow silver stems branch around the mantle and follow the panel uprights. On the paving, the stems run along the two edges, sweep into scrolls and open into three-petal irises. Both strips turn towards the central cobbles. Concrete remains visible on the sides of each coping stone and in its joints.

The original design draws on the proportions and framed glazing of a surviving Art Nouveau lantern, the transition from stems to flowers on Guimard's ceramics, and Horta's treatment of curving lines across metalwork and floors. [Mathieu Lustrerie lantern GL00308](https://mathieulustrerie.com/product/art-nouveau-lantern-gl00308) · [Guimard, Vase des Binelles, The Metropolitan Museum of Art](https://www.metmuseum.org/art/collection/search/500002) · [Horta Museum visitor book](https://www.hortamuseum.be/uploads/pdf/visite.pdf)

## Editing

Open `NouveauIronwork.blend` to inspect the paired assets at their authored scale. The panels, roof, chimney, mantle, hardware and silver casting use separate material groups. The simplified lantern collision mesh follows the base, post and housing. The walkway uses a continuous collision surface across the joints.

`nouveau_ironwork.py` defines the geometry. `ironwork_surfaces.py` paints the material maps, including the tileable coping. Its height field drives the tangent-space normal map, so individual lines can catch grazing lamplight without adding triangles to the path. Fallout uses separate normal and smoothness/specular maps. The DDS textures and materials stage under `MoonGarden/Ironwork`.

From the Fallout 4 directory, these commands rebuild the two assets without regenerating the riverbanks. Build the plugin and install as described in the [garden guide](../README.md).

```powershell
$iron = 'Tools/CKWorldTools/MoonGarden/landscape'
& 'Tools/TextureWorkshop/materials49/.venv/Scripts/python.exe' "$iron/ironwork_surfaces.py"
& 'C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe' -b --factory-startup --threads 3 --python-exit-code 1 --python "$iron/build_landscape.py" -- --ironwork
```
