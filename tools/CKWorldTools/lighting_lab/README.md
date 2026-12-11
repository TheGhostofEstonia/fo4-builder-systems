# CK World Tools Lighting Lab

**Live validation completed:** material binding, room geometry and matched frame
captures were checked in game. See [results and limits](LIVE_RESULTS.md).

Open **Tools/CKWorldTools/Launch Lighting Lab.cmd**, or click **Lighting Lab** in
the existing standalone CK World Tools editor. The native CK bridge does not
need rebuilding for the standalone pages. The application includes audits,
test captures, fixture/room authoring and interior probe baking. Native CK
inspection/history uses a separate version-guarded bridge. Heavy work stays off
the UI thread.

## Installed on 14 November 2026

- `CKWLightingLab.esp`: a new, isolated interior with vanilla room collision,
  five owned material comparison panels, three lights, and a COC marker.
- Panels, left to right: matte, gloss, normal detail, emissive and alpha test.
  The middle light casts shadows; the two outer lights do not.
- Community Shaders **v0.5.1** and DearModdingUI **v0.2.2**, from their official
  release packages. Enabled features: ScreenSpaceShadows, Skylighting,
  LightLimitFix, PerformanceOverlay and CSEditor. RenderDoc is installed and
  was verified active, then disabled for normal performance comparisons.
- Fallout4Prefs display mode changed to borderless, preserving 1920×1200.
  Continue launching with **f4se_loader.exe**. Upscaling, frame generation,
  screen-space GI and other unlisted features remain inactive.

The renderer packages and authoring tool are separate: the audit and test room
also work without Community Shaders. Renderer feature loading is evaluated at
startup; after changing feature activation, restart through F4SE. DearModdingUI
uses **End** to open its menu. Cold shader compilation can delay menu buttons;
check the compilation window/log before treating it as a loading deadlock.

## Fixture assemblies and room presets

Use **Fixture and room presets** to save a lighting project, choose a neutral,
warm or night room, and add warm, cool shadowed or green fixtures. A fixture is
one authored assembly: an emitter material/mesh, companion native light and
optional interactive switch. Positions and radii use game units. Emission color
and native light RGB share the same authored color; physical energy/exposure
equivalence still needs calibration.

**Apply JSON edits**, **Undo** and **Redo** operate on whole project actions.
**Build and stage** compiles real Papyrus, creates a separate owned ESP and
validates NIF/material/record readback. **Publish** requires the game and CK
closed and keeps a rollback receipt. Existing game forms are not overridden.
Project undo is separate from the experimental native CK record history.

The optional `cue` project member selects fixture IDs and an ordered sequence
of `{ "at": seconds, "enabled": true/false }` steps. Its control can start or
cancel the sequence; `auto_start` runs it once on first load. The native fade
operation controls both lights and emitters. `restore_on_finish` restores
still-owned references; foreign changes are preserved. The demo's five timed
steps have run in game. This is not an RGB animation or cinematic director UI.

## Coverage and brightness provenance

After an audit, enter a Z slice and open **Coverage and brightness provenance**.
The interactive map counts potentially overlapping light spheres and shadowed
lights. Click a point to inspect candidate lights, radii, RGB, inherited ambient
and linked material sources. JSON accompanies the view. These are authoring
proxies: the map does not measure shadow occlusion, exact spotlight cones,
final HDR brightness or per-region GPU cost.

## Authored interior diffuse probes

**Interior probes** runs a saved Blender scene in an isolated background
process. Enter the origin in that scene's world units; its XYZ axes must agree
with the exported FO4 room. The baker renders six linear HDR Cycles views and
integrates native radiance SH2 with solid-angle weighting. It never saves the
source scene. AgX/Filmic previews are not used as lighting coefficients.

The completed bake fills **Bake JSON**. Enter an exact `0xLocalID~Plugin.esp`
CELL key and **Stage interior profile**; the resulting plan fills **Publish
plan**. Publication validates the saved interior, bake/source hashes and existing
file ownership. Close CK and Fallout 4 first. The profiles do not enable a
renderer feature automatically. Before an F4SE test launch, use:

```toml
[features.ImageBasedLighting]
load = true
enabled = true
[features.ImageBasedLighting.settings]
authored_interior_only = true
[features.DynamicCubemaps]
load = false
```

This bounded mode supplies **one uniform diffuse ambient per exact player
interior CELL**, with no recurring cube capture or SH projection. Unmatched
cells and exteriors receive no authored contribution. Adjacent geometry visible
through a portal shares the selected coefficients: this is not a spatial probe
grid, authored reflection system or wall-visibility solution. Dynamic Cubemaps
must be unloaded because its current specular integration shares an IBL flag.
Blender/native light-energy calibration remains an art-validation step.

