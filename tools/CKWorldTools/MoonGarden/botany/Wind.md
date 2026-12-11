# Cherry movement

Open `FloweringCherry.blend` and play frames 1–216 at 24 fps. Each of the eight scaffold branches turns at its attachment to the trunk. A second joint at the outer fork bends its sprays a little later. The same branch assignments drive both the flowering cards and the wood beneath them. The buried roots and main trunk stay at rest.

`wind.py` defines the angular amplitudes, timing and phase differences. The Fallout mesh contains a nine-second loop on 16 native transform controllers. These run on the animated tree reference independently of the player's screen-space falling petals. Collision stays attached to the fixed root. At the end of the loop, the last sampled pose coincides with the first.

From the Fallout 4 directory, rebuild the packed source and staged mesh, then reopen the NIF to measure the animated bounds and a camera-facing blossom on the first tree.

```powershell
$botany = 'Tools/CKWorldTools/MoonGarden/botany'
$blender = 'C:/Program Files (x86)/Steam/steamapps/common/Blender'
& "$blender/blender.exe" -b --factory-startup --threads 3 --python-exit-code 1 --python "$botany/tree.py" -- --mesh-only
& "$blender/5.2/python/bin/python.exe" "$botany/verify_wind.py"
```

`wind-readback.json` reports the emitted pose envelope in Creation Kit units. Its camera position is the eye point. `tree-inspection.json` describes the source bark and foliage surfaces before they are partitioned at the forks. `wind-inspection.json` describes the final native hierarchy.

## In-game observation

Start the garden's `playtest.py` with a fresh evidence directory and `--motion`. The usual session receipt temporarily installs the diagnostic PEX. Once `ready.json` appears, run `motion_capture.py <evidence directory> cherry` and `motion_capture.py <evidence directory> river` with the Texture Workshop Python environment. Both commands guard the game process identity and restore the camera. Each saves a still, a video, the observed in-game world transforms and a motion report.

The cherry measurement maps the native blossom vertex into world space over the capture and compares its excursion with the fixed trunk. The river measurement looks for a single identified petal before touchdown and during sustained positive downstream displacement at water level. To frame another view, pass `--camera x y playerZ yaw pitch --name Alternate`. Finish the session with its usual `finish` file to return the profile and remove the test PEX.
