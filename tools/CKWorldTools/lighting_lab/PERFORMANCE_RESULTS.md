# Installed performance patch — 2026-11-14

The stable FO4 Community Shaders v0.5.1 source now has two tested optimizations:

- Skylighting reuses FO4's identical cascade-shadow sample.
- Frames with zero gathered local lights clear the cluster grid and skip both build/cull compute passes.

Native object batching was restored with `bUseCombinedObjects=1` after the installed load-order and archive-name audit. The initial Goodneighbor view reduced deferred-prepass draw submissions from 1,146 to 425 per engine frame; exploratory FPS telemetry was about 33 to 64. Weather/time/activity varied, so this is not a controlled whole-game FPS result.

The skylighting GPU harness compared all output bytes across 21 native-volume cases. RTX 4060 Laptop timestamps save about 5% of the tested probe-update pass, around 0.06 ms. Empty-grid hardware regression tests pass output, resize/transition and binding-state checks. A live SafeHaven check confirmed thousands of empty-grid frames with no cluster skips or upload failures.

Upscaling and frame generation are explicitly inactive. Native resolution, shadows, textures, LOD, uGrids and the existing lighting effects retain their previous settings. All test launches use F4SE in visible borderless mode.

Source checkout: `C:\Users\taavi\source\fo4cs-performance`

Full evidence, reproducible GPU experiments, exact changed sources, runtime logs, limitations and rollback instructions:
`C:\Users\taavi\source\fo4-performance-work\README.md`

Installed binary SHA-256:
`e5e81f72a6cca3346078f81e907a2a53a7a9863fbf3a0e471d9ce7f86a22621b`

Installation receipt:
`C:\Users\taavi\source\fo4-performance-work\transactions\20261114-164351-b076da36\receipt.json`

The patch preserves the original CERemake archive/read path and FAP visibility metadata. Tile-culling hoisting was rejected after measured regressions; shadow caching remains deferred pending complete invalidation tracking.