Real Cycles uniform-radiance integration, production half-float upload and
native shader evaluation have been checked. The exact-cell mode, zero recurring
projections, fallback behavior and loaded-cell resolution were observed
in F4SE. The uniform/black SH edge case is fixed analytically; nondegenerate
original/new shader outputs matched on both tested GPUs.

## Runtime measurements and environment control

The installed local DevBench host binds only `127.0.0.1:8930`. Its general game,
console, input and Papyrus mutation tools are off outside disposable tests.
CS Remote Control adds `communityshaders.inspect` budget measurements and leased
`communityshaders.scene` time/weather scopes. Budgets report stale, missing and
warming measurements without changing quality. Scopes restore still-owned
fields on release/expiry; load or cell changes discard old scene state.

Detailed contracts live in the renderer source checkout:
`features/RemoteControl/BudgetDiagnostics.md`,
`features/RemoteControl/SceneControls.md`, and
`features/IBL/AuthoredInteriorProbes.md`. Restore, expiry, refused-input,
isolated-save reload and cell-travel checks have run against the installed DLL.
The normal player save directory remained unchanged.

Source packages:
[Community Shaders v0.5.1](https://github.com/northaxosky/fallout4-community-shaders/releases/tag/v0.5.1),
[DearModdingUI v0.2.2](https://github.com/Dear-Modding-FO4/DearModdingUI/releases/tag/v0.2.2),
[PresentMon v2.6.0](https://github.com/GameTechDev/PresentMon/releases/tag/v2.6.0).
Downloads are retained at
`C:\Users\taavi\Documents\FO4LightingResearch\2026-11-14\packages`.

## Audit a cell

Enter its CELL editor ID, such as `CKWLightingLab` or `FAPAnimationLab`, and
click **Audit cell**. Ambiguous names require the report's canonical
`owner-plugin|local-ID` identifier. Reports are HTML and JSON under `runs`.

The audit follows installed DLC/CCC files, enabled plugins and declared masters,
remaps file-local FormIDs, and reads the winning records. It reports the CELL
override chain, lighting template/image-space links, inherited lighting values,
placed lights, sphere overlap and base-model NIF/material/DDS dependencies.
Deleted references and references moved out by a later override are excluded.
Paths and every plugin are recorded with hashes.

It reads saved on-disk state. Unsaved CK edits, runtime weather selection,
script-driven activation, image-space modifiers and material swaps need native
inspection. Sphere overlap is an authoring proxy, not GPU milliseconds or
occlusion. Asset candidates include archive provenance; virtual mod-manager
files must already be deployed. No files are repaired automatically.

The archive extractor uses the current CERemake source build when available,
then the installed `ce.exe`. This installation's older CLI cannot decode all
repacked chunks, while the verified current source build can. The runtime
CERemake plugin was not changed by this work.

## Enter the test room

Start from the main menu's console for a disposable test session. If entering
from existing gameplay, first make a separate named save and wait for saving to
finish. Quitting Fallout 4 can create an ExitSave even without a manual save;
load your gameplay character/save explicitly after testing. In the console run:

```text
bat CKWLightingLab-enter
bat CKWLightingLab-wide
```

The first command enters the room and fixes game time. Other fixed viewpoints:

```text
bat CKWLightingLab-materials
bat CKWLightingLab-shadow
```

Close the console, leave the view still, and let streaming/temporal effects
settle before capturing. The fixture uses a small cell with PreVis disabled;
it is a diagnostic scene, not a representative full-world benchmark. It has
no navmesh. Existing game records and gameplay saves are not overwritten by
the publisher.

## Capture and compare

**Windows permission requirement:** this account's first PresentMon trace was
denied ETW access. The GUI's administrator-access checkbox or the CLI's
`--elevate` option requests Windows consent for the trace process only; approve
that prompt manually, then focus the game. Alternatively run the capture
command from an elevated terminal. The tool does not change Windows group membership or security settings. The
in-game F10 performance overlay is available independently of PresentMon.

RenderDoc **1.47** is installed portably at
`C:\Users\taavi\Tools\RenderDoc_1.47_64`. The first CS launch could not find a
RenderDoc runtime; that dependency and its configured `dll_path` are now fixed.
The DLL loaded successfully in the restarted game and its feature became active.
Its viewer is
`qrenderdoc.exe` in that portable folder. Enable capture instrumentation only
when needed, and keep its state identical during performance comparisons.

Set the label and matching view on **Frame captures**. **Capture warm run** waits
the selected preparation time after consent (15 seconds by default), then
records thirty seconds of PresentMon data. Return to the game, close its pause
menu and apply the view before recording starts. The portable executable is
preselected on this installation. The CLI also accepts `--delay`.

Each capture saves settings, executable/plugin hashes, raw CSV, diagnostic log,
and median/p95 metrics for the dominant swapchain. GPU availability depends on
ETW access. A failed capture retains a failed manifest instead of reporting
success. Captures do not automatically move the camera, clear caches or change
features. Apply the declared view first. For a cold run, restart into a declared
cold state; the label alone does not establish cache conditions.

Use **Compare two captures** with their `manifest.json` files. View, duration and
cache-state labels must match. Settings changes and plugin differences are
reported. Frame metrics are not individual lighting-pass timings; use the CS
performance overlay/RenderDoc for pass attribution. Existing frame caps can hide
FPS changes. Do not interpret the controlled room as an open-world speedup.

## Command line

Run from `Tools/CKWorldTools` with `C:\Python314\python.exe`:

```powershell
python -B -m lighting_lab audit CKWLightingLab
python -B -m lighting_lab audit FAPAnimationLab --no-assets
python -B -m lighting_lab stage
python -B -m lighting_lab publish '<build>\plan.json'
python -B -m lighting_lab capture baseline --presentmon 'C:\Users\taavi\Documents\FO4LightingResearch\2026-11-14\packages\PresentMon-2.6.0-x64.exe' --view wide --elevate
python -B -m lighting_lab compare '<before>\manifest.json' '<after>\manifest.json'
python -B -m lighting_lab diagnostics '<audit>\report.json' --height 100
python -B -m lighting_lab room new room.json --id MyLightingRoom
python -B -m lighting_lab room stage room.json
python -B -m lighting_lab room publish '<room-build>\plan.json'
python -B -m lighting_lab probe bake room.blend --origin 0 0 100 --resolution 64 --samples 64
python -B -m lighting_lab probe stage '<bake>\probe.json' --cell '0x800~MyLightingRoom.esp'
python -B -m lighting_lab probe publish '<probe-stage>\plan.json'
```

Stage/publish are separate. Publication checks closed game/editor processes,
staged hashes, destination ownership and master identity. Rebuilding never
publishes implicitly. The renderer stage command verifies the exact reviewed
package hashes and rejects unsafe ZIP paths. Existing edited or unowned files
are refused.

## Revert

Close both CK and Fallout 4. These receipts retain the original plugin lists,
display settings and replaced files. Rollback refuses to overwrite later edits.

Renderer installation:
`Tools/CKWorldTools/install-history/20261114-145518-6101d24f/receipt.json`

Fixture installation:
`Tools/CKWorldTools/install-history/20261114-144837-3a64c851/receipt.json`

```powershell
python -B -m lighting_lab rollback '<absolute receipt.json path>'
```

An additional RenderDoc portable/configuration transaction is recorded in
`renderdoc-install-result.json` beside this guide. Revert it first, then the
renderer, then the fixture if removing all three. If the game has updated
the CS configuration or preferences since installation, rollback intentionally
refuses to destroy those edits; preserve them and compare against the receipt's
`.before` backups. Generated caches can remain outside the installed files.

## Verification and limits

The CKWorldTools suite passes **40 tests**, including new master remapping,
winning inheritance, moved/deleted references, parser boundary checks,
swapchain separation and display-mode guards. The two existing mesh-paint
delivery tests passed while the game was closed. A later repeat was correctly
refused by their publication guard while the game was running. The installed fixture has **37 resolved asset
dependencies and zero audit findings** in the first complete asset audit.
The shared plugin reader now filters before copying/decompression and uses a
read-only map, avoiding unnecessary inflation during selected-record scans.

The live checks found and fixed missing material binding and the ceiling/wall
height mismatch. The panels now render correctly, and two matched 30-second
captures completed after Windows trace consent. Both runs remained near the
144 FPS cap; this does not establish a speedup or a whole-world performance
result. RenderDoc initialized successfully and remains disabled outside capture
sessions. The temporary native test startup was removed, lighting was restored,
and the backed-up rolling saves were unchanged. Native CK preview parity and
exterior/transparent-heavy performance remain outside this acceptance run.
See `verification.json` and [the live results](LIVE_RESULTS.md) for the evidence.
