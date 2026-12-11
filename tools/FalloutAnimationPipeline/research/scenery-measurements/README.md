# Measured station kits, fences and supports - 11 November 2026

The catalogue now contains **30 distinct vanilla STAT forms and 30 distinct model paths**. All were read from the installed Fallout4.esm and Fallout4 - Meshes.ba2. Their transformed vertices, root pivots and attached collision objects were inspected with installed PyNifly 29.1 in ordinary Python; no Blender, Creation Kit or game launch was used.

`candidate-measurements.json` and `train_scenery_catalogue.json` retain both record OBND and actual NIF vertex bounds. Measurements explicitly compose each geometry node's local transform and every parent. PyNifly's geometry `global_transform` omitted parents for the clean metal bench; the earlier claim that this bench was about 25% larger than its record bounds was incorrect and is withdrawn. Correct composed bench bounds are `[-56.280215,-29.138869,0.649975,56.280215,29.138869,71.061886]`. A fresh audit of all 30 candidates found no other difference greater than 0.01 unit. Existing default scenery output is deliberately unchanged; new fence/support placement uses measured vertex bounds and pivots. Collision-object presence is verified, but collision response and visual appearance in game are not.

## New options

```json
{"scenery": {"fences": true, "supports": true, "support_spacing_m": 12, "support_min_height_m": 2}}
```

Both new options default to false.

- Fences use the self-supporting SubFence02 panels along the platform's outer edge. Panels are not stretched, remain inside the platform footprint, ground their measured minimum Z, and skip panels that would overlap measured bounds of the shelter, bench, posts or signs. Platform ends stay open.
- Supports use SubPlatformCol02. The stage owner passes its explicit `ground_layout` result into `train_scenery.layout(..., ground=ground)`. Columns run from that flat floor to the centreline track underside, accounting for rail and sleeper heights. Crossing footprints are skipped. Columns outside the floor, outside the measured scale range, or wider than the sleeper span cause an actionable error. A different bridge kit is required beyond those limits.
- Support contacts are geometrical centreline contacts, not raycast-fitted structure or engineering analysis. Inspect contact on graded/banked track in CK. The system does not invent terrain heights, grade transitions, or bridge decks.

The active catalogue has the original shelter/bench/lamp/sign plus the measured fence and support. The remaining 24 entries are measured kit candidates; they are not automatically scattered into the world.

## Proof

The original three scenery tests and seven additional tests pass: exact default-layout compatibility with the saved pre-change source, 30 unique measured candidates and their hashes, all 30 native geometry bounds with complete parent composition, grounded non-overlapping fences, support floor/track contacts, crossing clearance and invalid-input/scale guards. `candidate-measurements-composed.json` retains the independent refresh. No live Data, user INI or load-order changes were made.

To refresh evidence without overwriting this report:

```powershell
& C:\Python314\python.exe research/scenery-measurements/measure_catalogue.py --output research/scenery-measurements/new-measurements.json
```

The refresh helper prefers any installed loose mesh override and records its source. Refreshing produces a new report; it does not silently rewrite the shipped catalogue.
