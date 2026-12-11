# Carrying, driving and passenger experiments

These are opt-in experiments. Staging and compiling do not prove that Fallout 4 carries a rider, accepts a moving furniture seat, or supports a train creature. No source in these tools changes the user's Metro plugin.

## Controller repair after the live comparisons - 13 November

Live tests stopped at the user's request. User observations: standing/jumping are normal in QASmoke, in FAPtraintest without the carrying plugin, and with a cell-only override. The pull-down occurs with the probe package, including its stationary concrete variant. The copied CELL payload is identical to the source. The responsible interaction remains narrowed to the added probe references/scripts; a specific gravity or water cause has not been proven.

Controller revision 2 removes runtime SetMotionType entirely, removes the player teleport from the platform controller, and refuses to snap an occupied platform back to its origin. Motion state belongs to the NIF. Loading/detaching an idle probe no longer plays an animation or stops translation. A queued/starting/running state and cancellation generation prevent duplicate starts and resurrection after a latent native animation call. The separate startup quest makes at most one player placement, after both player and target 3D are loaded; lost 3D after placement cancels instead of teleporting again. The session owns loading the cell.

Native-reference studies now initially disable the unrelated generated baked deck, making the native control independent. Older study packages remain archived, but playtest refuses them until restaged with controller revision 2. Their old PEX files do not acquire these repairs automatically. ChangeMotionType remains declared only for old VMAD compatibility and no longer changes physics.

The solid concrete revision is staged outside Data at `object-projects/carry-study-20261111/build/carry-package-BlockFixed13/study.json`. It is compiled/package-checked, **not installed or game-verified**. No further game launch is authorized by the current instruction to stop live tests. Source fixes do not establish that the pull-down is resolved in-game.

## Current test launcher - 13 November 2026

Use `python carrying.py playtest STUDY_JSON --output NEW_FOLDER`. It installs only the staged package, monitors the selected probe, archives fresh logs, restores the profile and reverts the package after the owned game exits. Arrange human participation before testing; existing authorization to rerun remains valid. No-input attestation is never inferred automatically.

When the matching F4SE runtime, Address Library and HighFPSPhysicsFix are already installed, carrying playtests now launch through F4SE with **only HighFPSPhysicsFix.dll** enabled. The other F4SE plugin DLLs are temporarily renamed under the existing session journal and restored by hash. Nothing is downloaded. `--physics-fix` requires this runtime; `--vanilla` deliberately bypasses it for a baseline. Other test_session callers retain their existing launch behavior.

The direct launcher bypassed the installed loading/physics fix while retaining `iFPSClamp=60` and VSync settings on a 144 Hz display. For the identical SupportMarker13 package, launch-to-startup-quest time was 189.49 seconds directly, then 12.23 and 11.33 seconds with only the fix enabled. These are startup timings, not measured loading-screen durations. Fresh F4SE/fix logs are archived in `test-output/support-followup-20261113/physics-fix-marker` and `physics-fix-repeat`; both profiles and all eight temporarily disabled DLLs were restored.

`--manual-retry` holds the game open for two minutes after an explicit failed automatic support check, allowing the user to activate the deck with E. The failure remains in the report: a mixed automatic/manual diagnostic cannot certify carrying.

Entry is still unresolved. Runtime traces confirm the requested Z=133 reaches the scripts. MoveTo, absolute SetPosition and a separate marker actually positioned at Z=133 all leave the player initially reporting Z=0 in these tests. The rider subsequently falls below the test deck. This is not evidence of a swapped axis or a successful ride. See `research/support-startup-20261113/README.md` for comparisons and continuation.

## A2: measured carrying comparison

`carrying.py build NEW_FOLDER` creates a tiny open deck, then builds one 44-second shuttle NIF with keyframed collision and Loop/Parked sequences. It uses a background Blender process and never touches an open scene. The same NIF is used by both cases:

- Baked: the reference stays still while the NIF's collision node moves.
- Reference: the NIF stays in its Parked pose while the reference follows a sampled TranslateTo shuttle.

`carrying.py stage PROJECT SOURCE_ESP --cell FAPtraintest` creates a new staged package and a `study.json` with exact coordinates. It does not install or launch anything. An existing package is never overwritten.

Built source: `object-projects/carry-study-20261111/carry.project.json`.
Manual package: `object-projects/carry-study-20261111/build/carry-package/package/package.json`.
Automatic A package: `object-projects/carry-study-20261111/build/carry-package-CarryAutoA/package/package.json`.

