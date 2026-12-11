Texture Workshop 2.15.1 - performance

Same output as 2.15.0, faster. Every exported DDS, BGSM, NIF and source PNG is
byte-identical to 2.15.0 (check_export_identical.py), and the collision writer
produces byte-identical Havok payloads (check_packer_identical.py).

Installed files:
  texture_workshop/  (see delivery-verification.json "changed_files")
  io_scene_nifly/pyn/bhk_autopack.py

The add-on ZIP contains Texture Workshop only. bhk_autopack.py here is the
installed PyNifly compressed-mesh collision writer; installing only the ZIP on
another machine will not transfer the faster writer (the older writer still
works and writes the same bytes, just slower). Rollback copies:
  original-2.15.0/texture_workshop   add-on before this change
  original-packer/bhk_autopack.py    collision writer before this change
                                     (identical to warped-face-bake-fix/bhk_autopack.fixed.py)

Collision writer changes (all byte-identical). FalloutAnimationPipeline loads its own
reference PyNifly (config.json pynifly_reader), so it does not use this file:
  - precision check tests only vertices near each decoded point (sorted sweep
    on the widest axis) instead of every vertex pair
  - BVH and section bounds use per-axis C-level min/max
  - one codec call per tree node instead of six

Checks (logs/):
  check_packer_identical.py  writer vs the 2.12.1 repair: synthetic meshes,
                             3000-set precision fuzz, 20000-box codec fuzz,
                             real exported collision NIFs, two-body packfile
  check_nif_identical.py     NIF chunking and collision weld vs 2.15.0
  check_misc_identical.py    projection geometry, layer stack, map-control status, DDS
  check_export_identical.py  full export_stack vs 2.15.0
  benchmark_interactive.py   panel draws, layer edits, mask optimise, exports
  profile_nif.py / profile_packer.py   profilers used to find the hotspots
