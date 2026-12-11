# Exterior candidate with measured bounds

This is the current staged exterior candidate. It is **not installed**.

Use `package/package.json` for the package manifest and `verification.json` for
readback/hash checks. The package contains one new worldspace, three native LAND
cells, their persistent CELL, two persistent train references, a shared epoch
global, the original TrainCar NIF and a successfully compiled Papyrus controller.
There are four files in the ZIP. Its only declared dependency is Fallout4.esm;
native inspection found no material/texture paths in this intentionally
untextured model.

Normal `exterior_line.stage` now uses `driven_project.mesh_bounds`, which composes
every geometry/parent transform. The car's padded local bounds are
`[-72,-422,9,94,422,229]`. Both references and the controller use Z=-9, putting
the lowest wheel geometry 1.5 units above zero-height LAND. This does not prove
the physics shape touches or moves correctly.

The rest-pose NIF retains its door/wheel sequences. This controller never starts
those sequences: this is a reference-motion/handoff experiment, not a complete
rail service, baked animation or passenger test.

After a separately authorized install and isolated test, enter:

```text
cow FAPExteriorDemo20261111 0 0
player.setpos x 512
player.setpos y 1700
player.setpos z 300
```

Observe the handoff near X=6144, Y=2048. Travel is about 32.18 seconds at 5 m/s,
then a five-second hidden reset. The two script calls are not atomic, and the
three cells may all stay loaded under the default uGridsToLoad. This candidate
does not establish long-range streaming, LOD, carrying or rendered continuity.
All CK, game, rendered-streaming and passenger verification flags remain false.

`model-inspection.json` includes composed bounds for all 26 shapes and horizontal
body surfaces. The actual center interior floor is at local Z=77.313721. Placing
a player's feet at reference origin+20 would put them below that floor. Five
units of geometric clearance would be origin+82.313721; this is an authoring
measurement, not a successful physics-contact or ride result.

Reproduce into a new output directory with
`research/navmesh-exterior-remaining/stage_train_candidate.py NEW_OUTPUT`.
The older `exterior-demo-20261111` folder is preserved as pre-helper evidence.
