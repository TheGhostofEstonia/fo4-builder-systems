# FAP circular train demo

The user's original Blender train is preserved in `UserTrain-original.blend`.
It has a body, one sliding door and eight wheels. The source scene in the running
Blender session was not cleared or rescaled. `TrainDemo.blend` is the separate,
editable working demonstration.

## Open the installed demo

Enable both `FAPAnimationLab.esp` and `FAPTrainDemo.esp`, with the train plugin
after the lab. Restart Fallout 4, then enter:

```text
coc FAPtraintest
```

The COC marker puts the player on the first station platform. The train opens
its door at station 1 about one second after the cell loads. The nearby orange control box
restarts the lap. The circular route is centered at (-65,5000,0) game units in
the existing interior. The nine airport-floor references remain in the user's
lab plugin, unchanged. The train plugin overrides only the cell's lighting and
adds its own records/references; it does not replace the original lab plugin.

To see the additions in Creation Kit, reload the Data selection with
`FAPTrainDemo.esp` active and its two masters loaded, then open `FAPtraintest`.
The already-open CK session does not refresh its record database from a newly
installed plugin automatically. Save any of your own editor changes first.

## Route and timing (version 2)

- Radius: 100 m, using 70 game units per meter (7000-unit radius).
- Stations: thirteen, at 0,50,100,...,600 meters along the circle. Closing leg: 28.32 m.
- 101 route markers: one per station plus travel markers about every 6.25 m.
  Station markers use `XMarkerHeading`, travel markers `XMarker`. Each marker's
  linked ref is the next one; the last links back to station 1.
- Speeds: 8 m/s cruising. The first and last segment of each leg run at 2.4 m/s
  and the second and second-last at 4.8 m/s. Papyrus `TranslateTo` moves at a
  constant speed per call, so this stepped profile replaces the earlier smooth easing.
- Each station stop: door opens over 1.2 s, holds 3 s, closes over 1.2 s, then a
  0.6 s pause before departure.
- Estimated lap: about 217 s (139 s travelling). The real time depends on how the
  engine chains `TranslateTo` calls.
- Wheels rotate with sequences matched to the three speeds (one revolution per
  0.89 s, 0.45 s and 0.27 s for a 0.34 m wheel). Arrival plays `WheelsStop`, which
  returns the wheels to their rest angle.


## Export scale

The source body measured 12 Blender units long with metric scale_length=1:
12 meters. The exporter evaluates all existing object transforms and bakes
70 game units per source meter into temporary geometry. The NIF body is
840 game units long, and the references are placed at scale 1.0.

Do not multiply these exported NIFs by 75 again. The scale conversion is
explicit in `route.py` and `build_assets.py`. The authoring copy uses numeric
game units after conversion; the original source retains its metric dimensions.

## How playback works (version 2)

The train car is its own persistent reference (`FAPTrainDemoRef`, base
`FAPTrainDemoActor`, model `TrainCar.nif`). `FAPTrainController.pex` moves it:

1. On load it calls `SetMotionType(Motion_Keyframed)` so the car's collision moves
   with the reference, then waits one second and opens the door at station 1.
2. After the dwell it travels marker to marker with `TranslateToRef`. Travel
   markers are chained on `OnTranslationAlmostComplete`, so the car does not stop
   between them. `OnTranslationComplete` at a station marker starts the next dwell.
3. Door and wheels are NIF sequences started with `PlayGamebryoAnimation`:
   `DoorOpen`, `DoorClose`, `WheelsSlow`, `WheelsMedium`, `WheelsFast`, `WheelsStop`.
4. Every arrival writes `FAP_TRAIN|arrive|n|x|y|z|angleZ|time` to the Papyrus log.

Because the reference moves, its bounds, culling and cell attachment follow the
car. Version 1 kept one reference at the circle centre with a 7000-unit bound.

The collision is the body shell itself (one Havok compressed mesh on the
ANIMSTATIC layer): floor, walls, roof, the end openings and the doorway. The
door has no collision, so the doorway stays passable even when the door is
closed. Whether the engine carries a player standing inside or on the roof
while the car moves is the main thing to check in game.

Activating the car, or the orange control box at station 1, calls
`RestartRoute()`, which moves the car back to station 1 and starts again.


## Delivered NIFs

