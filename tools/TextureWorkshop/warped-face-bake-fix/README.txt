Texture Workshop 2.12.1 - current asset bake repair

The bevel on Cube produced numerical sliver faces. New-game-UV preparation
now welds connected edges at float32 rounding precision on the disposable
evaluated export copy, then triangulates before UV layout. Source geometry,
modifiers, painting UVs and painted masks remain unchanged.

The installed PyNifly compressed collision writer also now subdivides spatial
sections when their codec would collapse, reverse or misidentify fine geometry.
The same native read-back validation remains enabled. This repair preserved all
176 triangles of the current export in three collision sections.

Installed files:
  texture_workshop/bake.py
  texture_workshop/__init__.py
  io_scene_nifly/pyn/bhk_autopack.py

The addon ZIP contains Texture Workshop. The companion bhk_autopack.fixed.py
is the updated installed PyNifly file; installing only the addon ZIP on another
machine will not transfer the collision writer repair. Existing *.before.py
files preserve the original versions for rollback.

Evidence:
  before.json: reproduced the warped-face UV error from the failed snapshot.
  after.json: UV validation passed, maximum directional stretch 1.003566;
              source unchanged and temporary data cleaned.
  collision_probe.json: full collision read-back on the same asset.
  existing_collision.log: concave opening, mirrored transform and multi-section
                          collision regression checks passed.

Collision verification here is file-format/geometry validation, not an in-game
physics test.
