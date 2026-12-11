# Garden of the Moon

Start Fallout 4 through F4SE, open the console, and enter `coc MoonGarden`. The arrival marker faces north. The shrine is forty metres along the cobbled walk. The garden occupies a dedicated interior cell with its own sky and water environment.

The two physical clock hands face north at twelve. The longer hand makes one revolution per hour and the shorter hand makes one revolution per twelve hours. An F4SE plugin reads the computer's local wall clock. The translucent, notched petals drift across the gameplay viewport through Dear Modding UI. The neon fireflies and river mist occupy the garden itself. The final night lighting is local to this cell. A cool fill keeps the paving legible between the twelve warm lanterns.

## Editable assets

- `botany/FloweringCherry.blend` contains the bark, branch structure and blossom/leaf card meshes. The packed botanical maps and original image prompts are in `botany/art`.
- The cherry boughs and their blossom sprays use looping native transform controllers. The trunk and Havok collision stay fixed. A separate set of world-space petals descends onto the rivers and follows the curved reaches. The runtime advances both sets of NIF controllers on the game thread while the garden is loaded. Their current is authored against the same channels as the riverbanks. `landscape/river-petal-tracks.json` records the landing point, timing and speed of each petal.
- The outer slopes hold spruce, woodland grasses, mushrooms and luminous flowers. [Editable forest assets and botanical references](forest/README.md)
- Behind the shrine, the cherry canopy, spruce boughs, grass tips and flower heads share an east-northeast wind. Occasional gusts release a second group of blossoms from four overhanging trees. Each group lands and follows its own stretch of river.
- A petal touching the river sends out a small fading ring. Most petals continue downstream. At Shrine Bend, Cherry Bank, Fork Mouth and Entry Bend, some collect in slow bank-side eddies before returning to the current. The two moving surface layers follow the channels over the native water. The pocket locations, cameras and individual petal paths are in `landscape/petal-eddies.json`.
- `landscape/MoonGardenLandscape.blend` contains the riverbanks and weathered rocks. The native water surface uses a garden-specific copy of a base-game WATR plus placed Water1024 activators. Translucent ripple surfaces use the sky cubemap to reflect the moon at grazing angles. The player can wade through both layers.
- `landscape/NouveauIronwork.blend` contains the current path and lantern. It includes the chased silver iris panels, black castings, glazing, and the mirrored vine and iris inlay on the concrete coping. [Construction and art references](landscape/Ironwork.md)
- `flora/meadow/MeadowBotanicals.blend` and `flora/woodland/Woodland.blend` contain the 20 identifiable European species. There are 735 placed patches, including 182 beneath the grove behind the shrine. `landscape/flora-layout.json` records their individual positions, species and model variants. The earlier bank planting contributes 6,008 low plants. A further 11,006 grass and fern tufts cover the woodland floor in spatial sections. [Meadow reference photos](flora/meadow/references.json) · [Woodland and wetland reference photos](flora/woodland/References.md)
- `shrine/ClockFountain.blend` contains the stone sanctuary, Roman numerals, fountain, brass hands, glowing spindle, purple bear and rose.
- `sky/MoonGarden-Starfield.png` is the revised sky artwork. `sky/Starfield-art-direction.txt` records the ImageGen direction and dark-sky photographic reference. `sky/build_sky.py` bakes the moon, stars and drawn constellations for the sky dome and environment map. The water reflection companion uses the same sky in the orientation its shader expects.
- `runtime-native/runtime.cpp` controls the petal overlay and the two clock references. `runtime-native/petal_atlas.py` draws the embedded petal sprites. The installed binary targets Fallout 4 1.11.240, F4SE, Address Library and Dear Modding UI.

## Rebuilding the cell

After staging changed meshes and textures, run `python scene_assets.py`, then `python landscape/build_plugin.py`, then `python install.py` from this folder. Close the game before installing a revision. The installer records backups and checks staged models against the plugin.

Run `audit_release.py` with the Texture Workshop Python environment after the test profile is restored. It checks every staged file against the installed package, follows mesh and material dependencies, and verifies the ESP's plant placements. The result is written to `release-audit.json`.

For sky revisions, run `sky/build_sky.py` in the Texture Workshop Python environment to regenerate the dome and both water cubemaps. Run `landscape/reflection_maps.py` when changing the water ripple or its mask. For runtime revisions, use the local Visual Studio/CommonLibF4 build in `runtime-native/build.cmd` and copy its DLL to `stage/Data/F4SE/Plugins` before installing.

The game test uses `playtest.py <new evidence directory>` to launch a disposable save profile through F4SE. After ready.json appears, run `capture.py <evidence directory> <image name>` with the Texture Workshop Python environment, which includes Pillow. Creating an empty file named `finish` in the evidence directory closes the owned game and restores the profile.

For wind and water tests, launch with `--motion` and run `motion_capture.py <evidence directory> cherry` and `motion_capture.py <evidence directory> river` with that Python environment. The temporary probe samples world transforms of the same named blossom vertices and river petals throughout each clip. The report compares the bough with a fixed trunk and tests each river petal for a descent followed by downstream travel at surface height. The diagnostic script is removed when the profile is restored.

Add `--wind` to an isolated motion playtest to record the common wind strength, gust envelope and loaded plant counts. The session saves `shared-wind.csv` in its evidence directory when it closes.

To check petal contacts and bank eddies, start the playtest with `--motion --wind`. From this folder, run `motion-test/river_behavior.py <evidence directory>` with the Texture Workshop Python environment. After 92 seconds, repeat with `--check` to compare independently sampled petal, ring and current positions. The resulting `river-behavior.json` includes the number of petals gathered together at each bank.

