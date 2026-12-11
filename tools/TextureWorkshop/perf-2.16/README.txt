Texture Workshop 2.16.0 - performance

Same output as 2.15.1, faster. Every exported DDS, BGSM, NIF and source PNG is
byte-identical to 2.15.1 (check_export_identical.py), and the mask optimiser leaves
identical masks, backups and restores (check_mask_identical.py). The PyNifly
collision writer (bhk_autopack.py) did not change in this round; the companion copy
from perf-2.15 is still current.

Changes:
  bake.py         Fallout export bakes roughness, specular and alpha in one Cycles
                  pass (Separate Color -> Combine Color into R, G, B) instead of three.
                  Export reads only channel 0 of those bakes, so the result is exact.
                  4 bakes per export instead of 6.
  mask_memory.py  The optimiser's full-resolution backup of a clean packed mask is an
                  Image.copy() of its stored PNG instead of a pixel read, new image and
                  PNG re-encode (about 90 ms per 2K mask). Masks with unsaved strokes
                  still take the encode path.
  __init__.py     version 2.16.0.  USER_GUIDE.txt: PERFORMANCE (2.16).

Rollback: copy original-2.15.1/texture_workshop over the installed add-on.
(original-2.15.1/test_map_controls.py.bak is map-controls/test_map_controls.py before
its version check was widened from == 2.15 to >= 2.15.)

Looked at and left alone:
  texconv  BC7 runs on DirectCompute (~1.1 s per 1K map); -nogpu writes different
           bytes and takes ~49 s. Two BC7 maps in one texconv process save ~0.17 s
           (glow exports only), and parallel BC7 jobs already share the GPU.

Checks (logs/, run_suites.sh runs them all):
  check_export_identical.py  full export_stack vs 2.15.1: painted low only, painted
                             high to low, shader-driven panel under both specular
                             policies
  check_mask_identical.py    optimise / save + reload / restore vs 2.15.1, clean and
                             dirty masks
  plus the map-controls, packed-maps, collision-export-upgrade and perf-2.15 suites
  benchmark_interactive.py   2.15.1 (baseline-2.15.1, loaded from original-2.15.1) and
                             2.16.0 (final-2.16) back to back
  package.py                 builds texture_workshop-2.16.0.zip and
                             delivery-verification.json
