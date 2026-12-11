# GAZ-51 drive

The drivable civilian GAZ-51 is parked in Sanctuary Hills, about nine metres east of the settlement center marker, beside the ruined houses. Launch Fallout 4 through F4SE and approach the left door. The playable truck is a separate reference from the truck shared by the GAZ-51 quests.

## Driving

| Action | Key |
| --- | --- |
| Sit at the wheel | Aim at the painted driver’s door or its window and press Activate (default E) |
| Drive forward / reverse | W / S or Numpad 8 / 2 |
| Steer left / right | A / D or Numpad 4 / 6 |
| Brake | Space or Numpad 5 |
| Open or close the passenger door | Numpad 7 |
| Switch between cab and chase view while driving | Numpad 9 |
| Park and step out at the driver’s side | Numpad 0 |

Keypad controls work with Num Lock on or off. Press Activate once at the driver’s door. The door opens in third person, the player steps onto the running board, takes the steering wheel, and settles into the driver seat, and the camera returns to the cab as the door closes. The first throttle input starts the motor and restores normal world collision if global no-clip (TCL) is on. The camera stays attached to the driver, and the view toggle is available while parked. After standing, the driver steps clear of the chassis.

## Vehicle and assets

The standalone plugin is `UPTGAZ51Drive.esp`. The truck and its furniture reference have local FormIDs `000801` and `000803`. `build_mesh.py` exports the civilian production Blender scene through the installed Texture Workshop and PyNifly pipeline. It groups the original mesh around two door hinges, the steering column and four wheel assemblies. The windshield uses a dedicated blended material. The seat uses a vanilla sitting animation. The 1.70 m wide by 1.56 m high activation area follows the driver’s door when the truck is parked again.

`vehicle.cpp` controls the dynamic Havok chassis. The forward motor limit is 70 km/h. Motor speed, steering and yaw come from `drive_model.h`, which `build.cmd` checks with `test_drive_model.cpp` before every plugin build. Level-ground driving is unchanged. Gravity along the road grade (the chassis pitch) slows a climb, and a climb steeper than about 16° stalls and rolls back. Off throttle, the truck holds on gentle slopes and rolls on steep ones, and the brake holds it on any slope it can stand on. Tyre grip limits the lateral acceleration to 6.5 m/s², so full lock understeers at speed. The trace CSV records `grade` and `sliding`. Each wheel independently samples the surface. The controller damps chassis height changes. The parked chassis blocks pedestrians, and the moving chassis collides with terrain and solid obstacles. Wheel spin follows measured truck motion, including reverse. The rear dual tires on each side share a hub. The controller reads the keyboard and targets the local Fallout 4 1.11.240 F4SE runtime. The truck uses the civilian GAZ-51 materials and textures already installed on this machine.

## Rebuild and verify

Run these commands in this project folder with Fallout 4 closed.

```powershell
.\Build.ps1
python drive_test.py
python drive_test.py --road
python install.py
```

The build produces the articulated meshes, material, ESP, Papyrus scripts and F4SE DLL in this project’s Data directory. The test starts its own Fallout 4 session with a disposable save directory, aims at the door, presses the activation and driving keys, measures the chassis and rendered wheel nodes, and takes screenshots. It restores the prior game profile and test files on exit. The separate road test uses a disposable copy of the vehicle plugin with a level track and wall. It measures pedestrian contact, elapsed time over a measured distance, vertical travel, and how far the truck moves while the driver holds the throttle against the wall. Each run writes its measurements to `test-output`.

The installer publishes only files whose hashes match a passing game test and enables the plugin. Its receipt under `install-history` can be passed to the animation pipeline’s `installation.rollback` to restore the previous files and load order.

## Driver animation

Open `GAZ51Driver.blend` to edit the boarding and steering actions on the Fallout 4 human rig. The scene includes the truck's running board, bench, dashboard and handwheel. The climb reaches its seated pose at 2.5 seconds and holds it during the furniture handoff. The clip and the seated actor share the same root at the seat marker. The steering action samples the full handwheel travel. One hand stays on the rim while the other changes grip at larger angles.

`Build.ps1` runs `author_driver.py` to regenerate the Blender project, entry FBX and C++ steering samples from the choreography. Edit that script for reproducible changes, or save hand edits to a separate Blender file before rebuilding. `pack_driver.py` compiles the entry FBX to the HKX used by the truck's boarding idle (local FormID `000804`).

When the wheels lose contact, Havok carries the chassis through the fall. After a sustained drop, the drive controller waits for two loaded wheels and a settled vertical speed before taking over again.
