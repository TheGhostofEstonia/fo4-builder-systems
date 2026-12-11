# Live lighting validation — 14 November 2026

The isolated room, material audit and capture/compare path were exercised in
Fallout 4 1.11.240 through F4SE at 1920×1200, borderless. The final configuration
enables ScreenSpaceShadows, Skylighting and LightLimitFix, with PerformanceOverlay
and CSEditor. RenderDoc is installed and its runtime activation was verified;
capture instrumentation was disabled for both timing runs and remains opt-in.

## Problems found and fixed in the live check

- The ceiling was higher than the vanilla wall asset. Its height now comes from
  that asset's bounds; the lights were moved inside the room.
- All five generated panels initially rendered with missing-texture colors.
  Native backslash paths in their NIF shader material links fixed binding. NIF
  readback now checks the exact link, and the audit warns about forward slashes
  at this native binding boundary. Texture-path normalization inside the general
  asset resolver is deliberately separate.
- PresentMon 2.6's output uses names such as `MsGPUBusy` and `MsBetweenAppStart`.
  The summary reader now recognizes those names and retains valid zero-busy
  samples. It records the source CSV column with each metric.
- Trace elevation initially disturbed the view and opened the pause menu. That
  sample is marked **rejected**, and comparison refuses it. The clean runs used
  a 60-second preparation delay and a fresh native launch after consent.

The matte, gloss, normal-detail, emissive and alpha-test panels were observed
rendering correctly. This establishes material binding and a stable test scene,
not physically calibrated reflectance or full shadow-quality validation.

## Matched timing runs

One 30-second warm run per configuration, same camera and assets. The baseline
kept Community Shaders diagnostics loaded but disabled the three added lighting
features. Both runs excluded RenderDoc instrumentation. Only the Community
Shaders configuration differed; game binary, ESP/ESM load order, F4SE binaries,
game preferences and other captured settings matched.

| Metric | Lighting disabled | Lighting enabled |
|---|---:|---:|
| Captured frames | 4,306 | 4,298 |
| Median interval between presents | 6.9592 ms | 6.9447 ms |
| p95 interval between presents | 8.0064 ms | 7.4892 ms |
| Median CPU frame interval | 6.9590 ms | 6.9478 ms |
| Median CPU busy | 1.1662 ms | 1.1981 ms |
| Median GPU busy | 6.9599 ms | 6.9191 ms |

Both runs sit near the existing 144 FPS cap. The small differences in this single
pair do not establish an optimization win. This interior has no full-sky probe
updates or transparent effects/water workload, so it does not measure the
important exterior/forward workloads of Skylighting and LightLimitFix. Frame
metrics are not individual lighting-pass timings. Native CK preview parity was
not tested.

Evidence:

- [Lighting enabled, observed view](runs/live-validation/lighting-enabled-after-trace.png)
- [Baseline, observed view](runs/live-validation/lighting-disabled-after-trace.png)
- [Machine-readable comparison](runs/live-validation/comparison.json)
- [Enabled capture](runs/capture-20261114-154618-162956/manifest.json)
- [Baseline capture](runs/capture-20261114-154933-ef871d/manifest.json)
- [Latest audit](runs/audit-verified-room/report.html): 37 asset dependencies,
  three lights, zero findings.

Raw CSVs, settings snapshots and hashes are beside each capture manifest.

## Final state

The temporary lighting baseline and `sStartingConsoleCommand` transactions were
rolled back. All three lighting features are enabled again. Eight backed-up
rolling-save files matched their pre-test copies; none needed restoration.
The save copies remain under
`C:\Users\taavi\Documents\FO4LightingResearch\2026-11-14\save-backup-live-test`.

The native startup-console experiment successfully entered the room without
depending on injected game keys. That temporary setting was removed, so normal
F4SE launches return to the menu. [Restoration record](runs/live-validation/restoration.json).

Forty CKWorldTools tests passed after the changes. The earlier two mesh-paint
delivery tests passed with the game closed. The refreshed capture GUI was
visually checked, including elevation consent and preparation-time controls.