Install through `asset_package.py`, and launch only through `test_session` so its profile journal restores the user's INIs and load order. Arrange participation before a live run, respecting existing permission to rerun.

Manual cases require looking down at the deck and activating it. A three-second delay lets the rider stand still. Case A stands at XYZ 12000,-10000,20; B at 12840,-10000,20. The comparison runs for 60 game seconds and should cover acceleration, cruising, braking and return travel. Do not move or open menus during measurement.

The optional `--auto-case baked` or `--auto-case reference` assigns AutoStart to exactly one case in a fresh uniquely named package. It places the player on the deck once, waits for 3D, records load/animation-acceptance status and starts without activation. It never disables player controls. Auto packages use a different output folder, preserving the manual package.

Analysis:

```powershell
python carrying.py analyze PAPYRUS_LOG PROJECT CarryStudyReference --study STUDY_JSON --no-movement-input
python carrying.py analyze PAPYRUS_LOG PROJECT CarryStudyBaked --center 12000 -10000 0 --no-movement-input
```

For auto A, use case `CarryAutoABaked`. The log prefixes are `FAP_CARRY_STATUS`, `FAP_CARRY`, `FAP_CARRY_ERROR`, `FAP_CARRY_UNSUPPORTED` and `FAP_CARRY_END`. Before motion or sampling, the study checks the settled rider against the per-case expected stand height (20 units above origin for the generated deck, with 10 units of downward tolerance). If already below that threshold, it cancels the study and logs `FAP_CARRY_UNSUPPORTED` with the actual and expected heights. This reports missing initial support rather than recording a meaningless ride.

The optional `--study STUDY_JSON` selects the exact staged coordinates and includes the authenticated packaged model SHA-256 for the model-specific driver gate. Reference mode compares actual reference and rider positions. Baked mode can only compare the predicted NIF pose with the rider. Reports include duration, sampling continuity, drift, downward separation, phase maxima and no-input attestation. Equal game timestamps caused by Float quantization are allowed; real timestamps must increase. A numeric candidate requires at least 30 seconds, more than 100 units of platform travel, no sample gap above one game second, drift at most 10 units, and no downward separation over 35 units. Collision and general passenger transport remain explicitly unverified.

## B4: reference-driven controller candidate

```powershell
python train_driving.py PROJECT NEW_OUTPUT --experimental
```

This writes and compiles a train script and a generic cab-lever script, plus `driver.json`. It does not create or install an ESP. A normal build requires `--carrying-report REPORT` from an observed reference-mode pass with no-input attestation. Experimental mode is for an unoccupied test candidate until carrying is measured.

The controller has three power notches, coast and brake, a requested next-station stop, bounded acceleration/braking and a fail-safe red-boundary position clamp. It interpolates a route marker chain, keeps yaw continuous and calls DoorOpen/Close and four wheel-speed sequences. The current candidate is planar and unbanked, starts at local XYZ zero facing +Y, and stops at the route end. It does not yet reverse or loop automatically. At most 128 route markers and 128 red windows fit the script arrays.

The existing `Tools/FAPTrainDemo/assets/TrainCar.nif` contains DoorOpen, DoorClose, WheelsStop, WheelsSlow, WheelsMedium and WheelsFast, with XY origin zero. It lacks FAPObjectParked; set the new `ParkedSequence` property to an empty string when using that asset.

Integration owned by the caller:

1. Attach the generated driver script to the car reference and supply OriginX/Y/Z.
2. Place cab activators with the generated lever script, Vehicle pointing to the car; RequestStop false cycles power/brake, true requests a platform.
3. When sharing a route with baked timetable trains, their controller must call `SetScheduleEpoch(days)` on the driver when the baked cycle starts/resynchronizes. Red windows reuse `object_route.signal_states`; unsynchronized signals fail closed.
4. Supply a car NIF with the matching door/wheel sequences and validate its collision with a rider. Source/compile checks do not establish this.

Current compiled candidate: `test-output/driven-train-20261111-03/driver.json`.

## B4 staged unoccupied demo

`driven_project.py PROJECT SOURCE_ESP NEW_OUTPUT --experimental --startup-quest` now produces an audited asset package, not just scripts. The current sample is `object-projects/driven-demo-20261111-bounds/package/package.json`, with `driven-plan.json` beside its Data folder; the earlier uncorrected-bounds sample is preserved as history. It reuses the existing TrainCar/RestartControl NIFs, checks required sequence names, compiles scripts, places four distinct Power/Coast/Brake/NextStop controls and binds a persistent marker chain to the driver. The new optional startup quest places the player beside the controls to force the car's actual cell to load; it does not power the train automatically.

