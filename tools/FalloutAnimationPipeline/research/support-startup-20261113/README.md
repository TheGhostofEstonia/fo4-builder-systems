# Support entry and loading investigation - 13 November 2026

The user reported sinking into the test floor and rapid vertical motion, then a long loading screen. Treat these as separate issues.

## Latest status

The user stopped live testing. QASmoke, FAPtraintest without the carrying package, and a CELL-only override were reported normal. CELL payloads are byte-identical. Native concrete and stationary probe variants still pulled down. These observations isolate the problem to probe additions but do not prove a particular gravity, water, NIF or native-call cause.

Controller revision 2 removes motion coercion, player relocation from the platform script, occupied-platform snapping and idle load/detach motion changes. Queued/starting/running ownership plus a cancellation generation prevent overlapping starts and resumed native calls from restarting cancelled motion. Startup now requests a single placement only after both 3Ds load. Native controls disable the extra generated collision deck. Old studies are refused by playtest. BlockFixed13 is compiled and staged outside Data; **no repaired runtime result exists**.

An external CERemake.dll update during the vanilla-room run caused a guarded rollback conflict. Both versions were preserved, the profile recovered and the newer version reapplied through a recorded transaction. See `test-output/support-followup-20261113/dll-recovery/recovery.json`. The user paused deployment. No further native game test is authorized without new instruction.

## Loading result

The carrying harness launched Fallout4.exe directly. This bypassed the installed HighFPSPhysicsFix 0.8.23, while inherited INIs retained iFPSClamp=60 and VSync on the 144 Hz display recorded by the fix's log. The fix's original log explicitly shows it normally changes iFPSClamp to zero. Its installed configuration enables loading-screen VSync removal and a separate 350 FPS loading cap. [Author's configuration](https://github.com/AntoniX35/High-FPS-Physics-Fix/blob/master/HighFPSPhysicsFix.ini) describes these controls.

The **identical SupportMarker13 package** was tested directly and through the existing F4SE process tracker with only HighFPSPhysicsFix.dll enabled:

| Output folder under test-output/support-followup-20261113 | Session start to first startup-quest trace |
| --- | ---: |
| marker-position | 189.49 seconds |
| physics-fix-marker | 12.23 seconds |
| physics-fix-repeat | 11.33 seconds |

The metric includes test-profile preparation and process startup, with one-second log timestamp precision. It is not a rendered loading-screen measurement. The slow direct run exited normally immediately after quest initialization, before the marker comparison executed; it cannot establish a placement result. Fresh F4SE/fix logs prove the requested fix loaded in both fast runs. Neither the loading improvement nor script compilation proves carrying.

Production change: carrying.py playtest automatically selects the already installed matching F4SE runtime, Address Library and HighFPSPhysicsFix; all other F4SE plugin DLLs are moved/restored by test_session's existing hashed journal. --physics-fix requires this setup, --vanilla requests a direct baseline. No download or permanent normal-profile INI change is needed. test_session.run's general default remains direct; its preflight receipt now identifies custom/F4SE launchers honestly.

## Entry result

- Native model: AirportFloor01.nif from the installed Meshes BA2, SHA256 149713b4c8c9532152fbf395d5d4b0f538ab1bd3e1607e102ba2511e143f9b4c. Referenced material/texture assets were verified in their installed archives.
- Platform origin: (12840,-10000,0), measured stand height 5, requested entry height 133. Rendered floor is around local Z=0. A separate vanilla static catch floor lies at Z=-100.
- SupportCoords13: runtime OffsetZ is 133, target Z is 0; MoveTo immediately reports player Z=0 and the rider later falls below the deck.
- SupportAbsolute13: absolute SetPosition also requests 133 and reports player Z=0. It does not fix support.
- SupportMarker13 through F4SE: independent marker actually reports Z=133, but moving the player to it still initially reports player Z=0. GetSitState is zero. Initial support fails before translation/sampling. This rules out merely swapping axes or a missing VMAD float, but does not establish the native engine's internal reason.
- Earlier native/no-motion, keyframed and Used-as-Platform controls all failed initial support. The 0x800 ACTI flag is Used as Platform, verified against the actual vanilla PowerLiftMiniCart and xEdit's FO4 definitions; adding it alone did not fix entry.
- Every failed initial-support report remains negative. Driving still requires exact-model reference-mode evidence, normal motion handling, platform flag, sufficient continuous travel and explicit no-input attestation. No such report exists.

The user requested one further run, then a delayed exit for manual E activation. Output: manual-retry. --manual-retry holds a failed automatic run open for two minutes; the existing below-deck guard remains active on manual activation. A mixed-run log retains its failure and cannot certify a ride. Read result.json and Papyrus.log for the completed outcome.

## Profile integrity and continuation

The first native control's enabled plugin list was externally replaced while Vortex was running. It was stopped through proven game ownership, archived as native/profile-changed.json and reverted. The user closed Vortex. Its actual writer PID was not proven. test_session now detects effective enabled-list/order changes, preserves conflict snapshots and marks affected trials inconclusive. Disabled discovery entries and comments are accepted.

Source backups are under backups/pre-expansion-support-20261113. All study variants are retained outside Data. Never rewrite the user's CK-edited FAPObj_FAPMetro.esp or its installed controller as part of these tests.

Next physical investigation: compare the same support surface as an untouched vanilla STAT/ACTI, or inspect the player controller's placement/contact behavior before enabling any occupied motion. Do not keep raising the requested entry height or infer physical success from an accepted animation call. No native game UI/visual inspection was performed by the agent in this follow-up.
