# Norway spruce

The two trees model a broad, low-branched spruce and a younger-looking narrow spruce with higher ground clearance. Each has a separate whorl layout, an upright leader, curved primary branches, hanging lateral shoots, small bare lower branches, radial roots and suspended cones with overlapping scales. The full trees share two Fallout materials. The alpha-tested needle atlas holds two different photographic-style shoots. The collision follows the tapered trunk.

Open `NorwaySpruce.blend` to edit the source. It contains both trees separated for inspection and all six texture maps packed. `models.json` contains the exact Root-relative game paths, six-sided bounds in Creation Kit units and metre measurements. `native-readback.json` records the triangle counts and foliage details from export. The two photographs in this folder are Blender renders from the reopened file. [Photographic references and original ImageGen prompts](art/ArtDirection.md)

From the Fallout 4 directory, rebuild with the following commands. The exporters write into MoonGarden staging.

```powershell
$p = 'Tools/CKWorldTools/MoonGarden/forest/spruce'
$blender = 'C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe'
& 'Tools/TextureWorkshop/materials49/.venv/Scripts/python.exe' "$p/paint.py"
& $blender -b --factory-startup --threads 4 --python-exit-code 1 --python "$p/build.py"
& $blender -b --factory-startup --threads 4 --python-exit-code 1 --python "$p/review.py"
```

## Wind in the northern grove

`SpruceWind.blend` contains an editable rig for both trees. Its lower, middle and upper controls are centered on actual branch forks. The live bough wood and its needle sprays share a control. The trunk, roots and bare lower branches stay anchored. The scene runtime rotates the three matching NiNodes in the grove variants.

Build the static trees first, then run the following commands. `wind-models.json` lists the separate grove models and their conservative swept bounds. The readback compares every packed triangle corner and shader setting against the original meshes and verifies that the attached Havok payload is identical.

```powershell
& $blender -b --factory-startup --threads 4 --python-exit-code 1 --python "$p/build.py" -- --wind-only
& 'C:/Program Files (x86)/Steam/steamapps/common/Blender/5.2/python/bin/python.exe' "$p/verify_wind.py"
```