The sample is unoccupied and not game-verified. A nonexperimental package also requires carrying evidence identifying the exact vehicle model SHA-256. Boarding bindings are explicitly refused while no moving-seat pass exists. Neither default staging nor package construction writes to live Data.

## Startup and static-root carrying candidates

`carrying.py stage ... --identifier NEW_ID --auto-case baked --startup-quest` uses a tiny start-enabled quest, derived from vanilla SystemPowerArmorQuest, to MoveTo/activate the actual reference after loading. This is separate from the original manual and native AutoStart packages.

`--auto-case reference --startup-quest --reference-model Tools/FAPTrainDemo/assets/TrainCar.nif --reference-stand-height 82.313720703125` stages a separate B case with the existing car's root-static collider and no Parked sequence. The current guarded candidate is `object-projects/carry-study-20261111/build/carry-package-CarryStaticBounds/package/package.json` (case `CarryStaticBoundsReference`); `guard-verification.json` confirms source/archive/fresh-PEX identity, composed reference bounds and matching placement/guard/startup heights. TrainCar's rendered inner floor is Z=77.313721 above the reference origin; the requested stand height is that floor plus 5 units. This is based on mesh/source collision evidence and still needs a runtime support test. A custom reference model requires an explicit finite measured `--reference-stand-height`; the old 20-unit placement is invalid for this car. The earlier `carry-package-CarryStaticRef` and `carry-package-CarryStaticGuard` are preserved as superseded history. It preserves running artifacts. This changes geometry as well as collision construction, so it is an independent contact/reference test, not a controlled same-mesh A/B comparison.

## B5: direct-seat and fade fallback candidate

**Latest support check:** the corrected `CarryStaticBoundsReference` run reached loaded 3D, but the rider settled at Z=-100.000122 instead of the measured interior floor at +77.313721. `FAP_CARRY_UNSUPPORTED` cancelled before translation or sampling. The harness then intentionally closed the owned game, restored the profile and rolled back the package. This establishes a failed initial-support test, not a moving carrying result; there is no accepted carrying report for driver/boarding release. See `test-output/remaining-carry-tests/static-b-cleanup.json`.

```powershell
python boarding.py NEW_OUTPUT --experimental
```

This writes/compiles one-passenger direct-seat logic and `boarding.json`. Supply a custom NPC Passenger, a real Furniture SeatBase and a verified platform Destination. The player is rejected as Passenger. Only a newly created seat is attached, matching ObjectReference.psc's created-reference restriction.

The route controller calls BeginBoarding while doors are fully open, PrepareDeparture before motion, and Alight on arrival. The candidate waits at most three seconds for sitting, falls back to the old fade path when seating fails or the door window closes, and watches sit state plus seat-gap change while riding. Missing accepted carrying evidence uses fade. Unloading restores the NPC to a destination or its original platform position; it does not move an unused NPC. Walking into/inside a moving train is not implemented, and a seat-gap check is not a complete carrying proof.

Current compiled candidate: `test-output/boarding-20261111-03/boarding.json`.

## C1: train Actor evidence and mount probe

`train_actor.py donor OUTPUT` dumps the actual VertibirdRace and its 18 NPC donors, exact model/behavior paths, raw configuration fields and installed script declarations. Report: `research/train-actor-20261111/vertibird-donor.json`.

Actor.psc defines SetVehicle with an Actor parameter, plus SnapIntoInteraction(ObjectReference). ObjectReference.psc restricts AttachTo to created references and exposes spline translation. Motion_Keyframed is 2.

`train_actor.py probe OUTPUT` compiles a SetVehicle/Idle paired-position probe for an explicitly supplied Actor. It does not create a train race, a custom skeleton, or a behavior graph. `train_actor.py leg CLIP DISTANCE_UNITS` checks an actual planar HKX's extracted straight-leg displacement. The root-motion reader has sample-count/finite-value bounds but no declared distance cap; that says nothing about the engine's Actor travel limits.

A custom train Actor still needs a matching skinned NIF/skeleton, Actor collision and movement/AI flags, behavior events, a mount interaction setup, and a real full-leg ride/endpoint experiment. These donor records and the compiled probe do not establish that outcome.

## Verification

Ten carrying tests, eight train-interaction tests and four driven-package tests pass. They cover fake-game staging/package readback without Data changes, genuine Papyrus compilation, stationary/short/falling measurement failures, auto-case isolation, motion braking/boundaries and evidence gates. Synthetic movement logs are test fixtures, not in-game carrying evidence. Parent game tests supply the actual ride result separately.
