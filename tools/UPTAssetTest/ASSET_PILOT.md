# UPT static asset pilot

Run these commands from the Fallout 4 directory with Python 3.11 or later. They use the installed `Data/000UPT_AssetTest.esp`. The similarly named ESP in this tools directory is an older backup.

## Resolve a placed asset

    python Tools/UPTAssetTest/asset_pilot.py trace UPTGAZ51Civilian

The JSON identifies the hall, static, placement, transform, installed loose NIF and SHA-256. FormIDs in this output are file-local. The first byte can change at runtime.

For a new loose static, select a clear, floored bay in CK and get the mesh bounds from the export in **game units**. Close editors using the ESP before registering it. Run `asset_pilot.py register --help` for the six bound and three placement arguments. Registration backs up the installed plugin and compares earlier records and group membership before replacing it. An existing static can have several placements. Use its placed EditorID with `--reference` when generating a probe or running a live drop.

## Inspect the editor view

Open the installed plugin as the active file in Creation Kit. From this Fallout 4 project, Codex can call `ck_editor_status`, `ck_frame_reference` with the plugin, interior cell and **placed** EditorID from the trace, and `ck_capture_view` with the expected cell. Inspect the returned PNG before recording a visual finding. The project registers these tools in `.codex/config.toml`. A chat whose tool list predates registration can run the same operations directly:

    python Tools/CKWorldTools/editor_view.py status
    python Tools/CKWorldTools/editor_view.py frame 000UPT_AssetTest.esp UPTAssetTest UPTGAZ51CivilianRef
    python Tools/CKWorldTools/editor_view.py capture gaz51-editor.png --cell UPTAssetTest

Capture requires a visible, undocked Render Window. For a material check in a dark cell, supply `inspection_light=true` to `ck_capture_view`, or add `--inspection-light` to the capture command. It briefly turns on Bright Light and turns off Fog, then verifies that both settings were restored. CK's selection overlay can still tint the model. The CLI writes to a new PNG path for each capture.

These commands use the editor's native panes. The general Codex computer-use helper can stay subscribed to CK's Windows accessibility provider between screenshots. If loading slows again, compare the same editor action in the same CK process with that helper disconnected. The CKWorldTools client snapshot identifies connected providers' clients. A responsive idle window alone does not measure a cell load.

## Measure player collision

Enter the hall from the main menu with `coc UPTAssetTest` in a disposable session. Run one probe at a time, with normal player collision and gravity enabled. Choose a level floor point clear of other objects, an asset point above the surface of interest, and a release height safely above both. XY offsets use world axes relative to the reference, including for rotated assets.

    python Tools/UPTAssetTest/asset_pilot.py probe UPTGAZ51Civilian --point 0 135 --floor -165 135 --height 215

Execute the printed Papyrus command in the game console, then close the console and stand still. The installed `Data/Scripts/UPTAssetPilot.pex` samples both positions twice, restores the starting position, and shows the measured heights and horizontal drift. The height difference tests support at that point. A separate walk with a moving clear-floor control tests whether a wall stops forward movement.

For an automated report, use a running test session with DevBench on localhost port 8930, the CKWPhysicsProbe inspection extension, console actions enabled, and Papyrus user logging enabled. These diagnostics are temporary on this installation. The regular console probe above works without DevBench. With gameplay unpaused, run:

    python Tools/UPTAssetTest/live_drop.py UPTGAZ51Civilian --point 0 135 --floor -165 135 --height 215 --expected 79 87 --out bed-run.json

The runner checks the live model against the installed plugin, sends one probe, and waits for a new matching game log. It writes the actual samples, reference identity, NIF hash and result, then prints a one-line summary. Exit code 2 means the measurement fell outside the limits. The example band is based on the measured civilian cargo bed. Choose a new band for each new surface. Supply `--log` if the profile writes Papyrus logs elsewhere.