Installed under `Data/Meshes/FAPTrainDemo/`:

- `TrainCar.nif`: the moving train car: ten parts, door and wheel sequences,
  moving shell collision, BSX flags 3 (animated + Havok).
- `Train.nif`: standalone static ten-part train (unchanged).
- `CircularTrack.nif`, `Station.nif`, `RestartControl.nif`: unchanged.
- `TrainRouteDemo.nif` (version 1) is no longer used by the plugin. It stays in
  Data from the earlier install and can be deleted.


## Rebuild

From this folder, using the installed Blender and Python:

```powershell
& 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe' --background --factory-startup --python-exit-code 1 --python build_assets.py
C:\Python314\python.exe build_plugin.py
C:\Python314\python.exe validate_demo.py
& 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe' --background --factory-startup --python-exit-code 1 --python preview_export.py
C:\Python314\python.exe deploy.py
```

The asset build uses the preserved source copy and isolated PyNifly 29.1.0 under
`Tools/BlenderAutoCollision/reference`; it does not replace the live Blender
installation or save add-on preferences. It adds empty transform pivots rather
than a new character skeleton. These rigid-part NIF animations do not require
the FBX-to-HKX character converter.

`build_plugin.py` reads the user's current lab plugin, verifies the existing
cell identity, compiles the two Papyrus scripts, and writes only staging.
`deploy.py` first checks the exported keys/plugin links and verifies the lab
master has not changed since building. It backs up existing destination files
and plugin lists, installs its own files and verifies their hashes. Backups and
the precise installed-file list are recorded in `installation.json`.

## Verification and troubleshooting

`validation.json` (version 2) records native read-back of `TrainCar.nif`: the
DoorOpen/DoorClose sequences and their 1.05 m slide, the four wheel sequences and
their periods, the moving collision (compressed mesh of the body shell, layer 2
ANIMSTATIC, 96 triangles) and BSX flags. It also checks the plugin: the closed
101-marker linked chain, its radius error against the route, the thirteen station
markers, the train reference's link to the first marker, and the estimated lap
time. Compiled PEX headers are checked when the Papyrus compiler is present.

`preview_export.py` renders closed, open and travelling views of the exported car
at route markers. These are diagnostic renders of the file read-back, not game
screenshots.

Runtime test attempts encountered an existing F4SE startup error:
`AcousticOcclusionRD.dll` cannot find its Address Library file for 1.11.240.
A standard launch with the full mod list also stalled. An isolated standard
launch using only the lab and train plugin reached the main menu. `test_runtime.py`
uses the shared test-session harness: it backs up plugin lists and INIs, starts
the game into the FAPtraintest cell with only the lab and train plugins, and
restores those files after the game exits (`--recover` restores them after a
crash). It never loads an existing save. Let the train pass two stations before
quitting.

`test_runtime.py` parses the `FAP_TRAIN|arrive|...` lines the controller writes to
`Papyrus.0.log` and records arrival order, positions and timing in
`runtime-verification.json`; `test_runtime.py --log <file>` checks an existing log.
If that file is absent or reports playback unverified, do not interpret the
file/Blender checks as a successful in-game test.

Implementation reference: PyNifly's version-pinned
[NIF animation documentation](https://github.com/BadDogSkyrim/PyNifly/blob/V29.1.0/NIF_ANIMATIONS.md).
The game's installed ObjectReference.psc documents PlayGamebryoAnimation.

## Version 2 status (29 October)

Built and read back: `TrainCar.nif` sequences, door travel, wheel periods, the
collision body and layer, all 101 route markers, the closed linked-ref chain and
the train's start position (`validation.json`).

Not yet verified in game: that `TranslateTo` carries the car smoothly at these
speeds, that keyframed collision carries a player standing in the car, and how
the engine combines the door and wheel sequences. Run
`C:\Python314\python.exe test_runtime.py`, wait for two station stops, quit the
game, and read `runtime-verification.json` for the logged positions.

The earlier launch failure came from `AcousticOcclusionRD.dll`, an F4SE plugin.
The test profile starts `Fallout4.exe` directly, so F4SE plugins are not loaded
and that DLL cannot affect this test. The DLL loads its own `f4rd-runtime.bin`
database and falls back to the Address Library; it needs an update from its
author for 1.11.240 if it fails under F4SE.
