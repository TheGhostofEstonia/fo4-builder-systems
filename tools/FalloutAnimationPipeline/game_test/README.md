# Animation Lab

`build_lab.py` stages `FAPAnimationLab.esp` and compiles `FAPLabNPC.psc` with the installed Creation Kit Papyrus compiler. It does not install files in Data or alter the load order.

Run from this directory:

```powershell
python build_lab.py
python -m unittest test_lab -v
```

The plugin requires only `Fallout4.esm`, adds its own records, and uses vanilla vault floor/wall meshes and white lights. The 2048-unit-square room has a ceiling, a COC heading marker, and an essential human male test actor. There is no navmesh: this is an animation stage, not a navigation test.

Deployment layout:

- `staging/FAPAnimationLab.esp` Ã¢â€ â€™ `Data/FAPAnimationLab.esp`
- `staging/FAPLabNPC.pex` Ã¢â€ â€™ `Data/Scripts/FAPLabNPC.pex`
- `FAPLabNPC.psc` Ã¢â€ â€™ `Data/Scripts/Source/User/FAPLabNPC.psc` (optional editable source)
- Your exported human animation Ã¢â€ â€™ `Data/Meshes/Actors/Character/Animations/FAPLab/FAPDemo.hkx`

Enable `FAPAnimationLab.esp`, then run `coc FAPAnimationLab` from the game console. The actor faces the arrival point and requests the demo after two seconds. The request repeats every six seconds. Activate the actor to replay and show whether `Actor.PlayIdle` accepted it. A notification says the request was accepted or rejected; successful acceptance does not prove that the rig or animation looks right.

The lab uses an independent custom IDLE with the installed human behavior's `dyn_ActivationLoop` event and `GNAM` loose-file path, using the field layout observed in an installed pose plugin. That plugin is **not a master or runtime dependency**. No behavior graph or original game animation is replaced. `staging/loose-idle-evidence.json` records the observed schema and source hash.

If the actor stands still, click it in the console and use `playidle FAPDemoIdle`; confirm the HKX is in the exact mesh path and is a matching human skeleton export. Look for the Papyrus trace `FAPLabNPC: PlayIdle returned ...` if Papyrus logging is enabled. If acceptance is true but there is no motion, investigate graph availability and the animation's track mapping. If the actor deforms, check reference pose, rig scale, and retarget mapping. Check the runtime result visually: plugin structure checks and successful Papyrus compilation do not establish in-game playback.

The script is attached only to the new NPC base. It does not alter player controls, player position, quests, factions, or existing actors. Make a separate test save before entering and do not keep test-cell progress in a production save.


## Installed result and Creation Kit verification

The lab, script and retargeted95-bone demo are installed in Data and the plugin was appended to Plugins.txt/loadorder.txt. Existing configuration/files were backed up under game_test/backups. Vortex may rewrite its managed plugin list: if the coc destination is unavailable, enable FAPAnimationLab.esp in Vortex, then restart the game.

Creation Kit command actually run: `CreationKit.exe -GeneratePreVisData:FAPAnimationLab.esp clean ints`. It exited0 and generated room visibility for64targets/0gates. The temporary PreVis.esp contained only the lab CELL's VISI/XPRI fields; those fields were merged into FAPAnimationLab.esp, and Data/Vis/FAPAnimationLab.esp/00000800.uvd was installed. The temporary generic PreVis.esp was preserved under ck-output and removed from Data. See ck-output/verification.json and ck-previs-console.log. The UI automation could not reliably interact with the Data dialog; this is a command-line CK build verification, not an editor-viewport or gameplay test.

The actor now uses a four-second in-place neutral-to-right-hand-wave-to-neutral example. The original weapon-unequip clip was replaced after a bind-pose handling error was found and corrected. The separate exports/RootMotionDemo.hkx is a file-level moving/turning fixture. To replace the lab clip with another validated95-bone animation, close the game and run `python game_test/deploy_lab.py --animation "C:\Animations\MyClip.hkx" --animation-only` from the pipeline folder. The previous clip is backed up.

## What to report after entering

- Whether the room loads, the floor catches you and the actor is visible.
- Whether the notification reports animation accepted, and whether activation replays it.
- Any frozen/T-pose, limb twist, stretched bones, foot sliding, orientation error or snapping at each restart.
- Whether another installed animation/skeleton mod changes the result.
- A short video is useful if the actor moves incorrectly. Include the output HKX receipt and describe which retarget/motion options were used.

No FaceGen export was produced for the copied NPC appearance, so face tint differences may occur independently of animation. Gameplay playback, physics and visual parity remain unverified until the game test. The actor is intentionally a fixed-stage subject and the room has no navmesh.


The hand-position fix preserves complete native game skeleton animation rather than subtracting an unreliable posed bind frame. Restart Fallout4, then use the same coc command. The new wave and previous clip are retained separately for comparison.

## Female dance test actor

The same lab now includes **Dance Test Actor**, a separate essential female human at (170,100,4), beside the existing male wave actor. She uses vanilla EncMinutemenFaceF01 appearance/outfit data, a dedicated `FAPDanceIdle`, `FAPLabDancer.pex`, and `FAPLab/FAPDance.hkx`. The male actor's records, script and wave clip are preserved.

Restart Fallout 4, then run `coc FAPAnimationLab`. Her eight-second standing dance starts about two seconds after loading and is requested again every eight seconds. Activate her to replay it and show PlayIdle's result. If needed, select her in the console and use `playidle FAPDanceIdle`. The console accepts the editor ID without needing the plugin's variable load-order prefix.

The dance was authored specifically on the native 95-bone skeleton: alternating arm gestures, shoulder/body sway, gentle knee bends and stationary feet. The conversion was independently decoded and checked against authored positions. Compression leaves less than 0.25 game units of measured foot/toe drift; loop restart motion is no larger than a normal sample step. The animated female body/hands preview is `test-output/dance/preview/pose.blend`; it uses gray materials and a simple head prop, not the NPC's game outfit or face. File and skin-preview checks do not establish gameplay playback.

The builder preserves CK visibility only after comparing every existing static placement and the CELL's settings. Adding this dynamic actor leaves that geometry identical. Full deployment now installs both actors' scripts and validated clips; its default male clip is the corrected HandWave export. Previous files and plugin-list configuration are backed up under `game_test/backups`.

Rebuild the dance from the pipeline folder with:

```powershell
& 'C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe' --background --factory-startup --python-exit-code 1 --python examples/make_dance.py
python pipeline.py convert examples/FAPDance.fbx exports/FAPDance.hkx --retarget --overwrite
python preview.py exports/FAPDance.hkx --output test-output/dance/preview --gender female
python game_test/build_lab.py
python -m unittest discover -s game_test -v
python game_test/deploy_lab.py
```


## Wave pose correction after screenshot feedback

The lab now contains the revised wave: elbow outward/slightly forward, palm toward the character's front, fingers explicitly open. The earlier generator incorrectly aimed toward the back and retained curled reference fingers. This was reproduced on a skinned vanilla body/hands preview and corrected. Restart the game before using `coc FAPAnimationLab` again; clips cached by the game will not update visually from a disk copy. The prior clip is preserved by the deploy script. The corrected runtime appearance remains unverified until tested in-game.
