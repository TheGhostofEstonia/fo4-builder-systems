# Fallout 4 Toolkit Tutorials

**11 November development additions:** [Expansion workflow guide](FalloutAnimationPipeline/REMAINING_FEATURES.md) covers the network planner, scenery, experimental navmesh and per-leg controls, driver experiments, and local video/landmark capture. It lists the actual build evidence and remaining game checks; passenger transport is not certified.

Step-by-step tutorials for every part of the toolkit in `Tools\`: character animation (`FalloutAnimationPipeline`), meshes and collision (the two Blender add-ons and the pipeline's mesh exporters), and trains and routes (the route planner and everything behind it).

**How to read this.** Each tutorial says what it is for, what you need, the exact steps (buttons in **bold**, commands in code blocks to run from `Tools\FalloutAnimationPipeline` unless a tutorial says otherwise), what you should see, and what to do if it goes wrong. Each one ends with how far it has been checked: *Checked offline only* means the files were built and read back by the tools but not looked at in the game.

**Start here.**
- New to the toolkit: run the 5-minute check in 1.0 first; it tells you if Blender, the Havok tools and PyNifly are found.
- Want a train line: go straight to 3.1, *Your first line in 10 minutes*.
- Want collision for a mesh: 2.1.
- Want an animation in the game: 1.1, then 1.9.

**Your mod list.** On this machine, `coc FAPtraintest` crashes when F4SE and the full plugin list are both loaded, with or without anything from this toolkit (cause not found yet; see 3.13). The isolated **Test in game** route used throughout these tutorials loads only the plugin being tested and its masters, and avoids that crash.

## Contents

- [Part 1: Character animation](#part-1-character-animation)
  - [1.0 What you need and a 5-minute check](#10-what-you-need-and-a-5-minute-check)
  - [1.1 Convert one FBX to a game-ready HKX](#11-convert-one-fbx-to-a-game-ready-hkx)
  - [1.2 Check an FBX before converting](#12-check-an-fbx-before-converting)
  - [1.3 Animate in Blender and export with the add-on](#13-animate-in-blender-and-export-with-the-add-on)
  - [1.4 Retarget a rig with different bone names](#14-retarget-a-rig-with-different-bone-names)
  - [1.5 Root motion: make a clip move the character](#15-root-motion-make-a-clip-move-the-character)
  - [1.6 Game events (annotations)](#16-game-events-annotations)
  - [1.7 Many clips at once: `batch` and `watch`](#17-many-clips-at-once-batch-and-watch)
  - [1.8 Preview a clip on the vanilla body](#18-preview-a-clip-on-the-vanilla-body)
  - [1.9 Publish a clip to an NPC and test it in the lab cell](#19-publish-a-clip-to-an-npc-and-test-it-in-the-lab-cell)
  - [1.10 Custom creatures from a donor](#110-custom-creatures-from-a-donor)
  - [1.11 Behavior subgraphs](#111-behavior-subgraphs)
  - [1.12 NPC locomotion controller](#112-npc-locomotion-controller)
  - [1.13 Walk along a path](#113-walk-along-a-path)
  - [1.14 Quality checks](#114-quality-checks)
  - [1.15 Troubleshooting](#115-troubleshooting)
- [Part 2: Meshes and collision](#part-2-meshes-and-collision)
  - [2.0 Which tool does what](#20-which-tool-does-what)
  - [2.1 Automatic collision for a static mesh](#21-automatic-collision-for-a-static-mesh)
  - [2.2 Collision for hollow or walk-through shapes](#22-collision-for-hollow-or-walk-through-shapes)
  - [2.3 Overgrowth: wrapping a mesh in vegetation](#23-overgrowth-wrapping-a-mesh-in-vegetation)
  - [2.4 Overgrowth: exporting a Fallout 4 asset](#24-overgrowth-exporting-a-fallout-4-asset)
  - [2.5 Export a skinned model with a matching skeleton](#25-export-a-skinned-model-with-a-matching-skeleton)
  - [2.6 A moving mechanism (door) from parts](#26-a-moving-mechanism-door-from-parts)
  - [2.7 Static collision and ragdoll fitting from the pipeline](#27-static-collision-and-ragdoll-fitting-from-the-pipeline)
  - [2.8 Package, install and roll back a mod](#28-package-install-and-roll-back-a-mod)
  - [2.9 Building and testing the add-ons yourself](#29-building-and-testing-the-add-ons-yourself)
  - [2.10 Railway Track Kit scripts](#210-railway-track-kit-scripts)
  - [2.11 Troubleshooting](#211-troubleshooting)
- [Part 3: Trains and routes](#part-3-trains-and-routes)
  - [3.0 How the train system fits together](#30-how-the-train-system-fits-together)
  - [3.1 Your first line in 10 minutes with the route planner](#31-your-first-line-in-10-minutes-with-the-route-planner)
  - [3.2 Drawing and editing track](#32-drawing-and-editing-track)
  - [3.3 Stations, platforms and the train](#33-stations-platforms-and-the-train)
  - [3.4 Level crossings and signals](#34-level-crossings-and-signals)
  - [3.5 Speed zones and depot sidings](#35-speed-zones-and-depot-sidings)
  - [3.6 Timetables, announcements, departure boards, sounds and commuters](#36-timetables-announcements-departure-boards-sounds-and-commuters)
  - [3.7 Reading the problems list and using Fix / Fix all; the operations report and the three diagrams](#37-reading-the-problems-list-and-using-fix--fix-all-the-operations-report-and-the-three-diagrams)
  - [3.8 Placement in the Creation Kit: cell, plugin, centre, ground floor and free spot](#38-placement-in-the-creation-kit-cell-plugin-centre-ground-floor-and-free-spot)
  - [3.9 Testing in game and removing a line](#39-testing-in-game-and-removing-a-line)
  - [3.10 Working without the window: plan JSON and project JSON keys](#310-working-without-the-window-plan-json-and-project-json-keys)
  - [3.11 Advanced: hand-editing an object project, and moving collision](#311-advanced-hand-editing-an-object-project-and-moving-collision)
  - [3.12 The older scripted demo train (FAPTrainDemo)](#312-the-older-scripted-demo-train-faptraindemo)
  - [3.13 Troubleshooting table](#313-troubleshooting-table)

## Part 1: Character animation

This part takes you from an animation in Blender to a clip the game can play. It covers converting, checking, retargeting, root motion, game events, batches, previews, publishing to an NPC, custom creatures, behavior graphs and walking.

Every tutorial ends with a status line. "Checked offline only" means the toolkit's own file checks passed but nobody has watched the result in Fallout 4. "Verified in game on <date>" means the toolkit's notes record a run in the game.

### 1.0 What you need and a 5-minute check

This tutorial confirms that every tool the converter calls is installed and found, and shows where your files will land.

**Words used in this part**

- **FBX**: the file Blender exports. One FBX holds one armature and one animation.
- **HKX**: Havok's animation file, which Fallout 4 loads. This toolkit writes the 64-bit Havok 2014 format the game expects.
- **Profile**: a saved description of one game skeleton (bone names, order, parents). Pick the profile that matches the character you animate. `human_third` is the third-person human with 95 bones.
- **Retarget**: copy an animation from a rig with different bone names or proportions onto the game skeleton.
- **Root motion**: movement of the character's Root bone (travel and turning) saved as motion the game can apply to the actor, rather than leaving it baked into the pose.
- **Annotation**: a named event stored inside a clip at a point in time (for example `HitFrame`). The game uses it to deal damage, play footstep sounds and so on.
- **Behavior graph**: the file the game uses to decide which clip an actor plays and when it changes. Tutorials 1.11 to 1.13 deal with it.
- **Receipt**: a JSON file written next to each converted clip. It records what went in, which settings were used and what the checks found.

**You need**

- Windows with Python 3.11 or newer. The tool expects `C:\Python314\python.exe`.
- Blender, Havok Content Tools (HCT), Autodesk FBX Converter 2013.2 and the bundled FBXImporter. None of them are redistributed with the toolkit. Their paths are set in `config.json` in the pipeline folder.
- A terminal open in `D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline`. In every command below, `python` means `C:\Python314\python.exe`.

**What each configured tool is for** (keys in `config.json`)

| Key | What it does | Needed for |
|---|---|---|
| `fbx_converter` | Autodesk FBX Converter. Rewrites your FBX as a binary FBX in one known dialect. | Every conversion |
| `fbx_importer` | Havok's FBXImporter. Turns the FBX into an HKT, Havok's intermediate file. | Every conversion |
| `hct` | Havok Content Tools filter manager. Turns the HKT into the compressed HKX and extracts root motion. | Every conversion |
| `hko_template` | The saved HCT settings the pipeline starts from. | Every conversion |
| `blender` | Runs in the background to retarget, resample timing and build previews. | Every conversion, previews |
| `pynifly_reader` | PyNifly's HKX reader. Decodes the finished clip so the pipeline can check it. | Every conversion |
| `asset_cc` | Havok AssetCc. Optional. | Not used for read-back |
| `authoring_rig` | The example rig `examples/HandWave.blend`, opened by **Open authoring rig in Blender**. | Optional |
| `java`, `hkxpack`, `behavior_resources` | Java, the HKX packing tool and the creature tutorial files. | Behavior graphs only (1.11 to 1.13) |

**Steps**

1. Run the check. It reports every problem at once.

```bash
python pipeline.py doctor
```

2. Read the output. Only lines that are not fine are printed, as `ERROR:`, `WARNING:` or `INFO:`. The last line is either `All required tools found.` or `N problem(s) block conversion.`
3. Fix any `ERROR` by correcting the path in `config.json`. In the app, **Tool settings** opens that file.
4. If `doctor` warns that tools live in your Downloads folder, copy them into the pipeline's `tools` folder. This also updates `config.json` and saves the old copy under `backups`.

```bash
python pipeline.py doctor --vendor
```

5. Start the app by double-clicking **Launch Animation Pipeline.cmd**. It runs the same check at start-up and prints problems in its log. **Check tools** repeats it.

**Where files end up**

- Converted clips go to the **Export folder** (default: `exports` inside the pipeline folder). You get `NAME.hkx` and `NAME.hkx.receipt.json`.
- Each conversion keeps its working files (normalized FBX, retargeted FBX, logs, a copy of any clip it replaced) in `<export folder>\.fo4-animation-jobs\NAME-<12 characters>\`.
- Pose diagnostics write `NAME.hkx.quality.json` beside the clip.
- Nothing is written into the game's `Data` folder until you publish (1.9).

**You should see**

`doctor` ends with `All required tools found.` Optional items (`asset_cc`, `java`, `hkxpack`, `authoring_rig`, `behavior_resources`) may show `WARNING: ... only needed by optional features`. Those do not block animation conversion. A `WARNING: game data` line means `Fallout4 - Animations.ba2` was not found. Previews and the walking example need it.

**If it goes wrong**

- `ERROR: <tool>: missing: <path>`: the file is not where `config.json` says. Edit the path.
- `ERROR: pynifly reader` or `hko template`: the reader or template is the wrong version. The message names the missing function or setting. Reinstall that file.
- `INFO: old job folders`: harmless. Tutorial 1.15 shows how to clean them.

Checked offline only: `doctor` checks that files exist and load. It does not convert anything.

### 1.1 Convert one FBX to a game-ready HKX

This converts one animation from Blender's FBX to an HKX file and checks the result.

**You need**

- An FBX with one armature, one animation, and a frame rate of 24, 25, 30, 48, 50, 60, 100 or 120 fps (1.2).
- A skeleton profile. For a human, use `human_third`.
- The result of 1.0.

**Steps (app)**

1. Open **Launch Animation Pipeline.cmd** and stay on the **Convert animation** tab.
2. Next to **FBX file / watch folder** click **Browse** and choose your FBX. Try `examples\HandWave.fbx` first.
3. Leave **Export folder** as it is, or **Browse** to another folder.
4. Pick the **Skeleton** (for example `human_third`).
5. Set **Motion** (table below). Leave it on `auto` if you are unsure.
6. Tick **Automatically retarget to selected skeleton** unless your rig already has exactly the game's bone names. It is on by default.
7. Tick **Replace exports (keep backups)** if a clip with the same name already exists.
8. Click **Convert FBX / folder**. Watch the log in the lower half of the window.

**Steps (command line)**

```bash
python pipeline.py convert 'C:\Animations\Walk.fbx' 'C:\Animations\Walk.hkx' --profile human_third --retarget --motion auto
```

Add `--overwrite` to replace an existing HKX. The previous file is copied into that job's folder first.

**Motion modes**

| Mode | What it does | Use it for |
|---|---|---|
| `auto` | Measures the Root in your FBX. Planar if the Root travels more than 5% of the rig's height or turns more than 5 degrees. Full if it also rises or falls by more than 10% of the rig's height. Otherwise `in_place`. Retargeted rigs with no Root (Mixamo) count hip travel instead. | Most clips. The log says `Motion auto -> planar: <reason>.` |
| `in_place` | No extracted movement. Conversion stops if the Root moves or turns. | Idles, gestures, dances |
| `planar` | Extracts sideways and forward travel plus turning around the vertical axis. | Walks, runs, turns |
| `full` | Planar plus vertical travel. | Clips where the Root itself rises or falls (climbs, slopes). For character jumps the toolkit's notes use a planar Root and move the height on the body bones. |

The command-line default for `--motion` is `in_place` and `--retarget` is off. The app and the Blender add-on default to `auto` and retarget on. Pass the flags you want when you use the command line.

**Reading the receipt**

Open `NAME.hkx.receipt.json`. The fields that matter:

| Field | Meaning |
|---|---|
| `status` | `validated` means every check passed and the file was published. `failed` appears only in the job folder's own `receipt.json`. |
| `motion_mode`, `motion_auto_reason` | The mode actually used and, for `auto`, why. |
| `retargeting`, `retarget_report` | Whether retargeting ran. See 1.4. |
| `animation` | What the decoder read back: `valid`, `duration`, `num_frames`, `num_tracks` (95 for `human_third`), `annotation_count`. |
| `timing_detail` | The sample count Blender prepared. The HKX must match it exactly. |
| `packfile` | Should read `hk_2014.1.0-r1`, layout `8011`. That is the game's format. |
| `root_motion` | Present for `planar` and `full`: `distance` and `yaw_degrees` the clip will move and turn the actor. |
| `annotations` | The events written into the clip (1.6). `in_game_verified` is always `false`. |
| `conversion_inputs`, `annotation_inputs` | The settings that `batch` and `watch` compare later (1.7). |

The clip's frames per second in the receipt may not read exactly 30. The pipeline spaces samples evenly over the clip's duration, and the duration matches your FBX within 1 millisecond.

**You should see**

- The log ends with `Validated 64-bit HKX: <path>`.
- `NAME.hkx` and `NAME.hkx.receipt.json` sit in the export folder.
- With **Run pose diagnostics after desktop conversion** ticked (on the **Checks and projects** tab, on by default) the log also lists any `Review:` lines and writes `NAME.hkx.quality.json`.

**If it goes wrong**

- `Output exists: ... Choose another name or enable replace.`: tick **Replace exports (keep backups)** or pass `--overwrite`.
- `FBX validation failed: Missing bones: ...`: the rig does not match the profile. Turn on retargeting (1.4).
- Anything else: the last lines name the cause and a log path inside the job folder. See 1.15.

Checked offline only: the receipt proves the file is valid. The toolkit's notes say how a clip looks and moves in the game still needs your own test (1.9).

### 1.2 Check an FBX before converting

`check` reads your FBX, reports frames and frame rate, ranks the installed profiles and suggests settings. It writes nothing.

**You need**

- An FBX file.
- The result of 1.0.

**Steps**

1. Run `check`.

```bash
python pipeline.py check 'C:\Animations\Walk.fbx'
```

2. In the app: choose the FBX on the **Convert animation** tab and click **Check FBX**. The suggested profile, retarget and motion settings are filled in for you (status line: `Suggested settings applied.`).
3. For a machine-readable version, add `--json`.

```bash
python pipeline.py check 'C:\Animations\Walk.fbx' --json
```

**You should see**

```text
Walk.fbx: 61 frames at 30 fps (2.00 s)
Suggested: profile human_third (retarget, 95/95 bones), retarget on, motion planar (Root travels ...)
```

Possible extra lines start with `Warning:` (for example, bones that have no source and stay at rest) or `Problem:`. The command exits with code 0 when there are no problems and 1 otherwise. The frame count is the last frame minus the first, plus one.

**Frame-rate rule**

Only 24, 25, 30, 48, 50, 60, 100 and 120 fps are accepted. Fallout 4 clips are 30 fps. Havok's importer resamples any other rate wrongly (a 25.56 fps take came out at 12.5 fps), so the pipeline refuses it instead. Set the Blender scene to 30 fps before you export.

**If it goes wrong**

- `Problem: Unsupported FBX frame rate ...`: change the scene's frame rate (Blender: Output Properties, Format) and export again.
- `Problem: No installed skeleton profile matches this rig ...`: make a bone map (1.4) or import a skeleton (1.10).
- `Warning: This rig contains the complete vanilla '<name>' skeleton`: run `python creature.py profile <name>` to import that profile, then convert without retargeting.
- Other problems, such as `Expected exactly one armature` or `Expected exactly one animation take/action`: re-export with only the armature selected and one action.

Checked offline only. `check` needs Blender and the FBX Converter to be installed.

### 1.3 Animate in Blender and export with the add-on

The Blender add-on exports your animation, converts it, checks it and builds a preview in one click.

**You need**

- Blender 4.4 or newer, and `dist\FalloutAnimationStudio-3.3.0.zip` from the pipeline folder.
- A rig with a real neutral rest pose, for example a copy of `examples\HandWave.blend`. A posed first frame is not a valid bind pose for retargeting.

**Steps**

1. In Blender: **Edit > Preferences > Add-ons > Install from Disk**. Choose `dist\FalloutAnimationStudio-3.3.0.zip`, then enable **Fallout Animation Studio**. Restart Blender if an older version was installed.
2. Set the scene frame rate to 30 fps (Output Properties, Format). 24, 25, 48, 50, 60, 100 and 120 also work.
3. Animate on one armature with an active Action. Apply the armature's object scale (scale 1). Select only that armature.
4. Add timeline markers for game events (below).
5. Open the 3D View sidebar (N) and click the **Fallout** tab, panel **Fallout Animation Studio**.
6. Set **Skeleton profile** (default `human_third`), **Root motion** (default **Auto (detect Root travel)**) and **Output folder** (default `//FAPExports/`, a folder beside your `.blend`; save the file first).
7. Click **Export, convert and check animation**.
8. Watch the status box under the button. **Open log** shows the job's log. **Open output** opens the output folder.

**Panel fields**

| Field | Meaning |
|---|---|
| **Timeline markers as annotations** | On by default. Turns markers into game events. |
| **Detect footsteps** | Adds foot events found from foot contacts (1.6). |
| **Export the Action frame range** | On by default. Exports exactly the active Action's range instead of the scene range. |
| **FBX export scale** | Default 1. Native Fallout rigs normally use 1. |
| **Check loop seam** | Checks that the last pose matches the first. Turn on for loops. |
| **Build skinned preview** and **Preview body** | Builds the Blender preview (1.8) with the male or female body. |
| **Optional project JSON** | Reuses a saved project's mapping, NPC binding and preview settings. |
| **Publish configured NPC after conversion** | Installs the project's NPC binding after a successful conversion. Needs a project JSON that has an NPC target. |
| **Pipeline folder**, **Python executable** | Where the pipeline is and which Python runs it. If the Python path is missing, the add-on looks for `python` or `py` on your PATH. |

The add-on exports the FBX itself with the settings the pipeline needs: only the armature, baked animation on every bone, no leaf bones, no NLA strips, armature node type Root. You do not set these.

**Markers become events**

- A timeline marker (or an Action pose marker) named `HitFrame` at frame 15 becomes a `HitFrame` event at `(15 - first exported frame) / fps` seconds.
- Only markers inside the exported range count. Empty names are skipped.
- The add-on writes `ACTION.annotations.json` beside the FBX. If you have no markers, it deletes an old sidecar so stale events cannot apply.
- The marker name is the event text, exactly as typed.

**You should see**

In the output folder, named after the Action (characters other than letters, digits, `_` and `-` become `_`):

- `ACTION.fbx`, `ACTION.annotations.json` (if you used markers), `ACTION.project.json`
- `ACTION.hkx`, `ACTION.hkx.receipt.json`, `ACTION.hkx.quality.json`, `ACTION.hkx.workflow.json` (the combined report)
- `ACTION.workflow.log`
- A preview folder under the pipeline's `exports\previews`, if **Build skinned preview** is on
- The status box reads `Finished: ACTION.workflow.log`

**If it goes wrong**

- `Select exactly one animated armature` or `Set an active Action on the selected armature`: fix the selection or assign an Action.
- `Apply armature object scale first`: Object > Apply > Scale.
- `Scene frame rate ... is not supported` or `The exported range needs at least three frames`: fix the frame rate or the Action length.
- Status `Failed: ...`: the box shows the last line of the log. Click **Open log** for the rest.

Checked offline only. The add-on is Windows-only as written (it opens folders with the Windows shell).

### 1.4 Retarget a rig with different bone names

When your rig is not the game skeleton (Mixamo, Unreal, Rigify, Bip01 and so on), retargeting maps your bones onto the game's bones and bakes the animation onto them.

**You need**

- An FBX of the animation, exported from a rig with a real neutral rest pose.
- The target profile. For humans, `human_third`.

**Steps**

1. Run `check` (1.2). If it shows `retarget on` and all bones mapped, you can skip to step 5.
2. Otherwise, write a bone map template. It guesses a source bone for every game bone.

```bash
python pipeline.py mapping 'C:\Animations\Rig.fbx' --profile human_third
```

3. Open the new file, `Rig.human_third.mapping.json` beside the FBX (use `--output` to put it elsewhere). It has a `bones` table of game bone to your bone, a `confidence` table, and `unused_source_bones`. Treat any entry under 0.7 as a guess and fix it.
4. A `null` entry means "keep this bone at its rest pose". Use it for bones your rig does not have. A map does not need to name every bone: names you leave out are matched automatically.

```json
{"bones": {"COM": "mixamorig:Hips", "HEAD": "mixamorig:Head", "LArm_Finger11": null}}
```

5. Convert with the map.

```bash
python pipeline.py convert 'C:\Animations\Rig.fbx' 'C:\Animations\Out.hkx' --retarget --mapping 'C:\Animations\Rig.human_third.mapping.json' --motion auto
```

6. In the app: type or **Browse** the map into **Optional bone mapping JSON (blank = automatic)**, keep **Automatically retarget to selected skeleton** ticked, and click **Convert FBX / folder**.
7. Or make the map in the app: on the **Creatures** tab fill in **Rig FBX** and **Target profile**, then click **Make bone map**. The new file path is filled into the mapping field on the first tab.
8. If the result looks too big or small, set the size ratio yourself with `--translation-scale NUMBER`. The default is `auto`, which uses the median ratio of arm and leg segment lengths.

**What maps by itself**

- Humanoid profiles accept common names from Mixamo, Unreal, Rigify and Bip01.
- These 14 bones must be found (mapped or set to `null`) or conversion stops: `COM`, `HEAD`, `LArm_UpperArm`, `LArm_ForeArm1`, `LArm_Hand`, `RArm_UpperArm`, `RArm_ForeArm1`, `RArm_Hand`, `LLeg_Thigh`, `LLeg_Calf`, `LLeg_Foot`, `RLeg_Thigh`, `RLeg_Calf`, `RLeg_Foot`.
- Fingers, twist bones and accessories you do not map stay at rest.
- Creatures, weapons and props need exact bone names or a complete map. Aliases only apply to humanoids.
- A rig that already has every native game bone with the right parents keeps its authored poses (the receipt says `strategy: native_absolute`, and the log says `Matching game skeleton: preserving authored poses.`).

**You should see**

- `Mapped N/95 bones; M low-confidence guesses. Edit, then pass it with --mapping: <path>` after step 2.
- In the conversion log, possibly `Finger mapping incomplete: N bones retain the reference pose. Check the skinned preview.` and `Retarget calibration: ...` when limb proportions differ by more than 15%.
- `retarget_report` in the receipt: `strategy`, `mapped_count`, `translation_scale`, `unmapped_at_rest`.

**If it goes wrong**

- `Missing essential mappings: ...`: the message lists the bones. Map them or set them to `null`.
- `Ambiguous source names; provide explicit mappings: ...`: two source bones fit one game bone. Name the right one in the map.
- `Mapped source bone is absent: <game bone> -> <name>` or `Unknown target bone in mapping`: a typo. Names are case-sensitive.
- `Retargeting requires exactly one source armature` or `one active FBX action/take`: re-export one armature and one action.
- Feet slide or hands miss: the pipeline does no foot locking on retargeted clips and rigs with very different proportions need a visual check in the preview (1.8). Tutorial 1.14 covers the optional contact correction.

Checked offline only. The toolkit's notes record real retarget and decode checks for human, power armor, Dogmeat and Super Mutant skeletons, not in-game results.

### 1.5 Root motion: make a clip move the character

Root motion saves the character's travel and turning as separate data, so the game can move the actor along the path your animation walks.

**You need**

- A clip where the `Root` bone (the first bone of the profile) moves or turns. For a rig without a Root, such as Mixamo, let retargeting move the hip travel onto Root.
- Blender's default export axes (Z up). The pipeline already assumes them.

**Steps**

1. In Blender, animate the Root bone along the path you want. Keep the body animation on the other bones. For jumps, the Root carries the horizontal path and the body bones carry the height.
2. Export the FBX (1.3) or use your own export.
3. Convert with `--motion auto`, or choose it yourself: `planar` for travel and turning, `full` when height changes too.

```bash
python pipeline.py convert 'C:\Animations\WalkLoop.fbx' 'C:\Animations\WalkLoop.hkx' --retarget --motion planar --overwrite
```

4. Open the receipt and read `root_motion`: `valid`, `distance` (game units travelled) and `yaw_degrees` (turn). For an `auto` run, also read `motion_auto_reason`.
5. Compare them to what you animated. In Blender the units are game units after export, about 70 per metre in the toolkit's own examples.
6. Run the preview (1.8) to see the root trajectory.

**What the receipt proves, and what only the game proves**

| Proven by the receipt | Only the game can prove |
|---|---|
| The HKX contains an extracted-motion track | That the actor really moves when the clip plays |
| The sampled travel and turn match your FBX (a 90-degree turn comes out as 90.00 degrees with the default exact timing) | That collision, AI or the behavior graph do not fight the movement |
| The Root pose no longer carries the movement, so it is not applied twice | That an NPC using a vanilla behavior applies the motion at all |

Whether extracted motion moves an actor depends on the behavior graph and idle settings. The toolkit's own walking example sets animation-driven movement in a custom graph (1.13). A clip played through a plain published idle (1.9) may not move the actor. The toolkit's game-test report compares measured actor displacement with the decoded distance. It warns that displacement alone cannot prove the motion came from the clip, since AI can also move the actor.

**You should see**

- `Motion auto -> planar: Root travels 0.62 rig heights ...` (when you used `auto`).
- A `root_motion` block in the receipt with `"valid": true`.

**If it goes wrong**

- `the Root moves or turns, which in_place mode does not allow`: choose `planar`, `full` or `auto`.
- `Root motion validation failed: ...`: the message says which check failed. Re-export and compare the numbers.
- The clip shows travel in the receipt but the actor stands still in the game: the graph does not apply it. See 1.11 and 1.13.
- Old clips: choosing a motion mode never rewrites an existing HKX. Convert the FBX again.

Checked offline only for published NPC clips. Verified in game on 23 October 2026 for the walking example in the toolkit's isolated test sandbox (1.13).

### 1.6 Game events (annotations)

Annotations are events stored in the clip. Without `HitFrame`, a melee or creature attack deals no damage. Without foot events, a walk makes no footstep sounds.

**You need**

- The clip's FBX (to add events at conversion) or its HKX (to edit them afterwards).
- Event names the game understands: `HitFrame`, `FootLeft`, `FootRight`, `SoundPlay.<sound descriptor>`, `weaponSwing`, `attackStop`, `CameraShake...` and similar. Names are 1 to 255 bytes.

**Steps (from Blender markers)**

1. Add timeline markers named after the events (1.3). Export with **Timeline markers as annotations** on. Conversion applies the `ACTION.annotations.json` file automatically.

**Steps (by hand: sidecar JSON)**

1. Put a file named `NAME.annotations.json` beside `NAME.fbx`. Use frames or seconds. Seconds count from the first exported frame.

```json
{"fps": 30, "annotations": [{"frame": 15, "text": "HitFrame"}, {"time": 0.9, "text": "attackStop"}]}
```

2. Convert as usual. The file is found by name. To use a file elsewhere, pass it.

```bash
python pipeline.py convert 'C:\Animations\Attack.fbx' 'C:\Animations\Attack.hkx' --retarget --annotations 'C:\Animations\Attack.events.json'
```

**Steps (footstep detection)**

1. Detect foot contacts during conversion. Add `--loop` for looping clips (the last frame is treated as the first).

```bash
python pipeline.py convert 'C:\Animations\Walk.fbx' 'C:\Animations\Walk.hkx' --retarget --motion auto --footsteps --loop
```

2. In the app, tick **Detect footsteps** on the **Convert animation** tab. In Blender, tick **Detect footsteps** under Options.
3. Review the result. Humans use the toe settling (foot flat). The toolkit's notes say this reproduced the vanilla `walkforward` times exactly. Detection can add or miss steps on unusual motion. Dogmeat uses the ankle and landed within two frames of the vanilla events. Other creatures need a foot map in `footsteps.py` (`DEFAULT_FEET`). For humans, the detector writes `FootLeft`/`FootRight` and also `SyncLeft`/`SyncRight` at the same times.

**Steps (edit a finished clip)**

1. List the events in a clip.

```bash
python pipeline.py annotate 'C:\Animations\Attack.hkx'
```

2. Add events. Times are seconds.

```bash
python pipeline.py annotate 'C:\Animations\Attack.hkx' --add 0.5 HitFrame --add 0.9 attackStop
```

3. Other options: `--set events.json` replaces all events with a file's contents, `--clear` starts from none, `--footsteps --profile human_third` adds detected steps, `--loop` is used with `--footsteps`, and `--output NEW.hkx` writes a copy instead of editing in place.
4. Edits in place keep the original as `CLIP.before-annotate.hkx`. The receipt gets an `annotation_edits` entry so `batch` keeps your edited clip (1.7).

5. To check that required events are present, use the audit in 1.14.

**You should see**

- On convert: `Annotations: 2 events (2 authored, 0 detected footsteps).`
- On `annotate`: `Wrote N annotations to <path>` and `Updated <receipt>; batch keeps this edited clip while the source FBX is unchanged.`
- The receipt's `annotations.events` lists every event with its time.

**If it goes wrong**

- `Annotation needs 'time' or 'frame'`: every entry needs one of the two.
- `<text> at <time> s is outside the clip`: the time is past the clip's end.
- `Annotations: footstep detection found no contacts; no events written.`: the feet never lift far enough. Add events by hand.
- `Cannot replace <file>: another program has it open`: close the Creation Kit, NifSkope or the game.

Checked offline only. The writer changes only the annotation track and every write is read back and refused if anything else changed. The notes say it is **not yet verified in game** or with the Creation Kit's `-GenerateAnimInfo`. Test an attack or a walk in the game before relying on it.

### 1.7 Many clips at once: `batch` and `watch`

`batch` converts every FBX in a folder once. `watch` keeps converting new and changed FBX files while you work.

**You need**

- A folder of FBX files (one clip each) and an output folder.
- The same settings for every clip. Clips that need different settings go in different folders.

**Steps (batch)**

1. Convert the folder. Add `--recursive` to include subfolders (the output mirrors them).

```bash
python pipeline.py batch 'C:\Animations\FBX' 'C:\Animations\Exports' --profile human_third --retarget --motion auto --overwrite
```

2. In the app: choose a folder with the **Folder** button next to **FBX file / watch folder**, then click **Convert FBX / folder**.
3. Open `batch-summary.json` in the output folder. It lists each clip as `converted`, `up-to-date` or `failed`.

**Steps (watch)**

1. Start watching.

```bash
python pipeline.py watch 'C:\Animations\FBX' 'C:\Animations\Exports' --profile human_third --retarget --overwrite
```

2. In the app: choose the folder, then click **Watch folder**. Click **Stop watch** to end it. The current conversion finishes first.
3. Save an FBX from Blender. After two stable checks (about two seconds with the file unchanged) it converts.

`watch` does not read subfolders and writes `NAME.hkx` straight into the output folder.

**What counts as "up to date"**

A clip is skipped only when all of these match its receipt:

- The receipt says `validated`.
- The source FBX's hash matches.
- The HKX on disk still has the hash the receipt records.
- The annotations match: the sidecar's contents, and whether `--footsteps` (and `--loop` with footsteps) were requested.
- The correction file matches (`--corrections`).
- The conversion settings match: profile name and the profile file's contents, motion as you requested it (`auto` counts as `auto`), retarget, the mapping file's contents, translation scale and timing.

**What triggers a reconvert**

- You saved the FBX again.
- You edited `NAME.annotations.json`. `watch` notices this too.
- You changed the profile file, mapping file or any flag above.
- The HKX or the receipt is missing, or the receipt is damaged. A damaged receipt means "convert again", never an error.
- A clip you edited with `annotate` is kept only while its source FBX is unchanged. If the FBX changes, the new clip replaces it. The log warns that your hand edits are lost, and the old clip stays in the job folder.

**You should see**

- `Batch finished: 3 converted, 5 up to date, 0 failed. Summary: <path>`
- For skipped clips: `Up to date; skipped.` (in `watch`: `NAME.fbx: Up to date; skipped.`)
- One failed clip does not stop the others. Failures are printed as `FAILED NAME.fbx: <first line of the error>`, and the command exits with code 1.
- `watch` skips clips that are already up to date when it starts.

**If it goes wrong**

- `Output exists: ...` for a changed clip: you left out `--overwrite` (or **Replace exports (keep backups)**). Reconverting over an existing file needs it.
- `Invalid corrections file ...`: batch stops before any clip runs. Fix the JSON.
- Everything reconverts every time: one of the settings changes between runs, for example a different mapping file or a `--footsteps` flag you forgot.

Checked offline only.

### 1.8 Preview a clip on the vanilla body

The preview skins your finished HKX onto the vanilla body in Blender so you can scrub the whole clip and look from any angle.

**You need**

- A finished HKX for the human third-person skeleton (`human_third`, 95 bones). Other profiles need your own skinned NIF meshes.
- `Fallout4 - Meshes.ba2` in the game's `Data` folder. The first run extracts the body, hands and skeleton from it.

**Steps (app)**

1. On the **Checks and projects** tab, choose **male** or **female** in the body box.
2. Fill in **HKX to inspect** (use **Browse**), then click **Build and open skinned preview**. Blender opens with the result.
3. Or, on the **Convert animation** tab, click **Preview HKX in Blender** and choose the HKX. It uses the same body setting.

**Steps (command line)**

```bash
python preview.py exports/HandWave.hkx --output exports/previews/HandWave
```

For the female body:

```bash
python preview.py exports/FAPDance.hkx --output test-output/dance/preview --gender female
```

For a custom skeleton, give your skinned NIFs and an optional skeleton NIF:

```bash
python preview.py exports/MyCreature.hkx --profile my_creature --meshes 'C:\Models\body.nif' --skeleton 'C:\Models\skeleton.nif'
```

**You should see**

- The command prints the path to `pose.blend`. A `pose.png` is beside it. Without `--output`, the folder is `exports\previews\NAME-<random>`.
- In Blender: the full clip on the timeline and a simple head shape for orientation. The movement from root motion is not applied to the body. The Root trajectory is shown.

**If it goes wrong**

- `Animation does not match the preview profile: ...`: the HKX is not for that skeleton. Pass the right `--profile`.
- `Supply skinned NIF meshes for a custom profile preview`: only `human_third` has built-in meshes.
- Blender fails to start: check **Check tools** (1.0).

Numbers agreeing in a preview prove the export is faithful. They cannot show that the pose looks natural or that the game plays it correctly. Checked offline only.

### 1.9 Publish a clip to an NPC and test it in the lab cell

Publishing makes a small separate plugin that plays your clip on one NPC. It leaves your own plugin untouched.

**You need**

- A validated HKX for the human third-person skeleton.
- The NPC in a regular (not localized) ESP directly in `Data`. The toolkit's own `FAPAnimationLab.esp` works.
- A unique NPC base for a dedicated actor. The binding affects every instance of that base.
- Fallout 4 closed.

**Steps**

1. Open the **Publish to NPC** tab.
2. Set **Validated human HKX** to your clip.
3. Set **NPC source plugin** to the ESP that holds the NPC (default: `FAPAnimationLab.esp`).
4. Click **Load NPCs**, then choose one from **NPC base**.
5. Enter an **Animation identifier** (a letter followed by letters, digits or `_`, 48 characters at most), for example `MyGreeting`.
6. Set **Start delay (seconds)** and **Repeat gap (seconds)**. Tick **Repeat animation** to loop it. The repeat interval is the clip's duration plus the gap, with a 0.1 second minimum.
7. Leave **Optional nav destination** empty unless you want the NPC to walk to a reference first. It must be a REFR FormID defined in the source ESP and needs a navmesh.
8. Click **Stage NPC binding**. This writes `published\MyGreeting\FAP_MyGreeting.esp` and compiles its script. **Staged plan JSON** fills in.
9. Click **Review plan** to read it, then **Publish staged plan**.
10. Installed files: `Data\FAP_MyGreeting.esp`, `Data\Meshes\Actors\Character\Animations\FAPPublished\MyGreeting.hkx` and `Data\Scripts\FAPPublishedAnimation.pex` (source under `Scripts\Source\User`). If the plugin does not appear in your game, enable it in your plugin manager. Vortex can rewrite the list.
11. Test in the lab. Start Fallout 4, open the console and enter:

```text
coc FAPAnimationLab
```

12. To test in a clean session instead, use the **Game test** tab. Set **Start cell EditorID** to `FAPAnimationLab`. Set **Test plugins (comma list)** to `FAPAnimationLab.esp, FAP_MyGreeting.esp`. Click **Launch isolated test**. It starts Fallout 4 with only those plugins and their masters, and without F4SE. Exit the game normally. Both plugin lists and the three INI files are restored and hash-checked afterwards. **Stop this test** ends only the process it started. Reports go to `test-sessions\<run>\evidence.json` (**Open test reports**).
13. Quick alternative: replace the lab's own clip (the game must be closed).

```bash
python game_test/deploy_lab.py --animation 'C:\Animations\MyClip.hkx' --animation-only
```

**Update and roll back**

- To change only the clip: on **Publish to NPC**, click **Refresh animation slots**, choose the slot, set **Validated human HKX** to the new file and click **Update HKX only**. Scripts and repeat timing stay. Publish the same identifier again to change timing.
- To undo: on **Checks and projects**, fill in **Install receipt to roll back** (receipts are under `install-history\<time>-<code>\receipt.json`) and click **Roll back installation**. **Open installation history** shows the folder. Roll back refuses if you edited an installed file since.

```bash
python workflow.py rollback install-history/20261023-161714-d56ae7e2/receipt.json
```

Use your own receipt path in place of the example one.

**You should see**

- The lab opens as a 2048-unit room. After about two seconds the male actor plays the wave, and repeats every six seconds. A separate female **Dance Test Actor** plays an eight-second dance every eight seconds.
- Activating an actor replays its clip and shows a notification saying whether `PlayIdle` accepted the request.
- Your clip plays on the NPC you chose, after the start delay.

**If it goes wrong**

- The notification says rejected, or nothing moves: the actor may be in T-pose, or the NPC base may use a behavior that does not accept the idle. Select the actor in the console and enter `playidle FAPDemoIdle` (the lab's own idle), then check the clip is in the exact mesh path above.
- A changed clip still looks old: restart the game. Cached clips do not update from a disk copy.
- `Close Fallout 4 before publishing animation files` or `... before updating a cached animation`: close the game.
- `This NPC already has a publisher binding: <id>. Update that identifier or roll it back first.`: roll back first or reuse the identifier.
- `Localized source plugins need string-table resolution` or `Light source plugins need compact FormID remapping`: use a regular, nonlocalized ESP.
- The game was interrupted during a test: close it, then click **Recover test profile** (or run `python test_session.py --recover`).

Checked offline only for new publications. The toolkit's notes say the newly published clips and the corrected lab wave have not been confirmed in game and need your test. Report what you see: T-pose, limb twist, foot sliding, snapping at each restart.

### 1.10 Custom creatures from a donor

A donor is a vanilla creature. You animate on its skeleton and the toolkit copies its behavior files, so the game's own creature graph plays your clips.

**You need**

- `Fallout4 - Animations.ba2` and `Fallout4 - Meshes.ba2` in the game's `Data` folder. The toolkit reads them and never changes them.
- A folder of FBX clips named like the donor's clips (for example `walkforward_b.fbx`), or in the donor's folder layout (`default\neutral\walkforward_b.fbx`).

**Steps**

1. List the 31 vanilla creatures and their clip counts.

```bash
python creature.py donors
```

2. Import the donor's skeleton as a profile. The id defaults to the donor's name. Add `--id NAME` to choose another.

```bash
python creature.py profile molerat
```

3. See which donor clips your files cover.

```bash
python creature.py coverage dogmeat 'C:\Creatures\MyHound\FBX'
```

4. Read the output: how many donor clips are covered, FBX files that match no donor clip, the root-motion style and the events the donor clips carry. `--json FILE` saves the full report.
5. Build. `--clone-as` makes a new creature folder under `Meshes\Actors`.

```bash
python creature.py build dogmeat 'C:\Creatures\MyHound\FBX' 'C:\Creatures\MyHound\Out' --clone-as myhound
```

6. Useful options: `--no-fill` (do not copy uncovered donor clips), `--profile FILE` (use another profile), `--mapping FILE` (your bone map), `--no-annotations` (do not copy donor events), `--allow-override` (write a vanilla creature's own folder).
7. In the app: the **Creatures** tab has **Donor creature**, **List donors**, **FBX folder (donor clip names)**, **Output folder (staging)**, **Clone as new folder name**, **Import donor profile**, **Check coverage** and **Build creature**. Leave the clone name empty only for a staging folder. Different bone names: use **Make bone map** (1.4).

**What the build does**

- Converts each covered clip with `retarget` on and the donor clip's root-motion style (in place, planar or full).
- Copies the donor clip's events onto your clip, stretched to its new duration, unless your FBX has its own `.annotations.json`.
- With `--clone-as`: copies the donor's behaviors, skeleton and (unless `--no-fill`) uncovered clips.
- Refuses to write into `Data` over a vanilla creature without `--clone-as` or `--allow-override`.

**You should see**

- `dogmeat: 12/60 donor clips covered by FBX files; 0 FBX files match no donor clip.` (your numbers differ)
- `N clips converted, M failed, K donor files copied. Manifest: <output>\creature-myhound-manifest.json`
- Clips are in `<output>\Meshes\Actors\myhound\animations`. The manifest lists `warning` entries and `next_steps`.
- Warnings in the manifest: a duration more than 10% off the donor's (the graph may assume the donor's length), or a donor that travels while yours does not (the creature would move without stepping).

**If it goes wrong**

- `No vanilla actor folder named <x>`: run `donors` for the exact name.
- `Use a lowercase folder name with letters, digits and underscores for --clone-as.`: rename it.
- A clip in `failed` status: the manifest's `error` field says why. See 1.15.
- `missing_annotations` on a clip: the donor had no events to copy, or you passed `--no-annotations`. Without `HitFrame` attacks deal no damage. Add events (1.6).

**Still to do by hand** (the manifest says so too): point a new Race's behavior graph at the cloned project file in the Creation Kit, run the Creation Kit's `-GenerateAnimInfo` after installing, and provide a matching skeleton NIF and skinned meshes. The add-on's **Export selected skinned NIF + skeleton** (under **Model category**) makes them. The Race, physics and armor are outside this toolkit's creature builder.

Checked offline only. The manifest says `runtime_verified: false`. The staged molerat example (`examples\production-creature.json`) has not been loaded in game.

### 1.11 Behavior subgraphs

A behavior graph decides which clip an actor plays and when it switches. The **Behavior subgraphs** tab builds a small test graph from your clips, stages a test actor in the lab, makes the Creation Kit's animation data and can run a timed game test.

**You need**

- Converted clips for the same skeleton (`human_third` for the test actor). The editor converts FBX files for you.
- Java and the creature tutorial files configured in `config.json` (`java`, `hkxpack`, `behavior_resources`).
- `FAPAnimationLab.esp` in `Data`. Fallout 4 and the Creation Kit must be able to run on this PC. **Generate CK metadata** and **Build & test** start them.

This graph is an animation test, not a combat, locomotion or AI graph.

**Steps**

1. Open the **Behavior subgraphs** tab.
2. Click **New project** (it asks where to save the JSON, default `examples\MyBehavior.json`), or choose an existing **Behavior project JSON** and click **Edit clips**. Try `examples\behavior-linked.json` first.
3. In the window **Animation project - clips and transitions**, set **Project name**, **Test cell**, **Skeleton profile** and **Graph integration**. Keep **Linked core (tested)**. The other choices are **Native MT selector (experimental)** and **Root graph (diagnostic)**.
4. Click **Add clips...** and choose FBX or HKX files. The first clip is the default state. **Move up** changes the default. **Remove** deletes a row.
5. Select a row and set **Name**, **Loop**, **Then go to** (the state a one-shot returns to), **FBX root motion** (`in_place`, `planar`, `full`) and **Actor action**. Click **Apply row changes**. A one-shot such as a wave: untick **Loop** and set **Then go to** to `Idle`.
6. Click **Save project** (or **Save project as...**).
7. Back on the tab, click **Build & check**. It converts the FBX files, builds and checks the graph, stages the test actor, compiles its script and generates the Creation Kit's metadata. You do not pick intermediate files.
8. Click **Open project report** to see the linked results.
9. Optional: click **Build & test**. It adds a timed game probe (120 seconds for the linked example). It starts Fallout 4, then restores your INI files and plugin lists. **Stop** cancels the metadata step or closes only the game it started.
10. Click **Publish checked project** only after every check passes. To undo it, use **Roll back installation** on **Checks and projects** (1.9).

**State graph designer**

1. Click **Edit state graph**. The window **Animation Studio — State Graph** opens.
2. Choose **From** and **To**, type an event name (default `FAP_CustomTransition`), and click **Add transition**. **Remove selected** deletes one.
3. Click **Save with rollback receipt**. The edit is saved with a receipt and refused if the project changed at the same time.
4. A transition needs a game test and **Build & check** before publication. Each source state and event pair can have one destination. Conditions and layered graphs are not supported.

**Project JSON you may edit** (`examples\behavior-linked.json` is the model): `id`, `profile`, `output`, `states` (each with `name`, `animation`, `event`, `loop`, `return_to`, `action`), `transitions`, `entry_mode` (`linked`, `subgraph`, `direct`), `blend_seconds`, `probe_seconds`, `ck_timeout_seconds`. Paths are relative to the JSON file.

**You should see**

- A summary in the tab and an HTML report. Every run keeps its own report under `<output>\runs\`, and `<output>\latest-run.json` points to the newest.
- After **Build & test**: `runtime-probe.json` and `runtime-papyrus.log` beside the metadata report. `accepted=True` only means the game accepted the request. State entry, clip clocks and visual quality are reported separately. A one-shot must return to its state on its own to count, and a manual request does not.
- Unchanged conversions, graphs and metadata are reused after a hash check. Runtime evidence is captured again every time.

**If it goes wrong**

- A check fails or a clip, file or binding is missing from the metadata coverage: the report names it. Fix it and run **Build & check** again.
- The Creation Kit step times out: `ck_timeout_seconds` is the limit. The sandbox is under `Tools\FAPBehaviorSandboxes\<project>`.
- The test actor stays in its bind pose with **Native MT selector (experimental)**: use **Linked core (tested)**.
- A test game stalls on start: do not run it from the main game folder. Use the sandbox the tab uses. The toolkit's notes record a stall of a direct main-folder launch that is not explained.
- After an interrupted test, close Fallout 4 and use **Recover test profile** on the **Game test** tab.

Verified in game on 22 and 23 October 2026 for the demo project, in the toolkit's isolated test sandbox (Idle, Wave and Dance played, and Wave returned to Idle by itself). This does not cover production gameplay. The state graph designer was checked offline only (pack and unpack readback). Native selection is experimental.

### 1.12 NPC locomotion controller

This builds a walking, running and turning controller prototype: a behavior graph with five movement clips plus a compiled Papyrus script that picks the clip from the actor's speed and turn rate.

**You need**

- Either the five vanilla neutral movement clips (the builder takes them from your `Fallout4 - Animations.ba2`), or five clips of your own.
- Blender, HCT and the Papyrus compiler installed, as in 1.0.

**Roles**

| Role | Kind | Vanilla clip used |
|---|---|---|
| `Idle` | loops | `posea_idle1` |
| `Walk` | loops | `walkforward` |
| `Run` | loops | `runforward` |
| `TurnLeft` | plays once, returns to `Idle` | `turninplaceleft45` |
| `TurnRight` | plays once, returns to `Idle` | `turninplaceright45` |
| `Jog`, `Sprint` (extra) | extra speed tiers | `jogforward`, `sprintforward` |
| `StartWalk`, `StopWalk` (extra) | play once: Idle to Walk, and Walk to Idle | `stand_to_walk`, `walk_to_stand` |

**Steps**

1. Copy `examples\production-locomotion-vanilla.json` and edit the copy. The original uses the vanilla clips:

```json
{"kind": "locomotion", "id": "FAPVanillaMotionDemo", "vanilla_clips": true, "output": "../test-output/production/locomotion-vanilla"}
```

2. To add extra roles from vanilla, add `"extra_roles": ["Jog", "Sprint", "StartWalk", "StopWalk"]` (any of those four). `extra_roles` works only together with `vanilla_clips`.
3. For your own clips, replace `vanilla_clips` with `"clips"`. All five main roles are required. Each value is a path, or `{"animation": "path.hkx", "root_motion": "planar"}`. Add the extra roles to `clips` as well.
4. Optional settings: `walk_threshold`, `jog_threshold`, `run_threshold`, `sprint_threshold` (units per second), `turn_threshold_degrees_s` (25), `hysteresis_units_s` (5), `smoothing_s` (0.3), `min_state_s` (0.3), `interval` (0.15), `blend_seconds` (0.2) and `profile` (`human_third`).
5. Build it.

```bash
python production_authoring.py examples/production-locomotion-vanilla.json
```

6. Or build it inside the tab **Checks and projects**: put a production build JSON in **Production build JSON** and click **Build production project** (`examples\production-build.json` is the model). Run `python production_build.py PROJECT.json` for the command-line form. Run it again to reuse unchanged outputs.
7. Open the output folder and read `locomotion-report.json`.

**Reading `locomotion-report.json`**

- `clips`: for each role the duration, travel (units), `speed_units_s`, `yaw_degrees` (positive is left), whether it has root motion, and its event and footstep counts. For vanilla clips, `events_copied` shows how many events were carried over.
- `thresholds`: the speed at which each tier starts, with a `source`. Gates you leave out are worked out from the clips: Walk starts at 40% of the Walk clip's speed, and each later tier at the midpoint between its clip speed and the tier below. If a clip has no usable speed, the defaults apply (Walk 15, Jog 150, Run 250, Sprint 400 units per second). Gates you set yourself win. A set gate that is not above the one below stops the build.
- `controller`: the smoothing, hysteresis and hold settings the script uses. Hysteresis applies to every gate in both directions. Walk, Jog, Run and Sprint hold for at least `min_state_s`.
- `warnings`: Idle moves, Walk or Run does not move forward, a tier is not faster than the one below, a tier has no `Foot*` events, a turn goes the wrong way, or a turn barely turns.

**You should see**

- In the output folder: `behavior-project.json` (a normal behavior project), `<id>Motion.psc` and `.pex` (the compiled script), `locomotion-report.json`, `authoring.json`, plus `clips` and `rebaked` for vanilla runs.
- The command's JSON ends with `thresholds` and `warnings`. The reminder in `scope` says this is a discrete event-driven prototype for a dedicated actor.
- You can open `behavior-project.json` in the **Behavior subgraphs** tab (1.11) for **Build & check**.

**If it goes wrong**

- `Locomotion needs Idle, Walk, Run, TurnLeft and TurnRight clips`: add the missing roles.
- `Unknown locomotion role(s): ...`: use only the role names in the table.
- `Missing locomotion clip: <path>`: the path is wrong (paths are relative to the project file).
- `Native locomotion rebake failed for <role>`: Blender could not rebake the vanilla clip. Look at the `<role>-rebake.log` in the output folder.
- `Generated script failed compilation`: see `papyrus.log` in the output folder.

The sources do not give steps for attaching the compiled script to an NPC in the Creation Kit. Treat it as a prototype. Blend spaces, AI integration, strafe and back movement are not included.

Checked offline only: clip checks, script compilation and packed graph. The notes say the controller and the new Jog, Sprint, StartWalk and StopWalk states have not been tried in game.

### 1.13 Walk along a path

This builds an animation of a human walking a path you draw as points, and plays it in the lab with real extracted movement and turning.

**You need**

- `Fallout4 - Animations.ba2` in `Data`. The builder reuses the installed neutral walking cycle and does not ship game animation.
- Blender and HCT, as in 1.0.
- The setup from 1.11 for **Build & test** (Creation Kit, a configured `java`).

**Steps**

1. Edit `examples\walk-path.json`. The shipped values are:

```json
{"output": "../examples/PathWalk", "points_m": [[0, 0], [0, 4], [3, 4], [3, 7]], "corner_radius_m": 0.6, "speed_m_s": 1.3, "units_per_meter": 70, "fps": 30}
```

2. `points_m` is an open path in metres, starting at `[0, 0]`. The first segment should face the actor's local +Y direction. Keep the route inside the lab room (it has no navmesh and avoids no obstacles). The shipped route is about 9.55 metres.
3. Build the clip: open the **Behavior subgraphs** tab and click **Build walking example**. The project field switches to `examples\behavior-path-walk.json`.
4. Or from the command line:

```bash
python walk_path.py examples/walk-path.json
```

5. Run the build and the game test: click **Build & test** on the tab, or:

```bash
python behavior_workflow.py examples/behavior-path-walk.json --test
```

6. To watch the installed demo without rebuilding, double-click **Launch Walking Demo.cmd**. It opens `FAPAnimationLab` in the isolated test setup for up to five minutes. Exit Fallout 4 normally when you finish.
7. For your own traveling FBX, use **Edit clips** (1.11): set **FBX root motion** to `planar`, untick **Loop**, set **Then go to** to `Idle`, and tick **Reset actor to start after finishing**. An existing HKX must already contain extracted motion.

**You should see**

- Files in `examples\PathWalk`: `PathWalk.blend` (the 95-bone armature and an editable path overlay), `PathWalk.fbx`, `PathWalk.hkx` and `path-walk-report.json`.
- In the lab: the walker (**Subgraph Test Actor**) walks forward, turns right, turns left and walks on. It blends to Idle at the end, a script puts it back at its starting position and heading, and the cycle repeats. No pathfinding or scripted movement drives it.
- The test records measured travel, heading changes and resets. A reset project must complete two cycles. The tolerances are up to 75 units for the endpoint (scaled by route length) and 2 units and 2 degrees for the reset.

**If it goes wrong**

- The walker does not move: the clip must have extracted motion and the state must be animation-driven. The tab's clip editor sets this for **Reset actor to start after finishing**.
- A first unattended game launch recorded no events. The notes record that a focused retry passed. Keep the game window focused while it starts.
- Edited a generated example: keep a copy first. Rebuilding replaces them.
- `Launch Walking Demo.cmd` needs the isolated setup. The notes say a direct launch from the main folder stalled once and was not resolved.

Verified in game on 23 October 2026 in the toolkit's isolated test sandbox: two cycles with about 90 degrees in each turn, an endpoint error under one game unit and an exact reset (`behavior-projects\FAPPathWalk\final-verification.json`). This does not cover foot contact, collision or general AI movement.

### 1.14 Quality checks

These tools look for problems that the conversion's file checks cannot see. Their results are warnings to review, not proof that an animation is good.

**You need**

- A finished HKX. For the visual comparison, two saved preview `.blend` files (1.8).

**Steps: pose diagnostics**

1. The app runs them after conversion when **Run pose diagnostics after desktop conversion** is ticked (**Checks and projects** tab, on by default). Tick **Animation is intended to loop** to check the loop seam.
2. Run them on any clip by hand.

```bash
python workflow.py quality exports/HandWave.hkx --profile human_third --loop
```

3. Or use **Analyze animation** after choosing **HKX to inspect** on **Checks and projects**. The report is `NAME.hkx.quality.json`.
4. Warnings it can raise: loop poses more than 2 game units or 5 degrees apart, large frame-to-frame pose jumps, possible foot sliding, and wrist and chest closeness. These are coarse joint checks, not mesh collision.

**Steps: event audit**

1. Check that required events exist and sit inside the clip.

```bash
python event_audit.py exports/Attack.hkx --required HitFrame attackStop --report audit.json
```

2. The command prints the report and exits with 1 when something is missing. For timing rules (event, time, count, tolerance), use an `events` task in a production build (`{"event": "HitFrame", "time": 0.4, "count": 1, "tolerance": 0.03}`). The command line itself only checks presence and range.

**Steps: before and after comparison**

1. Compare two clips, for example before and after a correction.

```bash
python workflow.py compare before.hkx after.hkx --loop --report comparison.json
```

It reports joint movement, foot-slide candidates and root-motion summaries.

2. Compare saved previews from two versions as pictures.

```bash
python visual_regression.py --before before/pose.blend --after after/pose.blend --frames 1,60 --output compare-out
```

It renders both and reports `rgb_rms` and `changed_pixel_fraction` per frame (`--threshold` defaults to 0.02). Use the same body, camera and render settings. It cannot tell you whether a change is good.

**Contact correction (foot planting)**

An optional step that locks feet that look planted. It is off unless you ask for it.

1. Write a settings file. `examples\contact-corrections.json` is a safe start (`auto_feet` on, `height_band_units` 1.5, `max_speed_units_s` 15, `min_frames` 4, `blend_frames` 3, `max_correction_units` 8).
2. For exact control, set `auto_feet` to `false` and add `"contacts": [{"bone": "LLeg_Foot", "start": 1, "end": 31}]`. Frames are one-based and `end` is included. Ranges cannot overlap on one foot.
3. Convert with it.

```bash
python pipeline.py convert 'C:\Animations\Walk.fbx' 'C:\Animations\Walk.hkx' --retarget --corrections examples/contact-corrections.json --overwrite
```

4. Try the shipped project first. On **Checks and projects**, set **Workflow project JSON** to `examples\contact-wave.project.json`, click **Check project**, then **Run project**. It writes to `test-output\contact-demo`, builds a preview and has no NPC target.

```bash
python workflow.py check examples/contact-wave.project.json
```

5. Inspect the preview before you use the result. Detection uses height and speed on a flat, still floor. Stairs, moving platforms and intended slides need different handling. Legs that cannot reach their target fail instead of stretching.

**You should see**

- `NAME.hkx.quality.json` with a `warnings` list (empty is fine).
- For contact correction: the log line `Contact correction: N foot segment(s) baked; inspect the preview before publishing.` and a `contact_correction` block in the receipt.

**If it goes wrong**

- `Missing required event: <name>`: add it (1.6).
- `Out-of-range event`: an event time is past the clip's end.
- `Unknown correction setting: ...` or `Each contact needs bone (LLeg_Foot/RLeg_Foot), start and end`: fix the settings file.
- `Visual regression failed`: see `render.log` in the output folder. The preview needs a saved camera, and frames must lie inside its range.

Checked offline only. The audit does not show that the game delivers an event or applies damage. Contact correction does no runtime IK and does not touch hand and body penetration.

### 1.15 Troubleshooting

Most messages name a log file. Job logs are in the clip's job folder, `<export folder>\.fo4-animation-jobs\NAME-<code>\`. Start with `hkt-to-hkx.log` for Havok problems, `retarget-fbx.log` for retarget problems and `inspect-fbx.log` for timing problems.

| Symptom | Likely cause | What to do |
|---|---|---|
| `Unsupported FBX frame rate ...` | The scene or take is not 24, 25, 30, 48, 50, 60, 100 or 120 fps | Set the Blender scene to 30 fps and export again (1.2) |
| `Missing bones: ...` or `Wrong parent for <bone>` | The rig does not match the profile | Turn on retargeting, or fix the hierarchy (1.4) |
| `FBX must contain exactly one armature with every bone in the selected game profile.` | Wrong profile, retargeting off, or two armatures | Check the profile; select only the armature when exporting |
| `Expected exactly one armature` or `one animation take/action` | More than one armature or action in the FBX | Export the selected armature and one action only |
| `Missing essential mappings: ...` | A required humanoid bone is not found | Add it to the bone map or set it to `null` (1.4) |
| `Ambiguous source names; provide explicit mappings` | Two source bones fit one game bone | Name the right one in the map |
| `the Root moves or turns, which in_place mode does not allow` | `in_place` chosen but the Root moves | Use `auto`, `planar` or `full` (1.5) |
| `Output exists: ... Choose another name or enable replace.` | An HKX with that name is already there | Tick **Replace exports (keep backups)** or pass `--overwrite` |
| `Cannot replace <file>: another program has it open. Close it in the Creation Kit, NifSkope or the game, then retry.` | The HKX is open elsewhere | Close that program and run again. No `.tmp` files are left behind |
| `Source changed while copying. Save it again, then retry.` | The FBX was still being written | Wait until Blender finishes saving |
| `Autodesk FBX Converter could not read <file>; re-export it from Blender as a binary FBX` | An ASCII or unusual FBX | Export as binary FBX from Blender |
| `HKX duration ... differs from the FBX animation's ...` or `HKX has N samples but the timing-compensated FBX prepared M` | Havok's importer dropped or added a frame, so the clip would play at the wrong times | Convert again. If it repeats, read `inspect-fbx.log` in the job folder. `--legacy-timing` skips the compensation and drops the final frame, so it is not a fix |
| `Havok reported errors or no successful completion summary. Inspect hkt-to-hkx.log.` | HCT failed | Read `hkt-to-hkx.log` and `hct-detail.log` in the job folder |
| `HKX content validation failed: ...` or `Root motion validation failed: ...` | The decoded clip differs from what was asked | Read the listed errors and compare with the receipt of a working clip |
| `Annotations from <file>: ...` | Bad event file | Check each event has `time` or `frame` and sits inside the clip (1.6) |
| Batch or watch reconverts a clip you did not change | A tracked setting differs from the last run (profile file, mapping file contents, `--footsteps`, `--loop` with footsteps, motion) | Use the same flags every run (1.7) |
| Stale receipt: you replaced or edited an HKX by hand and `batch` converts it again | The HKX's hash no longer matches its receipt, so the clip counts as changed | Edit clips only through `annotate`, which updates the receipt |
| `Warning: <receipt> does not describe the clip that was edited; left unchanged.` | The receipt belongs to other bytes | Batch will treat the clip as changed. Reconvert from the FBX |
| `Warning: replacing <clip>, whose annotations were edited with 'annotate'` | A reconvert is discarding your hand edits | The previous clip is saved in the job folder. Copy the events back with `annotate --set` |
| `Invalid corrections file ...` | The corrections JSON is wrong | Fix it. Batch stops before converting anything |
| `Close Fallout 4 before publishing animation files` | The game is running | Close it, then publish again |
| `Refusing to replace a file edited after installation: ...` | You changed an installed file after publishing | Keep your edit, or restore the file, then retry the rollback |
| `Enable the required master first: <name>` | A master plugin is not enabled | Enable it in your plugin manager |
| Clip looks old in game after an update | The game caches clips | Restart the game |
| Actor in T-pose or not moving | Clip does not match the actor's skeleton, or the graph does not accept the idle | Check the profile and path (1.9); try `playidle FAPDemoIdle` in the lab |
| Many job folders piling up | Every conversion keeps its working files | `python pipeline.py clean` lists them, `--apply` deletes (below) |

To list old job folders:

```bash
python pipeline.py clean
```

By default it scans `exports` and `test-output` for folders older than 14 days that no receipt refers to. Add folders after `clean` to scan others and `--days N` to change the age. Nothing is deleted until you add `--apply`:

```bash
python pipeline.py clean --days 14 --apply
```

In the app, **Clean old jobs** does the same after asking. Validated HKX files and their receipts always stay.

Checked offline only: the messages above are quoted from the pipeline's code and docs, not from a fresh run.


## Part 2: Meshes and collision

This part covers the tools that make or fix 3D models for Fallout 4: collision for static objects, vegetation wrapped around a mesh, skinned models with a matching skeleton, a moving door built from parts, and the tools that install your files and undo the install. Trains, tracks planned from a route, and other vehicles are in Part 3.

Words used in this part:

- **NIF**: the Fallout 4 model file (`.nif`). It holds the shapes, the material names and, optionally, collision and animation.
- **Collision**: an invisible shape the game uses for physics (walking, bullets, objects resting on things). It is separate from the visible model. A simple collision shape is cheaper for the game than the full model.
- **Static**: an object that never moves, such as a wall, a rock or a building piece. All the collision tools in 2.1 and 2.2 are for statics only.
- **PyNifly**: a free third-party Blender add-on that reads and writes NIF files. Our tools use it for export. They need version 29.1.0 or newer.
- **Add-on**: a plug-in for Blender. You install it from a `.zip` file.
- **Data folder**: the `Data` folder inside the Fallout 4 install. Meshes, materials, textures and plugins go in subfolders of it.

### 2.0 Which tool does what

Use this table to find the right tutorial. Paths are under `D:\SteamLibrary\steamapps\common\Fallout 4\Tools`.

| Task | Tool | Where it lives |
|---|---|---|
| Collision for a static mesh, exported as a NIF | Fallout 4 Auto Collision (Blender add-on) | Blender: Object Properties > Fallout 4 Auto Collision. Folder `BlenderAutoCollision` |
| Check that a doorway or hollow shape stays open | Same add-on, status lines under the panel | Same panel |
| Vines, leaves, roots, branches, moss and dirt on a mesh | Verdant Wrap (Blender add-on) | Blender: Object Properties > Verdant Wrap. Folder `BlenderOvergrowth` |
| Game-ready overgrown asset (NIF, materials, textures, LODs) | Verdant Wrap, Fallout 4 Output section | Blender: Object Properties > Verdant Wrap > Fallout 4 Output |
| Skinned model plus a matching skeleton | Fallout Animation Studio (Blender add-on) | Blender: 3D View sidebar > **Fallout** tab. Folder `FalloutAnimationPipeline` |
| A moving mechanism such as a door | `production_authoring.py` with a mechanism project file | `FalloutAnimationPipeline` |
| Collision for several objects from a saved `.blend`; ragdoll capsule preview | `blender_physics_fit.py` | `FalloutAnimationPipeline` |
| Bundle files into a mod, install it, undo the install | `asset_package.py`, `workflow.py rollback` | `FalloutAnimationPipeline` |
| One-off scripts for the Railway Track Kit | `RailwayTrackKitIntegration` scripts | `RailwayTrackKitIntegration` |
| Trains, routes, vehicles | Animated objects tab, route planner | Part 3 |

**Install the two Blender add-ons from their `dist` zips**

You need Blender (the sources were tested with Blender 5.2.2 LTS; both add-ons declare Blender 4.1 as the minimum) and PyNifly 29.1.0 or newer.

1. Install PyNifly first. Open **Edit > Preferences > Add-ons**, open the menu (the small arrow at the top right), choose **Install from Disk**, and pick `BlenderAutoCollision\reference\io_scene_nifly-29.1.0.zip`. The Auto Collision README says this is an unmodified official download. Enable it. If you already have an older PyNifly, back it up first and restart Blender after upgrading so the old library is not still loaded. The Auto Collision README found PyNifly 28.0.0 on the author's PC and left it alone, so check your version.
2. Install Auto Collision: **Install from Disk**, pick `BlenderAutoCollision\dist\fo4_auto_collision-1.1.0.zip`, enable **Fallout 4 Auto Collision**.
3. Install Verdant Wrap: **Install from Disk**, pick `BlenderOvergrowth\dist\verdant_wrap-1.3.0.zip`, enable **Verdant Wrap - Vines, Moss and Dirt**. Its Fallout 4 export needs PyNifly and Auto Collision to be enabled too.
4. Install Fallout Animation Studio (needed for 2.5): **Install from Disk**, pick the newest zip in `FalloutAnimationPipeline\dist` (`FalloutAnimationStudio-3.3.0.zip`). Enable **Fallout Animation Studio**. If an older version was installed by the pipeline, restart Blender.

**You should see** the panels named in the table. If a panel is missing, select a mesh first: both Object Properties panels only appear for mesh objects.

**If it goes wrong**

- The Auto Collision export button is greyed and the panel says "Export needs PyNifly 29.1.0+ enabled": PyNifly is missing, disabled or too old.
- Neither add-on needs an internet connection, an API key or paid software.

---

### 2.1 Automatic collision for a static mesh

Make a collision shape for a Fallout 4 static object and export a NIF that has the model, the collision, and the flags the game expects.

**You need**

- A static mesh in Blender: no armature, shape keys, animation, Blender rigid body or zero scale. The add-on refuses those.
- PyNifly 29.1.0+ and Fallout 4 Auto Collision enabled (see 2.0).
- A folder to export to. It must already exist.
- Your model at your normal Fallout export scale. Blender units are written as NIF units; the add-on does not convert metres to Fallout units. One NIF unit is about 1.4 cm (the README uses 70 units per metre).

**Steps**

1. In Object Mode, select your original mesh. Do not select a green wireframe copy; the panel only works on the original.
2. Open the Properties editor, **Object Properties** tab, and find the **Fallout 4 Auto Collision** panel.
3. Tick **Automatic Collision**. The collision is built at once and shown as a green wireframe. The wireframe follows the mesh, is left out of renders, and cannot be clicked, so it will not get in the way of selecting your mesh.
4. Keep the starting values: **Collider** = Reduced, **Max Deviation** = 2, **Planar Cleanup** = 0.
5. Read the status lines. They give the triangle count against your budget, how far the collision strays from the mesh, and what the opening check found.
6. After you edit the mesh or change a setting, click **Rebuild Collision**. The add-on does not watch your edits.
7. Click **Export Fallout 4 NIF** in the same panel and choose a `.nif` file name in an existing folder. Do not export through the normal PyNifly menu: that skips the root node, flags and checks below.
8. To remove the collision, untick **Automatic Collision**. Your mesh, materials and transforms stay as they were.

**Settings that matter**

- **Collider**: *Reduced* (default) uses as few triangles as it can while staying within Max Deviation and keeping openings open. *Full detail* keeps every triangle. *Convex pieces* breaks the shape into convex parts (see 2.2).
- **Max Deviation**: the largest allowed gap between collision and mesh, in NIF units. Raise it for fewer triangles and a looser fit. Not shown for Full detail.
- **Voxel Proxy for Closed Meshes** (Reduced only): also tries a blocky rebuild of a watertight mesh and keeps whichever valid result is smaller.
- **Max Pieces** (Convex only, default 24): the most convex parts. Parts made by the outside CoACD or V-HACD tools are limited to 32 vertices each.
- **Planar Cleanup**: merges nearly flat interior edges. Leave at 0 to keep every triangle.
- **Triangle Budget** (default 4,000): a soft target. Going over adds OVER BUDGET to the status and still builds. The README says this default is a starting point, not a measured Fallout 4 limit.
- **Triangle Limit** (default 50,000): a hard stop. A bigger result is refused instead of silently degraded.

**What the export checks**

The add-on writes to a temporary file, reads it back, and replaces your destination only if all of these pass: the Havok flag is set on the root, the file has visible geometry and exactly one collision object, the collision is a `bhkNPCollisionObject` with body ID 0, the shape is compressed-mesh geometry with faces, and the collision is static layer 1 and not dynamic. If a check fails, the old file at the destination is kept.

**You should see**

A status like "N triangles (X% of 4,000 budget) ... all P clear probe rays stay clear, no leaks", and after export the message "Exported and checked <name>.nif; test in Fallout 4 next".

**Verification level (from the README)**: tested in Blender 5.2.2 with PyNifly 29.1.0 on Linux (48 checks); the README says the Windows Blender run is pending. **Fallout 4 runtime collision has not been tested.** The add-on does not create a plugin or place anything in Data.

**To test in the game**: put the NIF under your mod's `Meshes` folder, make a new Static record in the Creation Kit that uses it, place a reference in a test cell, and check walking, standing on surfaces, doorway clearance and bullet impacts. The README calls this step required before you can call the asset in-game verified.

**If it goes wrong**

- "Static meshes only: skinned meshes and shape keys are unsupported", "Animated objects/parents are unsupported" and similar: remove the listed feature, or make a static copy for collision.
- "Mesh already has a PyNifly collision link; remove it explicitly first": you duplicated a mesh that already had collision. Untick the box on the copy and delete its `pynCollisionTarget` custom property.
- "Switch to Object Mode first": leave Edit Mode.

---

### 2.2 Collision for hollow or walk-through shapes

Keep doorways, arches and tunnels open for the player while still giving walls their collision.

A **concave** shape has dents or holes you can fall into or walk through (a doorway, a ring, a bowl). A **convex** shape has none: every straight line between two points inside it stays inside it. A **convex hull** is the smallest convex shape around some points, like cling film stretched over them. A convex hull would fill a doorway, so a plain hull is the wrong tool for it. This add-on's Reduced and Full detail colliders are concave and keep the opening.

**You need**

- A static mesh with a real opening (a hole in the geometry).
- The Auto Collision panel working as in 2.1.

**Steps**

1. Select the mesh and tick **Automatic Collision** with **Collider** = Reduced.
2. Read the last status line. "all N clear probe rays stay clear, no leaks" means the opening check passed. The check fires straight lines (rays) through the mesh's bounding box on a 3 x 40 x 40 grid. A line that passes cleanly through your mesh must also pass through the collision. A line that hits your wall four times out of five (with neighbours offset by Max Deviation) must hit the collision too.
3. If the status says "WARNING: x of y clear probe rays blocked, z rays leak through walls", lower **Max Deviation** or switch **Collider** to Full detail, then click **Rebuild Collision**. In Reduced mode the add-on already tries several simplification levels and only keeps one that passes; Full detail always passes.
4. Only use **Convex pieces** if you want rounded, gap-filling collision (the README suggests clutter-like statics). Pieces fill concave gaps on purpose, so the check reports a warning instead of rejecting. The README measured that Reduced gave the fewest triangles and the closest fit on both its test shapes.
5. Export as in 2.1.

**Try it on the supplied example**

Enable the add-on, then open `BlenderAutoCollision\test-output\collision-demo.blend`. It is a doorway. Its exported `collision-demo.nif` sits beside it. The README says these are collision fixtures, not finished textured assets.

**Limits of the opening check (from the README)**

- Rays grazing an edge are not judged.
- Openings that run only diagonally are not probed.
- Voxel Proxy is skipped for open shells such as a building or vehicle body.
- One selected mesh per NIF. Disconnected parts inside that one mesh are fine.
- No moving or animated collision, no collision for characters, armor, ragdolls, animated doors or movable clutter, and no navigation mesh.

**You should see**

For a doorway, a green wireframe that follows the walls and leaves the gap clear, and a passing status line.

**If it goes wrong**

- The collision closes the doorway: check **Max Deviation** (a large value allows a coarse fit) and use Full detail.
- The status says OVER BUDGET: it still builds. Raise **Max Deviation** or simplify the source mesh.
- Result refused as too large (more than the **Triangle Limit**): use Reduced, a larger Max Deviation, or a simpler mesh.

---

### 2.3 Overgrowth: wrapping a mesh in vegetation

Cover a mesh with vines, leaves, roots, branches, moss and dirt, each as a separate removable layer. This is a Blender authoring tool; the game export is 2.4.

**You need**

- A mesh with usable faces. Convert curves and text to Mesh first. Make linked or library assets local. Realize Geometry Nodes instances.
- Verdant Wrap enabled (see 2.0).

**Steps**

1. In Object Mode, select the original mesh and open **Object Properties > Verdant Wrap**.
2. Tick **Automatic Overgrowth**. Vines, leaves, moss and dirt are generated at once.
3. Use the **Vines / Leaves / Moss / Dirt** toggle buttons to choose layers. They rebuild immediately. **Roots** and **Branches** are separate toggles and start off.
4. Expand **Generation Settings** and adjust the controls below. These take effect when you click **Rebuild Overgrowth**.
5. Switch the viewport to **Material Preview** or **Rendered**. Solid view does not show the moss and dirt masks.
6. To restyle a layer, expand **Live Materials and Textures**. For Leaves, Vines, Moss (and Roots and Branches when enabled) drop a Blender material into **Material**, or a texture into **Base Color Image**, or use the folder button to load an image file. These change at once with no rebuild.
7. To inspect or edit the generated meshes, click **Select Generated Meshes**. Then reselect the source to change settings.
8. Untick **Automatic Overgrowth** to remove only the layers this add-on made.

**The controls in plain words**

- **Random Seed**: same seed, same result.
- **Vine Count**, **Wrap Turns**, **Wrap Axis**: how many vines start, how many times each circles the object, and around which axis (X, Y, Z or the longest side).
- **Stem Radius**, **Stem Sides**, **Path Samples**: stem thickness (as a fraction of the object's longest side), roundness, and how closely a vine follows corners. Raise Path Samples on detailed or sharp meshes.
- **Leaf Size**, **Leaf Spacing**: also fractions of object size.
- **Root Count / Length / Radius / Forks per Root / Outward Spread / Ground Height Offset**: roots start low, crawl down, and spread near the base. The ground is an invisible plane at the object's lowest world Z plus the offset; it is not a detected ground mesh.
- **Branch Count / Length / Radius / Forks per Branch / Upward Growth / Leaves on Branches**: branches start high and grow outward and up; they stop when they hit the source mesh.
- **Moss Coverage**, **Dirt Coverage**: how much of the surface is covered. Zero leaves that layer out.
- **Moss Upward Bias**, **Dirt Lower Bias**: moss prefers up-facing surfaces, dirt prefers low areas.
- **Patch Frequency**: higher values mean smaller patches.
- **Surface Offset**: gap between the surface and the moss or dirt shell. Raise it if the surface flickers.

**What to know**

- Generated objects are parented to your mesh, so moving the source moves them. They are a snapshot: after changing the mesh, modifiers, shape keys or armature pose, click **Rebuild Overgrowth**.
- Rebuilding replaces generated objects, including any hand edits. To keep an edited copy, duplicate it and clear its `verdant_source` custom property.
- It refuses zero-scale objects and meshes over 200,000 vertices or faces, and stops at 20,000 leaves per build.
- Roots and branches are tapered tubes. Forks overlap rather than blend smoothly. Counts and lengths are targets, because obstruction can shorten a path.
- This is a procedural tool, not a plant simulation. It follows the outside surface and does not promise a vine in every recess.

**You should see**

A status line such as "N layers; N vines; N roots; N branches; N leaves."

**Verification level (README)**: tested in a background Blender 5.2.2 run (layers, seeds, save and reload, mirrored transforms). A full mouse drag-and-drop of a material onto the slots was **not** confirmed; picking from the list was.

**If it goes wrong**

- "Could not trace vine paths; try another Wrap Axis or more Path Samples."
- "No roots could grow; adjust length, seed, or ground height" (the same message names branches).
- "Leaf budget exceeded (20,000); increase Leaf Spacing."

---

### 2.4 Overgrowth: exporting a Fallout 4 asset

Turn the Blender overgrowth into game files: a NIF with collision, two LOD NIFs, BGSM materials and textures.

Terms: a **BGSM** is a Fallout 4 material file; it names the textures and sets how the surface is lit. A **LOD** (level of detail) is a cheaper copy of a model the game shows at a distance. A **bake** paints the look of one thing (here moss and dirt on the surface) into a texture. An **atlas** is one texture holding several images (here four leaf pictures and a bark strip). **DDS** is the texture format Fallout 4 loads. **texconv** is Microsoft's free command-line tool that makes DDS files from PNGs.

**You need**

- Overgrowth built as in 2.3, plus **Automatic Collision** ticked on the **same** source object (2.1). Foliage is automatically left out of the collision.
- PyNifly 29.1.0+ and Auto Collision 1.1+ enabled.
- An existing **Output Folder**: a Data folder, or better a staging copy of one.
- Optional: `texconv.exe`.

**Steps**

1. Select the source object. Open **Object Properties > Verdant Wrap > Fallout 4 Output** (collapsed by default).
2. Tick **Game Output**. The object rebuilds in game form: leaves become flat alpha-tested cards (2 triangles each), stems get fewer sides, and all foliage shares one atlas.
3. Set **Foliage Triangle Budget** (default 6,000, leaves and stems together), **Game Stem Sides** (4), **Atlas Size** (1024) and **Bake Size** (1024).
4. Set **Output Folder** and **Asset Name** (the name defaults to the object name). Set **texconv.exe** if you have it.
5. Leave **Normal Map Green** on DirectX (Y-) for now. The README could not confirm Fallout 4's convention. Check one baked normal map in the game before baking many assets; switch to OpenGL if lighting looks inverted.
6. Click **Rebuild Overgrowth** if you changed anything, then **Bake Surface**. Cycles paints your surface, with moss and dirt over it, onto a new copy called GameBase with its own UV map. This can take a while.
7. Click **Export Fallout 4 Asset**.

**What lands where**

Under your Output Folder (`<Asset>` is the Asset Name):

| File | Content |
|---|---|
| `Meshes\Verdant\<Asset>.nif` | Root with Havok flags and static collision from the source only; the baked base; one foliage shape |
| `Meshes\LOD\Verdant\<Asset>_lod_0.nif` | Base and stems at 40%, every 2nd leaf card; no collision |
| `Meshes\LOD\Verdant\<Asset>_lod_1.nif` | Base and stems at 10%, every 10th leaf card |
| `Materials\Verdant\<Asset>.bgsm` | Opaque, single-sided, baked textures |
| `Materials\Verdant\<Asset>_Foliage.bgsm` | Alpha test 128, two-sided, atlas textures |
| `Textures\Verdant\*.png` | Baked textures (`_d` colour, `_n` normal, `_s` red = specular, green = smoothness) and the atlas set (`<Asset>_Foliage_d/_n/_s`) |
| `Textures\Verdant\*.dds` | Same textures converted, only when **texconv.exe** is set (BC7 sRGB for `_d`, BC5 for `_n` and `_s`) |

The materials and NIFs refer to `.dds` names. If you did not set texconv, convert the PNGs yourself, for example:

```powershell
texconv -f BC5_UNORM -m 0 -o "D:\Staging\Data\Textures\Verdant" "D:\Staging\Data\Textures\Verdant\MyArch_n.png"
```

(The `_d` files use `-f BC7_UNORM -srgb` in the add-on.)

**Safe-write behaviour**: each NIF, main and LOD, is built under a temporary name `.verdant-*.nif` in the target folder and checked there. Only a NIF that passes replaces the existing file; on any error the old NIF is left unchanged and the temporary file is removed. Reading the code, this staging applies to NIFs. The BGSM files are written straight to their final path.

**You should see**

A status such as "Exported <Asset>: ... tris; LODs ... tris". If texconv was not set, it ends with "Convert the PNG textures to DDS (see README)." The LOD NIFs are meant for the object's distant LOD (the LOD mesh slots on the Static record, filled by xLODGen or the Creation Kit); that is not done for you.

**Not verified (README)**: loading in the Creation Kit, in-game look of the materials and alpha, the normal map convention, and LOD generation. No ESP is made. The 29-check game-output test ran with the Blender Python module on Linux; the Windows Blender run is pending.

**If it goes wrong**

- "Choose an existing Output Folder (a Data folder or a staging copy of one)": set a folder that exists.
- "Bake the surface first (Bake Surface)" or "Baked textures are missing; run Bake Surface again".
- "Enable Automatic Collision on this object; foliage is left out of it automatically": tick it in the Fallout 4 Auto Collision panel.
- "N vertices in one shape exceeds the NIF limit of 65,535; lower the triangle budget."
- A wrong texconv path stops the export; the error appears in the status line.

---

### 2.5 Export a skinned model with a matching skeleton

Export a **skinned mesh** (a mesh that bends with bones, such as a creature body or clothing) as a NIF together with a **skeleton** file (`skeleton.hkx`, the bone list Fallout 4 animations are built for) and a profile, so animations you make later fit the same bones.

**You need**

- A `.blend` with one armature and one or more meshes, each with an Armature modifier pointing at that armature.
- The armature object's location at 0, rotation at 0 and scale at 1 (apply them with **Object > Apply > All Transforms**). Otherwise the export stops.
- Fallout Animation Studio installed (2.0) and the pipeline folder set. Its default is `D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline`. The pipeline's `config.json` supplies the Blender path and the PyNifly reader (`BlenderAutoCollision\reference\pynifly-29.1.0`). Keep that reader folder in place.

**Steps**

1. In Blender, select the armature and its skinned meshes (nothing else; exactly one armature).
2. Open the 3D View sidebar (press N), **Fallout** tab. In the main block, set **Skeleton profile** to the new profile's identifier. It must be lowercase letters, digits, underscores or hyphens, starting with a letter (for example `my_creature`). Set **Output folder** (default `//FAPExports/`).
3. Set **Model category** to Humanoid, Creature, Weapon or Prop.
4. Click **Export selected skinned NIF + skeleton**. The add-on saves a copy of your scene and runs a hidden background Blender, so the window stays free.
5. Open `<Output folder>\model\job-<8 characters>\`.
6. Import the new skeleton as a profile. In the desktop pipeline app (**Launch Animation Pipeline.cmd**) click **Import skeleton profile** and choose the new `skeleton.hkx`. Or use the profile JSON from the job folder by its full path in a project's `profile` field. Command-line form:

```powershell
python profiles_manager.py import 'C:\Assets\skeleton.hkx' --id my_creature --category creature
```

**You should see**

The job folder holds `model.nif`, `skeleton.hkx`, `model-export.json`, `export.log`, a copy `source.blend` and `model.json`, and a profile JSON under `profiles\<8 characters>`. Before it accepts the NIF, the export checks that the file has geometry, at least one skinned shape, and that every bone name in the skin exists in the exported skeleton.

**Notes and limits**

- Units are your authored game units. There is no hidden 75x scaling.
- A failed run leaves no stale `model.nif`: the NIF is built and checked in a `.fap-staging-*` folder first. `skeleton.hkx` is the exception and is written directly.
- The report says `runtime_verified: false`. The files are compatible assets only. A custom creature still needs a race, behaviour graph, physics and game records.

**If it goes wrong**

- "Select one armature and its skinned mesh objects": your selection had zero or several armatures, or no mesh.
- "Apply armature object transforms before exporting a matching skeleton" (or "Apply armature rotation ..."): apply the armature's transforms.
- "<name> is not skinned to the selected armature": add the Armature modifier to that mesh.
- "NIF skin bones missing from skeleton": a vertex group names a bone the armature does not have. Read `export.log`.
- "Use a lowercase profile identifier ...": fix the **Skeleton profile** text.

---

### 2.6 A moving mechanism (door) from parts

Build a door (or similar) that moves between named states, as a NIF with one animation sequence per state, a Papyrus script that plays them when activated, and a small plugin with an activator. An **activator** is a placeable object the player can use. **Papyrus** is Fallout 4's scripting language. A **controller sequence** is an animation stored in the NIF (`NiControllerSequence`) that the game can play by name.

**You need**

- Blender (path read from the pipeline's `config.json`) and the Papyrus compiler installed with the game. The build compiles the script and fails if that fails.
- For your own geometry: a saved `.blend` where each part is a mesh object with no modifiers (apply them). For a trial, you can skip the `.blend`; the tool then makes plain box parts of the `size` you give.
- A project JSON file. Copy `examples\production-mechanism.json` to start.

**Steps**

1. Copy `FalloutAnimationPipeline\examples\production-mechanism.json` and edit it. Keys:
   - `kind`: `"mechanism"`. `id`: a short name starting with a letter (letters, digits and underscores, 40 characters at most). `output`: a staging folder, not inside the game's Data.
   - `source` (optional): your `.blend`, relative to the project file. `source_units_per_meter` (default 1) and `units_per_meter` (default 70) convert your scene to game units. `fps` defaults to 30.
   - `initial`: the starting state.
   - `states`: one entry per state with `sequence` (the NIF sequence name), `next` (the state that follows), optional `from` (the state whose pose it starts from) and `duration` in seconds.
   - `parts`: for each part, `name` (the object's name in your `.blend`, or any name for box parts), `size` (box parts only) and `poses`, which maps each state to `location` (metres, relative to the part's origin) and `rotation` (XYZ degrees).
2. Put each part's **object origin on its hinge**. A part from your `.blend` turns around its own origin, and a pose `location` is an offset from that origin. For a swinging door, set the origin at the hinge edge and give the open pose a `rotation` such as `[0, 0, 90]`. For a sliding door, use `location`, as the example does.
3. Build from the pipeline folder:

```powershell
python production_authoring.py examples/my-door.json
```

   Use `C:\Python314\python.exe` if `python` is not on your PATH. Run it from inside the pipeline folder and without the `-I` option: the scripts load their neighbours from that folder.
4. Look in the output folder. Open `Mechanism.blend` to inspect the result. Package it as in 2.8.

**How the states play**

A state with `duration` 0 is a rest pose and waits. Activating the object starts its `next` state. A state with a duration plays, then goes to its own `next` automatically. The example cycles Closed, Opening (1.2 s), Open, Closing (1.2 s), Closed, so the player activates once to open and once to close. Every state needs a `next` that exists.

**You should see**

In the output folder: `Mechanism.nif`, `Mechanism.blend`, `mechanism-model.json`, `<id>Mechanism.psc` and `.pex`, `FAPMechanism_<id>.esp`, `package-spec.json`, and `authoring.json` with file hashes. The NIF is built in a `.fap-staging-*` folder and replaces the old files only after the checks pass: it must contain every named sequence and every part must be animated.

**Limits (docs and report fields)**

- Visual movement only. The report says `collision_generated: false` and `gameplay_verified: false`: the door has no moving collision.
- The pivot rule and material appearance have **not** been checked in the game.
- The activator's size must fit in one record; a very large mechanism is refused.
- A part from a `.blend` with modifiers is refused ("Use static applied mesh parts"). Parts with a negative scale (mirrored) are exported right side out.

**If it goes wrong**

- "Initial mechanism state missing" or "Mechanism next state missing: <state>": fix the `states` block.
- "Use a short identifier beginning with a letter": rename the `id` or a state or sequence.
- "Mechanism model failed; read ...\mechanism-blender.log": open that log.
- "Author into a staging directory outside game Data": change `output`.

---

### 2.7 Static collision and ragdoll fitting from the pipeline

Run Auto Collision on several objects in a saved `.blend` in one go, or make an editable capsule-and-joint sketch over an armature. Read this as a convenience wrapper; for one object use 2.1.

A **ragdoll** is the floppy body physics a character uses when it dies.

**You need**

- The Auto Collision add-on folder beside the pipeline (`Tools\BlenderAutoCollision`) and the PyNifly reader from 2.5.
- A project JSON file. No example file is supplied, so these keys come from the code. Static collision:

```json
{"kind": "static_collision", "source": "MyScene.blend", "output": "collision-out",
 "objects": ["Wall01", "Arch02"], "triangle_limit": 50000}
```

  Ragdoll fit: `kind` is `"ragdoll_fit"`; `armature` is required; `bones` (optional list), `density` (default 900) and `radius_ratio` (default 0.15, at most 0.5) are optional.

**Steps**

1. Save the project JSON next to your `.blend` (paths are relative to the JSON file). `output` must be a staging folder outside the game's Data, and not the source file.
2. Run Blender in the background from the pipeline folder. The Blender path is in `config.json`; the usual one is shown:

```powershell
& "C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe" --background --factory-startup --python-exit-code 1 --python blender_physics_fit.py -- "D:\Work\physics.json"
```

3. Open the output folder.

**You should see**

- Static collision: one `<object name>.nif` per object, each read back and checked as in 2.1, and `physics-fit.json` with their hashes.
- Ragdoll fit: `RagdollFit.blend` with capsule bodies (Blender rigid bodies) and joints limited to 30 degrees, and `physics-fit.json`.

**Limits stated in the docs**

- The ragdoll output is an editable Blender prototype. It **does not write a Fallout 4 Havok ragdoll** and is not anatomically tuned. Check units, masses and limits before any physics work.
- Static objects are named by simple object names only (no slashes). Collision settings come from each object's stored Auto Collision settings; the script only sets the triangle limit, so a fresh object uses the default Reduced collider.
- The source `.blend` is hashed before and after and the run fails if it changed. Reports say `gameplay_verified: false`.

**If it goes wrong**

- "Use a staging output outside Data": move `output`.
- "Use simple mesh object names for exports" or "Collision source must be a mesh": check `objects`.
- "Choose static_collision or ragdoll_fit": check `kind`.
- Any Auto Collision refusal from 2.1 (skinned, animated and so on) appears here too.

---

### 2.8 Package, install and roll back a mod

Bundle finished files into a zip, install them into the game's Data folder in a way you can undo, and undo it. A **receipt** is a small record of an install: what was written, and the exact bytes of every file it replaced.

**You need**

- Fallout 4 closed (and the Creation Kit).
- A package spec JSON. The door build from 2.6 makes `package-spec.json` for you. Its keys: `data_root` (a folder laid out like Data), `files` (paths inside it) and `external_dependencies` (files that live elsewhere, such as `Fallout4.esm`).

**Steps**

1. Stage the package (from the pipeline folder):

```powershell
python asset_package.py stage test-output/production/mechanism/package-spec.json test-output/production/mechanism-package
```

2. Open the output folder. `mod.zip` holds `Data/...` copies, and `package.json` lists every file with a SHA256 hash and the dependency scan note.
3. Install:

```powershell
python asset_package.py install test-output/production/mechanism-package/package.json
```

4. Enable the plugin yourself. Installing does not touch your plugin list. For the door demo, load `FAPMechanism_FAPDoorDemo.esp` in the Creation Kit, find **FAPDoorDemoActivator** and place it in a test cell.
5. To undo, find the receipt: `Tools\FAPPackageHistory\<date>-<id>\receipt.json` in your game folder, then run:

```powershell
python workflow.py rollback "D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FAPPackageHistory\20261108-120000-ab12cd34\receipt.json"
```

   In the desktop app you can instead paste the receipt path into **Install receipt to roll back** on **Checks and projects** and click **Roll back installation**. The **Open installation history** button opens only the pipeline's own `install-history` folder, not `FAPPackageHistory`.

**What the tools check**

- Staging refuses paths with `..`, drive letters or a file type outside a safe list (`.esp`, `.esl`, `.esm`, `.nif`, `.hkx`, `.bgsm`, `.bgem`, `.dds`, `.pex`, `.psc`, `.txt`, `.json`). It scans models, materials and plugins for referenced textures, materials, meshes, masters and scripts. Anything referenced but neither packaged nor listed as an external dependency blocks staging ("Unresolved package dependencies"). The report says this scan is not exhaustive.
- Install refuses if Fallout 4 is running, if the zip changed, or if a file already in Data is not yours ("Unowned or edited installed asset"). It records the old bytes of anything it replaces in the receipt, writes everything, checks hashes, and restores the old files if anything fails.
- Rollback restores every replaced file from its backup and deletes files the install created. It refuses if a file was edited after the install ("Refusing to replace a file edited after installation") or if a backup is damaged. Copy your later edits somewhere safe, then try again.

**You should see**

JSON on screen with a receipt path and `"state": "installed"`; after rollback, `"state": "rolled-back"`. Installed files appear under `Data` at the paths in the spec.

**Not covered**: no BA2 archive is made, and dependency resolution is not complete. The report says `gameplay_verified: false`.

**If it goes wrong**

- "Close Fallout 4 before installing."
- "Unresolved package dependencies": add the named file to `files` or to `external_dependencies`.
- "Package file missing/escaped" or "Unsafe package path": fix the path in the spec.
- "This transaction is not active": that receipt was already rolled back.

---

### 2.9 Building and testing the add-ons yourself

Rebuild an add-on zip from its source, or rerun its tests, with the PowerShell scripts in each add-on folder. They work on Windows PowerShell 5.1 and PowerShell 7. You only need this if you change the add-on code.

**You need**

- Blender at `C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe`, or pass `-BlenderPath` for another location.
- For Auto Collision tests: the PyNifly reference folder `reference\pynifly-29.1.0`. If it is missing, `Test.ps1` downloads the official PyNifly 29.1.0 zip from GitHub, so it then needs internet.

**Steps**

1. Open Windows PowerShell in the add-on folder:

```powershell
cd "D:\SteamLibrary\steamapps\common\Fallout 4\Tools\BlenderAutoCollision"
```

2. Run the tests. Blender runs in the background with a factory-fresh setup, so your running Blender and your preferences are not touched:

```powershell
.\Test.ps1
```

3. Build the zip:

```powershell
.\Build.ps1
```

4. For Verdant Wrap, repeat in `BlenderOvergrowth`. To use another Blender:

```powershell
.\Test.ps1 -BlenderPath "D:\Apps\Blender\blender.exe"
```

**You should see**

- `Test.ps1` prints the last lines of each log and stops with an error such as "Blender tests failed; see ...test-blender.log" if Blender's exit code is not 0. Only the exit code decides pass or fail; Blender's warnings no longer stop the run.
- Auto Collision writes `test-blender.log`. Verdant Wrap runs four suites and writes `test-blender.log`, `test-materials.log`, `test-woody.log` and `test-game.log`.
- `Build.ps1` writes `dist\fo4_auto_collision-1.1.0.zip` or `dist\verdant_wrap-1.3.0.zip` and prints the SHA256 hash. It deletes its temporary `dist\stage-*` folder; older `stage-*` folders from earlier builds can be deleted by hand.

The pipeline has its own tests, run from its folder with `python -m unittest discover -s tests -v`. Those run real Blender, Havok and Papyrus steps, so expect them to take a while.

**If it goes wrong**

- "Blender not found: <path>": use `-BlenderPath`.
- The download of PyNifly fails: place the official zip contents at `reference\pynifly-29.1.0`.
- A test fails: open the named log; the failing check is near the end.

---

### 2.10 Railway Track Kit scripts

`RailwayTrackKitIntegration` holds one-off scripts used to bring a specific kit of railway track models into Fallout 4: convert textures, export NIFs, repair materials, check what was installed. They have fixed paths for that kit and several read or write the live Data folder. Treat them as worked examples; copy and adapt rather than run them on your own assets. Run with the Python the scripts expect (the repair and check scripts need Pillow and NumPy). Descriptions below come from their docstrings; five have none, so those lines come from reading their first lines.

| Script | What it does |
|---|---|
| `convert_textures.py` | Stage Fallout 4 DDS and BGSM materials without touching source artwork |
| `export_track_nif.py` | Export a full-detail FO4 static NIF in a clean Blender process |
| `finish_nif.py` | Complete read-back and test-floor export after the Havok-flag correction |
| `build_test_plugin.py` | Stage an isolated regular ESP with new statics, test interior and placement |
| `install.py` | Install only the staged track package; refuse to overwrite different files |
| `repair_materials.py` | Repair gamma-expanded FO4 diffuse maps and Skyrim-only shader flags; backs up originals before replacing |
| `install_own_emittance_fix.py` | Install the FO4 OWN_EMIT correction verified in native Creation Kit |
| `verify_installation.py` | Validate installed NIF, DDS, BGSM and ESP dependency closure |
| `render_installed_nif.py` | Independent Blender render of installed NIF geometry and decoded DDS albedos; not a CK or game render |
| `make_material_only_test.py` | Small standalone editor test that avoids loading the large game master |
| `prepare_native_ck.py` | Prepare a native, isolated Creation Kit comparison without injection DLLs |
| `get_process_cwd.py` | Read a known 64-bit process's working directory for path diagnostics |
| `audit_materials.py` (no docstring) | Reads the installed railway BGSM files and track NIF shapes and writes their values |
| `check_dds_pixels.py` (no docstring) | Compares average colours of source PNGs and installed DDS files and makes a contact sheet |
| `check_vanilla_materials.py` (no docstring) | Extracts a few vanilla rail materials from the game archive and prints their settings |
| `inspect_nif.py` (no docstring) | Prints the shapes and triangle count of the staged track NIF |
| `test_own_emittance.py` (no docstring) | Sets the OWN_EMIT shader flag on the NIFs in `Tools\RTKCKTest\Data` after copying them |

`MATERIAL_REPAIR.md` in that folder explains the two faults found (a gamma error when making diffuse DDS files, and a wrong shader flag meaning) and the `OWN_EMIT` fix. Its checks were done in Blender renders and the native Creation Kit. The full game was not tested.

---

### 2.11 Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Auto Collision export button greyed; "Export needs PyNifly 29.1.0+ enabled" | PyNifly missing, disabled or older than 29.1.0 | Install `reference\io_scene_nifly-29.1.0.zip`, enable it, restart Blender |
| "Enable PyNifly 29.1.0 or newer before exporting" | Same | Same |
| An old PyNifly still seems loaded after an upgrade | Old DLL still in memory | Restart Blender |
| "Enable Fallout 4 Auto Collision 1.1 or newer; it writes the root, BSX flags and collision" | Verdant Wrap export without Auto Collision | Enable the add-on |
| "Enable Automatic Collision on this object ..." | Collision box not ticked on the overgrowth source | Tick it, then export again |
| Collision is missing or old after editing the mesh | Collision was not rebuilt | Click **Rebuild Collision**. Export rebuilds on its own, so a stale collision cannot ship from the panel button |
| Existing NIF did not change after a failed export | By design: the checked temporary file replaces it only on success | Fix the error shown; the old file is still intact |
| "Mesh already has a PyNifly collision link; remove it explicitly first" | Duplicated mesh kept the `pynCollisionTarget` property | Untick the copy's box, delete that custom property |
| "Static meshes only: skinned meshes and shape keys are unsupported" | Mesh has shape keys or an Armature modifier | Use a static copy |
| Collision closes a doorway; status shows blocked rays | Max Deviation too loose, or Convex pieces chosen | Lower Max Deviation, or use Reduced or Full detail |
| Status says OVER BUDGET | Triangle count above Triangle Budget | It still builds. Raise Max Deviation or simplify the mesh |
| "... triangles exceeds limit 50,000; use Reduced mode ..." | Triangle Limit reached | Use Reduced, a larger Max Deviation, or a simpler mesh |
| Moss and dirt do not show in the viewport | Solid view | Switch to **Material Preview** or **Rendered** |
| Moss and dirt flicker | Shell too close to the surface | Raise **Surface Offset**, then **Rebuild Overgrowth** |
| Image on moss looks stretched on a mesh with no UVs | Source has no UV map | Add UVs to the source; a no-UV mesh uses box projection |
| "Image overrides need a top-level Principled BSDF ..." | Custom material built from groups or other shaders | Clear the image and use the material alone |
| "Bake the surface first (Bake Surface)" / "Baked textures are missing" | Export before bake, or PNGs deleted | Click **Bake Surface** again |
| Normal map lighting looks inverted in game | Wrong green-channel convention | Switch **Normal Map Green** to OpenGL, rebake |
| Export ends "Convert the PNG textures to DDS (see README)." | texconv.exe not set | Set **texconv.exe**, or convert with texconv by hand; materials refer to `.dds` |
| "N vertices in one shape exceeds the NIF limit of 65,535" | Foliage too dense for one shape | Lower **Foliage Triangle Budget** |
| Model export: "Apply armature object transforms ..." | Armature has a location, rotation or scale | Apply all transforms |
| Model export: "... is not skinned to the selected armature" | Mesh lacks the Armature modifier | Add it |
| Mirrored (negative-scale) part looks inside out | Older exports | Object, mechanism and model builds since 8 November flip mirrored parts the right way out; rebuild |
| Old files remain after a failed build | By design: results are built in a `.fap-staging-*` folder and swapped in only after every check | Fix the error; read the log in the output folder |
| `ModuleNotFoundError: No module named 'installation'` | Python run with `-I`, or from another folder | Run from the pipeline folder without `-I` |
| Mechanism part rotates around the wrong point | Object origin is not on the hinge | Move the origin in Blender, rebuild |
| Part with several materials shows one look | A NIF shape carries one shader (for object and vehicle exports the report lists such parts in `material_warnings`) | Split the part by material |
| "Close Fallout 4 before installing" | Game running | Exit the game |
| "Unowned or edited installed asset" | A different file already sits at that path | Back it up or move it, then install again |
| "Refusing to replace a file edited after installation" | You changed an installed file after the install | Save your edits elsewhere, then roll back |

---


## Part 3: Trains and routes

This part shows how to draw a train line in the route planner and turn it into a plugin you can test in Fallout 4. You do not need to program. You do need to be comfortable with the Creation Kit idea of a cell, a plugin and coordinates.

All commands in this part run from the pipeline folder, `Tools\FalloutAnimationPipeline` inside your Fallout 4 folder. If `python` is not on your PATH, use `C:\Python314\python.exe` instead.

### 3.0 How the train system fits together

This section explains the steps a line goes through and the words used in the rest of Part 3.

**The path of a line.**

```text
 route plan -> object project -> Blender build -> operations check
 (.routeplan    (.project.json,   (train, stations,  (report and three
  .json)         made for you)     track meshes)      diagrams)
                                                          |
   isolated  <-  installed in  <-  staged plugin  <-------+
   test          the game          (FAPObj_<id>.esp
  (your normal   (Data folder,      in the build folder,
   profile is     with a receipt)   not in the game yet)
   restored)
```

You edit only the first box. The planner window (or `train_setup.py`) does the rest. Nothing reaches your game until the "installed" step, and the isolated test is a separate way to run the game that leaves your normal mod setup alone.

**Words used in this part.**

| Word | Meaning here |
|---|---|
| Plan | The file you edit: `<name>.routeplan.json`. Distances are in metres. It is never saved inside the game Data folder. |
| Project | `<name>.project.json`, written beside the plan every time you set up. It is the long, detailed form of the plan. Do not edit it; the next setup overwrites it. |
| Loop | A closed ring. Trains go round and round, in one direction. |
| Shuttle | An open line. One train runs to the far end and comes back (out and back). A shuttle has exactly one train. |
| Consist | One whole train: its cars coupled together. "Consist length" is the length of all cars plus the small gaps between them. |
| Dwell | How many seconds a train stands at a station with its doors open. |
| Headway | The distance (or time) between one train and the next one behind it. |
| Block | A stretch of track between one signal and the next. |
| Block signal | A signal that shows red while any train is in the block ahead of it. |
| Starter signal | The first signal ahead of a stopped train. It also stays red while a train waits behind it, until a few seconds before departure. |
| NIF sequence | A named animation stored inside a mesh (.nif) file. The whole train run is one long NIF sequence. The game cannot start it halfway, which is why a train that loads mid-cycle waits parked until its next departure slot. |
| Plugin | A `.esp` file. The line becomes `FAPObj_<identifier>.esp`. |
| Staging | Writing the plugin and its scripts into the build folder next to your plan. The game does not see them yet. |
| Installing | Copying the staged plugin, meshes and compiled scripts into the game's `Data` folder and enabling the plugin. Every install writes a receipt so it can be undone. |
| Cell, centre | The interior cell the line is placed in, and the point in that cell (in game units, about 70 per metre) where the plan's own origin lands. |
| TimeScale | The game's clock speed. The tools assume 20, so one real second is 20 game seconds and one real minute is 20 game minutes. |

**What has been checked.** Be honest about what the tools can promise you:

- Checked offline: the route maths, the exported meshes, the generated scripts compile, the staged plugin reads back correctly.
- Checked in game: the metro example (`examples/metro-loop.json`) ran a full timetable cycle on 10 November 2026 in an isolated profile. Its stations, departures, arrivals and parking were logged.
- Not checked in game: carrying a passenger, door collision, sounds, departure boards, announcements, commuters and depot moves. They build and stage without errors, but nobody has watched them work yet. Treat them as experiments.

### 3.1 Your first line in 10 minutes with the route planner

This tutorial takes you from a ready-made shape to a train running in the game, then removes it again.

**You need**

- Blender configured for the pipeline (`python pipeline.py doctor` lists anything missing).
- `FAPAnimationLab.esp` in your Data folder. Its cell `FAPtraintest` is the default place for lines.
- Fallout 4 closed.
- About 10 minutes. The Blender build takes a minute or more.

**Steps**

1. Open the planner by double-clicking `Launch Route Planner.cmd`. (You can also use **Open route planner** on the Animated objects tab of the main pipeline window.) The **Start a new line** dialog opens.
2. In the list pick **Oval**. Set **Line name** to `MyFirstLine`, **Cars per train** to 2, **Stations** to 2, **Trains** to 1. Click **Start with this shape**. The planner places the stations on straight track for you.
3. Save the plan with **File > Save as...** (Ctrl+Shift+S). Use a folder outside the game, for example the `route-plans` folder. The file name ends in `.routeplan.json`.
4. Look at the **Summary** box at the right. It should say **No problems found.** Scroll to **Placement**. If it says **This spot overlaps:** press **Find a free spot**.
5. Press the big button at the bottom, **Set everything up**. Watch the log: it runs through project, Blender build, operations check and staging. It stops after staging and a **Done.** message appears.

   ```text
   1/5 Project written ...
   2/5 Building the train, stations and track in Blender ...
   3/5 Operations check: 0 problem(s), 0 warning(s).
   4/5 Staging FAPObj_MyFirstLine.esp into cell FAPtraintest of FAPAnimationLab.esp...
   5/5 Not installed: run setup with install to publish it to the game.
   ```

6. Make sure Fallout 4 is not running. The big button now reads **Install and test in game**. Press it. The planner installs the plugin and starts Fallout 4 in an isolated test profile.
7. In the game, open the console and type `bat MyFirstLine`. You stand on the first platform. Watch the train arrive, open its doors and leave.
8. Quit Fallout 4 from its own menu. The planner restores your normal profile and prints a **Game test result** in its log.
9. To clean up, open the small arrow (**▾**) beside the big button and choose **Remove from game**. Confirm the question.

**You should see**

- Badges at the bottom that turn from **○ Saved** to **✓ Saved**, then **✓ Built**, **✓ Staged**, **✓ Installed**.
- After the test: "The game ran for ...", "Trains left a station N times and arrived N times." and "The game did not crash."
- After removal: the status bar says **Removed from the game.**

**If it goes wrong**

- **Fix the route plan first:** with a list of messages. Errors in the Summary block setup; fix them (see 3.7) and press the button again.
- **Fallout 4 is running.** Close it and press the button again.
- The log says Blender failed: check that `config.json` names your Blender (`python pipeline.py doctor`).
- The game starts but no train moves: you are probably in another cell. Type `bat MyFirstLine` in the console.
- Other symptoms are in the table in 3.13.

### 3.2 Drawing and editing track

This tutorial shows how to shape the line: corner points, rounded corners, loop or shuttle, snapping, heights and banking.

**You need**

- A plan open in the planner (3.1).
- No game, no Blender. Everything here is instant.

**Steps**

1. Choose the shape. Under **Line**, **Route** offers **Loop** (trains go round and round) and **Shuttle (out and back)** (one train runs to the end and comes back). A loop needs at least 3 points and 1 station. A shuttle needs at least 2 points and 2 stations, one near each end.
2. Reshape. With **Select (V)** drag the square handles. Hold **Shift** while dragging to keep a point at 45-degree steps from its neighbour.
3. Add corners. Press **Add point (A)** and click. Near the track the new point is inserted into that stretch. On a shuttle, a click away from the track extends the end of the line. You can also right-click and choose **Add track point here** or **Split the stretch after this point**.
4. Remove corners. Use **Delete (X)** and click a point, or select it and press Delete or Backspace, or right-click and choose **Delete this point**.
5. Round the corners. Under **Line** set **Corner radius (m)**. Bigger is smoother. Where two points are close together the radius shrinks to fit, and the report says so. Stations, crossings and zones are measured along the rounded path.
6. Snap to a grid. Tick **Snap to 5 m** in the toolbar, or **View > Snap points to a 5 m grid**. Points you add or drag then land on a 5 m grid.
7. Set heights. Select a point. In **Selected item** change **Height (m)**, or press **Raise 0.5 m** and **Lower 0.5 m**. The keys **+** and **-**, or **Alt+mouse wheel**, do the same. Tick **Slopes** in the toolbar (or **View > Colour slopes (with legend)**) to colour the track by steepness.
8. Set banking. Under **Line** enter **Banking in curves (degrees)**, from 0 (upright) to 8.
9. Set the curve comfort. **Comfort limit sideways (m/s²)** makes trains slow down in curves so that passengers are not thrown sideways. **Cruise speed (m/s)** and **Acceleration (m/s²)** sit just above it.
10. Move around. Mouse wheel zooms, middle-drag or **Space+drag** pans, **F** fits the whole line in view. **Ctrl+Z** and **Ctrl+Y** undo and redo.

**You should see**

- The track redrawn with rounded corners. Stations, crossings and signals stay where they were in the world when you move a point; the planner re-measures their distance along the track for you.
- With any height difference between points, the train is pitched along the grade and the track plan is coloured by slope.
- A height label next to each point that is not at zero.

**If it goes wrong**

- **Points N and M are in the same place; delete one of them.** Two points sit on top of each other. Delete one.
- **The track climbs N% at its steepest; real trains rarely manage more than 6%.** This is a warning, not an error. Spread the height change over a longer stretch, or accept it.
- The Banking field refuses a value: the limit is 8 degrees.
- A click does nothing with a Station or Crossing tool: marks must be within 8 m of the track.
- The ground floor sits flat under the lowest point of a sloped line, so a steep line will rise out of it. Turn **Ground floor** off or build your own floor in the Creation Kit.

### 3.3 Stations, platforms and the train

This tutorial shows how to put stations on the track, set their names, doors and waiting time, choose how many cars run, and use your own train model.

**You need**

- A line without errors (3.2).
- For your own train: a `.blend` file with the train as separate mesh objects (body, doors, wheels).

**Steps**

1. Place stations automatically. Under **Stations** press **Auto-place stations...** (or **Edit > Auto-place stations...**), and type how many stations the line should have. The planner spreads them as evenly as the straight stretches allow, and keeps them away from crossings. It reuses existing names and adds "Station N" for new ones. **Ctrl+Z** takes it back.
2. Or place them yourself. Pick **Station (T)** and click on the track, within 8 m. Select a station with **Select (V)** and drag to slide it along the track.
3. Edit a station. Select it, then in **Selected item** set:
   - **Name:** 1 to 48 plain characters, no quotes or backslashes. It appears on the platform sign and in announcements.
   - **Door side:** `left`, `right`, `both` or `none`, looking in the direction of travel.
   - **Dwell (s):** how long the train waits. With doors it must be at least 5.4 s (doors open 1.2 s, hold 3 s, close 1.2 s). Aim for 6.4 s or more, or the report warns about the margin.
   - **Distance along line (m):** where the station is, measured along the rounded track.
4. Choose the train. Under **Train**: **Number of cars** (1 to 12), **Number of trains** (1 to 8, loops only), **Car length (m)**, **Coupler gap (m)** and **Min. gap between trains (m)**. A train of three 12 m cars and 1 m gaps is 38 m long; that is the **Train length** in the Summary.
5. Use the demo train or your own. **Source .blend** names the file. The default is `Tools\FAPTrainDemo\UserTrain-original.blend`. Click **...** to choose another.
6. Scan your own `.blend`. Press **Scan .blend**. Blender reads the file in the background and the **Train parts found in the .blend** window opens. For each mesh it lists a size and three tick boxes (**Body**, **Doors**, **Wheels**). The planner guesses from names containing "body", "door", "wheel" or "bogie" and, failing that, from shape. Untick anything that is not part of the train, check **Car length (m)**, and click **Use these parts**.
7. Press **Set everything up** (3.1) when the Summary is clean.

**Platforms.** With **Platforms** ticked under **Features**, each station gets a platform on its door side, following the route: 1.1 m high, with its edge 1.6 m from the track centre, 4 m wide and as long as the train plus 4 m, with collision. A station with doors `none` keeps a plain cube instead.

**About your own model.** The exporter reads the file at 1 Blender unit = 1 metre. From its code, it expects the car to point along +Y with Z up, the left doors on the -X side, doors that slide along Y, and wheels that turn about X. The scan fills in names and car length only; it does not rotate or fix a model. A mesh with several materials exports with one shader and is listed as a material warning.

**You should see**

- Stations drawn on the plan with their names, and **N stations on the line** under **Stations**.
- A train drawn at the first station, as long as its real length.
- After the build, `Stations.nif`, `AnimatedObject.nif` and `Track.nif` in the `<name>-build` folder.

**If it goes wrong**

- **N and M are only X m apart, less than the Y m train.** Stations need at least one train length between them. Use **Fix: Move ...** or fewer cars.
- **<Station> is on a bend ...** Platforms are straight. Slide the station onto straight track (or press its **Fix: Slide ...** button).
- **a N s stop is too short for the doors ...** Raise the dwell, or set doors to `none`.
- **No station fits on straight track with a N-car train ...** Auto-place needs straight stretches longer than the train plus 4 m. Shorten the train or lengthen a straight.
- The scan says Blender is not configured: set `"blender"` in `config.json` and run `python pipeline.py doctor`.
- The scan guessed wrongly: fix the ticks in the dialog. Scan results are remembered per file content in `cache\blend-scans`, so a second scan is quick.

### 3.4 Level crossings and signals

This tutorial shows how to add road crossings with barriers and flashing lights, and how block signals work.

**You need**

- A line with stations (3.3).

**Steps**

1. Add a crossing. Pick **Crossing (C)** and click on the track where a road crosses it. Or right-click on the track and choose **Add crossing here**.
2. Select the crossing and set, under **Selected item**:
   - **Warning (s):** how long before a train arrives that the barriers start to lower. The barriers take 4 s to come down, so the warning must be at least 4 s. The default is 15.
   - **Road width (m):** the width of the road (2 to 40).
   - **Distance along line (m):** where it is.
3. Turn on flashers. Under **Features** tick **Crossing flashers**. Alternating red lamps then blink on each post while the barriers move or are down.
4. Choose signals. Under **Features**, **Signals** is a drop-down:
   - **auto:** the planner puts a starter signal 5 m past the front of each stopped train. Auto signals are drawn hollow on the plan.
   - **manual:** you place them with **Signal (G)**; they are drawn solid. Changing from auto to manual keeps the automatic positions as a starting point.
   - **none:** no signals.
5. Read the **Summary** line **Stations: N Crossings: N Signals: N (auto)**.
6. After a build, open the operations report (3.7) and look at each signal's **Red %** and each crossing's lines. They tell you whether the barriers are down in time.

**How the crossing behaves.** The barriers start lowering `Warning (s)` seconds before any train reaches the road, take 4 s to lower, and rise 3 s after the last car has cleared it, in either direction. They are visual only: they do not block the player or other vehicles. TownLine's two crossings have the booms down 11 s before the train arrives.

**Why you need more signals than trains.** A signal shows red while any train is in the block it protects. If every block always holds a train, every signal is red all the time and the report flags `SIGNAL_ALWAYS_RED`. So you need more blocks than trains. The metro example runs two trains past six signals. A signal that is never red protects nothing (`SIGNAL_NEVER_RED`); move or remove it. If a train ever passes a signal at red, the report records `SPAD` ("signal passed at danger") as an error.

**You should see**

- Crossings drawn on the plan across the track. A crossing under a stopped train or inside a platform is an error.
- Signals as hollow (auto) or solid (manual) marks.

**If it goes wrong**

- **Crossing N is under the train while it stands at X; the road would stay closed.** Use **Fix: Move crossing ...**, or move the station.
- **Crossing N is inside the platform at X. Move it at least 2 m past the platform end.** Same fix.
- **Crossing N: warning time must be at least 4 s ...** Raise the warning, or use the fix.
- **Signal N is at X m but the route is only Y m long.** The route got shorter after you placed the signal. Use the fix to move it back inside.
- A signal is always red: add signals or run fewer trains.
- Crossing flashers and signals are not checked in game.

### 3.5 Speed zones and depot sidings

This tutorial shows how to slow trains along a stretch of track and how to add a siding where trains park outside service hours.

**You need**

- A loop with stations. A depot needs a loop and, to be useful, a timetable (3.6). Speed zones also work on a shuttle.

**Steps: a speed zone**

1. Pick **Speed zone (S)**. Click on the track where the slow stretch starts, then click where it ends. The status bar guides you.
2. With **Select (V)**, click the zone. In **Selected item**, set **Starts at (m along line)**, **Ends at (m along line)** and **Speed limit (m/s)**. (5 m/s is 18 km/h.)
3. To remove it, press **Remove this speed zone**.

A zone applies in both directions and is measured along the rounded path. The limit applies to the front car's lead point. Trains slow down before the zone at their set braking rate. The same speed cap also comes from curves, through **Comfort limit sideways (m/s²)**.

**Steps: a depot siding**

1. Pick **Depot (D)**. Click beside a station to start the siding. Keep clicking to add its corners.
2. Select a depot point. In **Selected item** you can edit **X (m, east)** and **Y (m, north)**. **Branches off at** names the station the siding starts beside. The junction is just past that station's starter signal.
3. Remove a corner with **Remove this corner**, or the whole siding with **Remove depot**.
4. Make sure **Track** is ticked under **Features**, so the rails extend along the spur.

Each train gets its own stabling slot on the spur, 3 m apart by default. With a timetable, trains drive into the depot after the last departure of the day and come out before the first. Without a timetable the depot is never used, and the planner warns about it.

**You should see**

- A coloured track plan (red for the slowest stretches through green for the fastest) in `route-plan.svg`, and a speed profile in `speed-profile.svg`.
- A brown **Depot** label and corner points beside your station.
- In the Summary: **Speed zones: N Depot: yes**.

**If it goes wrong**

- **Slow zone N must start before it ends** or **Slow zone N runs from X to Y m but the route is only Z m long.** Edit the numbers, or use **Fix: Trim slow zone ...**.
- **A depot spur needs a loop ...** Switch the route to **Loop** or remove the depot.
- **The depot needs at least one corner point [x, y, z] after the junction.** Add a corner with the Depot tool.
- **Depot: ...** with a message about trains not fitting: lengthen the spur or run fewer trains.
- The depot is not verified in game. Known limits: trains leave the depot by reversing back round the loop to their start positions, which looks wrong on a long loop. With several trains, only train 1 drives announcements and commuters.

### 3.6 Timetables, announcements, departure boards, sounds and commuters

This tutorial shows how to make trains leave at game-clock times and add the sounds, signs and people that go with a station.

**You need**

- A working line (3.1). For the timetable, you need to know the round-trip time: it is in the Summary as **Round trip**.

**Steps: timetable**

1. Under **Timetable**, tick **Run to a timetable**. The fields become editable: **First departure** (06:00), **Every (minutes)** (60), **Last departure** (23:00). Times are in game clock `HH:MM`.
2. Check **Round trip** in the Summary. Convert it to game minutes: multiply seconds by 20 and divide by 60. A 220 s trip is 73.5 game minutes. **Every (minutes)** must be at least that.
3. If it is too small the Summary says **The timetable sends a train every N game minutes, but one round trip takes ...**. Press its **Fix: Send a train every N game minutes ...** button.
4. Leave **Run to a timetable** off for your first test. Without it the train simply runs round the line, so you see something at once.

With a timetable, the train waits at its first station with its doors closed in a "parked" pose until each departure slot, and between the last departure and the first of the next day. It runs one cycle from each slot. Loading the game in the middle of a cycle parks the train until the next slot. At TimeScale 20 one real minute is 20 game minutes; slots can be an hour or more of game time apart, so the first departure may be a while away.

**What the stations give you (no settings needed).**

- **Announcements:** a player within 15 m of a platform sees "Next train to ... in N s", "Train arriving at ...", "Doors closing", and "This is .... Next stop: ...". Station **Name** supplies the wording.
- **Departure boards:** every platform gets a board (the vanilla `TransitStationSignage01.nif`). Activate it to see the next three departures in game-clock time.
- **Station sounds:** door chime (`OBJLoadElevatorUtilityDing`), departure bell (`QSTBoxingRingBell`) and arrival tone (`AMBSubwayAnnouncementTone`), all from Fallout4.esm. They play at the boards.
- **AI station markers:** `<identifier>Station<NN>Marker` markers stand on each platform, for NPC packages you add yourself.

**Steps: sounds**

1. Under **Features**, **Sounds** is ticked by default. It adds the moving-train sounds: a rolling loop (`OBJTrainMoveLPM`) while moving, a whistle (`WPNRifleRailwayWhistle`) before each crossing, an alarm loop (`OBJSpotlightAlarmYellowLP`) while the barriers are down, and a squeal (`WPNMinigunMountSqueak`) in curves tighter than 60 m radius.
2. Untick **Sounds** to switch these off.
3. To use other vanilla sounds you must edit a project file (see 3.11); the plan has no field for it.

The sounds play from fixed invisible speaker markers at stations, crossings and curve entries. The rolling sound switches from one station's speaker to the next in the middle of a leg; it does not follow the train.

**Steps: commuters**

1. Set **Commuters per platform** (0 to 8). The planner copies vanilla wastelanders onto each platform.
2. Every second commuter "rides": it fades out when the train leaves and reappears on the next platform after it arrives. The engine cannot carry actors on a moving train, so this is a stand-in.
3. In the Creation Kit, add navmesh for the platforms yourself. None is generated.

**You should see**

- A Summary with no timetable errors, and `timetable.csv` / `timetable.json` in the build folder: one row per stop with arrival, departure, dwell, doors and next leg time.
- In the staged plugin: boards, markers and speakers as extra records (the metro example has 28 records).

**If it goes wrong**

- **Timetable: Use HH:MM (00:00-23:59) ...** Fix the time format.
- **last_departure must not be before first_departure.** Service must fit in one game day.
- **Too many commuters: ... exceeds the script array limit.** Reduce the number.
- Sounds, boards, announcements and commuters are **not verified in game**. If a sound does not play, that is not yet a known bug in your setup.

### 3.7 Reading the problems list and using Fix / Fix all; the operations report and the three diagrams

This tutorial shows how to read the Summary, repair problems automatically, and read the report the build writes.

**You need**

- A plan open in the planner. For the report, one finished **Set everything up**.

**Steps**

1. Look at the **Summary** at the bottom of the right-hand panel: **Length**, **Round trip**, **Train length**, counts for stations, crossings and signals, then **Problems (click one to find it)**. A red cross means an error; an orange triangle is a warning.
2. Click a problem. The planner selects the thing it is about and centres the plan on it. If it is about a field, it scrolls to the field.
3. Press **Fix: ...** beside a problem for an automatic repair. **Ctrl+Z** takes it back.
4. Press **Fix all** (or **Edit > Fix all problems**) to apply every automatic fix in turn. It applies at most 25. One **Ctrl+Z** undoes the lot.
5. Press **Set everything up**. Errors stop the setup with "Fix the route plan first". Warnings do not.
6. After the build, press **Report** at the bottom right to open `operations-report.md`. **Track plan** opens `route-plan.svg`. **Build folder** opens the whole build.

**What Fix can do.** Slide a station off a bend or away from another station; move a crossing out from under a stopped train or a platform; raise a too-short dwell or warning time; pull signals and slow zones back inside the route; reduce the number of trains to what fits (or to one on a shuttle); lengthen the timetable gap; move the whole line to a free spot. It cannot invent a route that does not fit, such as a train too long for any straight.

**Operations findings.** The build checks the plan the way a railway would. Each finding has a severity (error, warning or info) and a code:

| Code | Severity | What it says |
|---|---|---|
| `HEADWAY_BELOW_LIMIT` / `HEADWAY_MIN` | error / info | Closest approach between two trains, against **Min. gap between trains**. |
| `SPAD` | error | A train passed a signal at red. |
| `SIGNAL_ALWAYS_RED` | warning | Fewer signals than the trains need. |
| `SIGNAL_NEVER_RED` | warning | A signal that protects nothing. |
| `CROSSING_NOT_DOWN` | error | The barriers are not down when a train reaches the road. |
| `CROSSING_MARGIN_SHORT` | warning | Down, but less than 5 s before the train. |
| `CROSSING_IN_PLATFORM` / `CROSSING_BLOCKED_AT_STOP` | error | A crossing in a platform or under a stopped train. |
| `CROSSING_NEAR_STOP` | warning | A crossing less than a train length from a stopped train: barriers stay down through the stop. |
| `PLATFORM_DOORS_OUTSIDE` | error | A car's doors are beyond the platform end. |
| `PLATFORM_MISSING` | warning | Doors on a side that has no platform. |
| `PLATFORM_HEIGHT_MISMATCH` | warning | Platform top and door sill differ by more than 0.3 m. |
| `DWELL_MARGIN_SHORT` | warning | Dwell leaves less than 1 s after the door cycle. |
| `SCHEDULE_OVERRUN` / `SCHEDULE_SLACK_TIGHT` | error / warning | Departure slots shorter than the round trip, or leaving under 10 s of slack. |
| `ROUTE_WARNING` | warning | A routing remark such as a corner whose radius had to shrink. |

Findings of severity info (`SIGNAL_UTILISATION`, `LEG_PEAK_SPEED`, `PLATFORM_DOORS_OK` and so on) are listed in the report only. In the window, the Summary shows the quick plan checks only; the full operations findings are in the setup log (**Operations check: N problem(s), M warning(s)**) and the report. They never fail a build.

**The three diagrams** (SVG files, open them in a browser):

- `route-plan.svg`: the track from above with stations, platforms, signals and crossings. The track colour runs from red (the slowest speed cap) to green (the fastest).
- `timetable-diagram.svg`: distance against time, one line per train. Flat sections are dwell. Shading marks when signals are red and crossings closed, and the game-clock departures are marked.
- `speed-profile.svg`: speed against distance, with the speed caps and the sideways acceleration in curves.

**You should see**

- For TownLine: 868 m, a round trip of about 220 s, three signals, and "No errors or warnings" in the report.
- Report sections: Headway, Signals, Level crossings, Platforms, Dwell and schedule, Route limits.

**If it goes wrong**

- A problem has no **Fix** button: it needs a decision from you (a shorter train, a longer straight).
- **Fix all** reports "nothing the planner could fix automatically": read each message and edit by hand.
- The **Report** button is greyed out: no build has run for this plan yet.

### 3.8 Placement in the Creation Kit: cell, plugin, centre, ground floor and free spot

This tutorial explains the **Placement** box, which decides where in the game world the line stands, and what to do when you edit the result in the Creation Kit.

**You need**

- A source plugin in your Data folder that defines an interior cell. The default is `FAPAnimationLab.esp`, cell `FAPtraintest`.

**Steps**

1. Under **Placement**, choose **Source plugin**. The list shows `FAP*.esp` files in your Data folder; **...** lets you pick another plugin inside the Data folder. It must be a regular `.esp` that masters `Fallout4.esm`.
2. Enter **Cell editor ID**: an interior cell defined in that plugin. Exterior cells are not accepted.
3. Enter **Identifier**: letters, numbers and `_`, starting with a letter, up to 48. It names the plugin (`FAPObj_<identifier>.esp`), the meshes folder `Data\Meshes\FAPObjects\<identifier>` and the console command `bat <identifier>`.
4. Set **Centre X**, **Centre Y**, **Centre Z (game units)**: Creation Kit coordinates, about 70 per metre. The plan's own origin (0, 0, 0) lands on this point. Your points are metres from it.
5. Read the line under the fields: **Nothing else is placed here; this spot is free.** or **This spot overlaps:** followed by plugin names.
6. If it overlaps, press **Find a free spot**. The planner searches outward in 1000-unit steps and moves the centre to the nearest free place. **Ctrl+Z** undoes it. It reads your installed plugins; the game does not need to run.
7. Choose **Ground floor** under **Features** if the cell has no floor where the line goes. With it on, staging lays vanilla `AirportFloor01` tiles (scaled up) under the route plus a 10 m margin, 1 unit below the sleepers. It is flat. If your cell already has a floor there, turn it off: the overlap check names "floor tiles" as the clash.
8. Set up as in 3.1.

**What the planner needs to stay inside the engine.** The route and its margin must lie within 32767 game units (about 468 m) of the centre. If your line is bigger, staging stops with "Route envelope ... exceeds the 32767-unit object bound; split the route or place it nearer the origin". A plan whose ground would need more than 196 floor tiles is also refused.

**Editing the plugin in the Creation Kit afterwards.** You can open `FAPObj_<identifier>.esp` in the Creation Kit to add navmesh, change lighting or add objects. If you save it there, the CK rewrites the installed file. After that:

- **Set up and install** refuses with: "The installed FAPObj_<identifier>.esp was changed outside this tool (probably saved in the Creation Kit). Copy it somewhere safe if you want to keep those edits, then delete it from the Data folder and install again."
- **Remove from game** refuses too ("Refusing to replace a file edited after installation"), because the tool will not overwrite a file it did not write.

This is deliberate: the installer never destroys work it did not make. Your choices are:

1. Copy your edited plugin somewhere safe.
2. Delete `FAPObj_<identifier>.esp` from Data by hand.
3. Install again, then redo or merge your edits with a plugin tool of your choice. The tool does not merge for you.

Do your Creation Kit work last, and expect to repeat it if you change the plan.

**You should see**

- A free-spot message in the status bar: "Moved the line's centre to X ..., Y ... (Creation Kit coordinates)".
- After staging, a log line "Ground: N floor tile(s) at scale ...".

**If it goes wrong**

- **The cell must be an interior cell EditorID ...** or "Choose an interior cell defined in the source plugin": the cell is exterior or not in that plugin.
- **The source plugin ... is not in the game Data folder.** Fix the name.
- "Use a nonlocalized regular ESP for cell placement": choose another source plugin.
- **Find a free spot** moves nothing and conflicts remain: nothing nearby is free. Move manually, or turn **Ground floor** off.

### 3.9 Testing in game and removing a line

This tutorial explains the isolated test, how to read its report, and how to remove or recover everything.

**You need**

- A staged and installed line. The big button shows **Test in game again** when the line is installed and the plan has not changed.
- Fallout 4 closed.

**Steps: test**

1. Press **Test in game again** (or **Install and test in game** if the plan changed). From the **▾** menu, **Test in game** is the same action once the line is installed.
2. The planner writes a console batch, `<game folder>\<identifier>.txt`, then starts the isolated test.
3. In the game, open the console and type `bat <identifier>`. That loads the cell and stands you on the first platform.
4. Watch for at least one full cycle (the log says how long it is; round trip is in the Summary).
5. Quit Fallout 4 from its own menu. The planner restores your profile and prints the report.

**What the isolated test does.** It starts `Fallout4.exe` directly, without F4SE. It writes a temporary `Plugins.txt` and `loadorder.txt` that list only your line's plugin and its masters. It sets the starting console command to `coc <cell>`, switches Papyrus logging on, and keeps backup copies of your real settings in `test-sessions\<time>-<id>`. A lock file `test-sessions\active.json` marks it. When the game exits, your files are put back and checked by hash.

**Why use it.** On the author's machine, a normal launch with F4SE and the full plugin list crashed `coc FAPtraintest` after 39 s to 160 s, with or without the metro plugin installed. The cause has not been found (Idle Life was ruled out). The same game without F4SE ran 200 s, and F4SE with only the lab and demo plugins also ran 200 s. The metro plugin alone, in an isolated profile, ran a full timetable cycle. So: the crash needs F4SE and content from the full plugin list together. If your normal profile crashes in the same cell, use this isolated test.

**Reading the report.**

```text
The game ran for 2 minutes 30 seconds.
Trains left a station 4 times and arrived 4 times.
2 trains parked in the depot.                 (only with a depot)
The train scripts reported no errors.
The game did not crash.
```

It is built from `Papyrus.0.log` (in `Documents\My Games\Fallout4\Logs\Script`). Lines starting `FAP_TRAIN|` are the train controller's own record: `arrive`, `depart`, `park`. The report treats a non-zero exit code, or a log that was never closed, as a crash. So quit normally instead of cancelling, or a clean test may be reported as a crash. If no train lines appear, you were probably in the wrong cell, or the plugin did not load.

**Steps: remove a line**

1. Close Fallout 4.
2. Open **▾ > Remove from game** and confirm.
3. The planner rolls back each install receipt of this plan, newest first, and removes the console batch. Your plan and build files stay.

The same from the command line:

```bash
python train_setup.py uninstall route-plans/TownLine.routeplan.json
```

**Receipts and rollback.** Every install writes a receipt in `install-history\<time>-<id>\receipt.json` with backups of what it replaced. To undo one receipt directly:

```bash
python object_project.py rollback install-history/20261110-010700-9bd3c5ee/receipt.json
```

Rolling back an update returns you to the previous build; rolling back the first receipt removes the line completely.

**If a test did not finish cleanly.** If the game or the planner was killed mid-test, your profile may still be the test one. With the game closed:

```bash
python test_session.py --recover
```

This restores your Plugins.txt, loadorder.txt and INI files from the journal and checks them by hash. The main pipeline window has a **Recover test profile** button for the same job.

**You should see**

- "Original profile restored and hashes verified: ..." in the log after the game closes.
- After removal: "Rolled back ...", "Removed console batch ...", "Uninstalled."

**If it goes wrong**

- **Fallout 4 is already running. Close it, then start the playtest again.**
- **A previous test did not finish cleanly. Close the game and use Recover test profile ...** Run the recover command above.
- **Install the line first (setup with install), then playtest.** Install before testing.
- **Uninstall stopped: Refusing to replace a file edited after installation.** See 3.8.
- Not verified in game: carrying the player, door collision, sounds, boards, announcements, commuters and depot moves. The test report can only tell you the controller ran and logged.

### 3.10 Working without the window: plan JSON and project JSON keys

This tutorial shows how to do everything from the command line and what the keys in the plan and project files mean.

**You need**

- A plan file. Make a new one with the command below, or use `route-plans/TownLine.routeplan.json`.
- A command prompt in the pipeline folder.

**Steps**

1. Create a default plan (it refuses to overwrite). It is a 200 x 80 m rounded loop with two stations, one crossing and a two-car train:

```bash
python route_plan.py new route-plans/Mine.routeplan.json
```

2. Check a plan. It prints length, round trip, counts and problems:

```bash
python route_plan.py check route-plans/TownLine.routeplan.json
```

3. Set up (project, build, operations check, staging). Add `--install` to install:

```bash
python train_setup.py setup route-plans/Mine.routeplan.json
```

4. Install and test in one go with `--install --playtest`, or test an installed line:

```bash
python train_setup.py playtest route-plans/Mine.routeplan.json
```

5. Ask what state a plan is in (saved, built, staged, installed, stale):

```bash
python train_setup.py status route-plans/Mine.routeplan.json
```

6. Remove it:

```bash
python train_setup.py uninstall route-plans/Mine.routeplan.json
```

**Plan keys** (`*.routeplan.json`, metres, x east, y north, z up). Missing keys take defaults.

| Key | Meaning |
|---|---|
| `version` | 1. |
| `name` | Line name, 1 to 48 letters, numbers, spaces, `-`, `_`. Names the project and build files. |
| `closed` | `true` loop, `false` shuttle. |
| `points` | `[[x, y, z], ...]` corner points. Differing z turns on grade following. |
| `corner_radius_m` | Corner rounding. 0 for sharp corners. |
| `stations` | `[{"at_m", "name", "doors": left/right/both/none, "dwell_s"}]`. `at_m` is the distance along the rounded track. |
| `crossings` | `[{"at_m", "warning_s", "road_width_m"}]`. |
| `signals` | `"auto"`, `"none"`, or a list of distances (manual). |
| `train` | `source` (.blend), `body`, `doors`, `wheels` (mesh names), `cars`, `trains`, `coupler_gap_m`, optional `car_length_m` (12), `min_headway_m` (20). |
| `speed_m_s`, `max_accel_m_s2`, `max_lateral_m_s2` | Top speed, acceleration, curve comfort limit. |
| `bank_max_deg`, `bank_speed_m_s` | Banking 0 to 8 degrees, and the speed it is sized for. |
| `speed_zones` | `[{"from_m", "to_m", "speed_m_s"}]`. |
| `depot` | `{"points": [[x,y,z],...], "from_station": index from 0, "slot_gap_m", "junction_m"}`, or `null`. |
| `schedule` | `{"first_departure", "every_minutes", "last_departure"}` or `null`. |
| `options` | `track`, `platforms`, `lights`, `flashers`, `sounds`, `moving_collision` (true/false), `commuters` (0 to 8), `ground` (true/false or `{"margin_m": 0-500}`), `snap_grid_m` (window only). |
| `placement` | `source_plugin`, `cell`, `identifier`, `center` `[x, y, z]` in game units. |

The command line accepts up to 16 cars and 16 trains; the window stops at 12 and 8. To import an old object project into a plan, use **File > Import project JSON...** or **Import an existing project JSON...** on the start dialog.

**Project keys** (`*.project.json`; the planner writes these for you from the plan; you hand-write them only in 3.11).

| Key | Meaning |
|---|---|
| `source`, `output`, `body`, `doors`, `wheels` | Train file, build folder and mesh names. |
| `car_count`, `coupler_gap_m`, `trains`, `min_headway_m` | The consist; `trains` needs a loop. |
| `units_per_meter` (70), `source_units_per_meter` (1), `fps` (30) | Scales and frame rate. |
| `route_type`, `path_m`, `corner_radius_m` | `loop` or `shuttle`; corner points; rounding. |
| `stations_m`, `station_dwell_s`, `station_doors`, `station_names` | One entry per station. |
| `speed_m_s`, `max_accel_m_s2`, `max_decel_m_s2`, `max_lateral_m_s2`, `speed_limits` | Speed profile; the last four need `max_accel_m_s2`. |
| `follow_grade`, `bank_max_deg`, `bank_speed_m_s` | Pitch along slopes, banking. |
| `track` | `{}` or `gauge_m`, `sleeper_spacing_m`, `rail_width_m`, `rail_height_m`, `sleeper_length_m`, `sleeper_width_m`, `sleeper_height_m`, `segment_m`, `uv_repeat_m`. |
| `platforms` | `{}` or `height_m`, `edge_offset_m`, `width_m`, `length_m`. |
| `signals` | `{}` or `{"positions_m": [...], "clear_before_departure_s": 5}`. |
| `crossings` | `[{"at_m", "warning_s", "road_width_m", "flashers", "flash_hz"}]`. |
| `lights` | `{}` or `lamp_radius_m`, `height_m`, `headlight_offset_m`. |
| `depot` | `{"path_m", "from_station", "slot_gap_m", "junction_m"}`. |
| `schedule` | As the plan. |
| `sound_events` | `true`/`false` for the moving-train sounds. |
| `sounds` | Map of `doors`, `departure`, `arrival`, `rolling`, `horn`, `crossing_bell`, `squeal` to sound editor IDs. |
| `announce_radius_m`, `squeal_radius_m` | 15 and 60 by default. |
| `commuters` | `{"per_platform": 1-8, "template": "<NPC_ editor ID>" or a list}`. |
| `moving_collision`, `door_collision` | Experimental (3.11). |
| `ground` | `true` or `{"margin_m": n}`. |
| `door_axis`, `wheel_axis` | Axis letters; default `Y` and `X`. |

**You should see**

- `check` prints `"status": "ok"` and exit code 0, or `"status": "errors"` and exit code 1. For TownLine: 868.5 m, a 220.4 s cycle, 38 m consist, 3 stations, 2 crossings, 3 signals, no problems.
- `setup` prints the same step lines as the window, then a JSON result.

**If it goes wrong**

- `setup` fails with **Fix the route plan first:** and a list: run `check` and edit the plan.
- `python route_plan.py new` says the file **already exists**: pick a new name.
- A key you add by hand to the project is lost on the next `setup`: it rewrites the project from the plan. Use 3.11 for project-only keys.

### 3.11 Advanced: hand-editing an object project, and moving collision

This tutorial walks through a hand-written project (the metro example) and the experimental moving collision. Use it when the plan has no field for what you want, such as your own sound or a different commuter model.

**You need**

- `examples/metro-loop.json`, a project that uses almost every option: a 200 x 80 m loop with 25 m rounded corners, a 4 degree bank, two trains of two cars, a timetable, platforms, six signals, a crossing, lights, a depot and commuters.
- A copy of it to edit. Never edit the original.

**Steps: walk through the metro**

1. Copy the example next to your own files, for example `examples/my-metro.json`. Change `"output"` to a new folder, for example `"../test-output/my-metro"` (the example writes to `../test-output/metro-loop`). The `source` path is relative to the file.
2. Check it without building anything:

```bash
python object_project.py check examples/my-metro.json
```

3. Build it (Blender, about 40 s):

```bash
python object_project.py build examples/my-metro.json
```

   The metro build gives a 126.9 s cycle with a peak speed of 9.9 m/s, and the operations report has no errors or warnings.
4. Stage it into a cell. The arguments are the project, the full path of the source plugin (it must be inside your game's Data folder; adjust the path to your install), the cell, an identifier, and the centre in game units:

```bash
python object_project.py stage examples/my-metro.json "D:/SteamLibrary/steamapps/common/Fallout 4/Data/FAPAnimationLab.esp" FAPtraintest MyMetro --center -65 -9000 0
```

   The metro's plugin has 28 records.
5. Install the staged plan (the game must be closed). `publish` does the same:

```bash
python object_project.py install test-output/my-metro/object-plan.json
```

6. Undo it later with the receipt it prints:

```bash
python object_project.py rollback install-history/<folder>/receipt.json
```

7. To change a sound, add to the project, for example, `"sounds": {"horn": "WPNRifleRailwayWhistle"}`, and rebuild and stage. Use editor IDs of vanilla `SNDR` records; staging looks them up in `Fallout4.esm`.

**Moving collision (experimental).** `"moving_collision": true` gives the cars collision that moves with them, and `"door_collision": true` gives each door its own moving body, so closed doors block and open doors let you board. In the planner the single tick box **Moving collision (experimental)** turns on both. Vanilla's rideable Institute cart uses the same trick, so it should be possible, but nobody has yet tested in game whether the player is carried, slides off or falls through, or how NPC pathing reacts. Try it on a throwaway line, stand on the car, and expect problems.

**You should see**

- `check` before a build: `"manifest": null` and `"status": "ready"`. After a build: duration, stations, signals, crossings, depot sequences and `"up_to_date"`.
- A build folder with `AnimatedObject.nif`, `Stations.nif`, `Track.nif`, `timetable.csv`, the operations report and diagrams.

**If it goes wrong**

- **Object project changed; rebuild before staging.** You edited the project after building. Build again.
- **Object source mesh changed; rebuild before staging.** The `.blend` changed. Build again.
- **Object source is missing: ...** Fix the `source` path.
- **Choose an output folder separate from the source.**
- **Close Fallout 4 before publishing object files.**
- **Unknown signals settings: ...** (or crossings, lights, depot): a key was misspelled.
- **Installed plugin was changed outside the builder; preserve it before updating.** See 3.8.

### 3.12 The older scripted demo train (FAPTrainDemo)

This is a short note on the first train demo, which works in a different way from the planner lines.

`Tools\FAPTrainDemo` holds a circular train (100 m radius, 13 stations) moved by a Papyrus script, `FAPTrainController`, which sends a train car from marker to marker. Its door and wheels are NIF sequences. The planner's lines instead bake the whole run into one NIF sequence and add a generated timetable script on top. Choose the planner for anything new. Keep the demo for a quick look.

**You need**

- `FAPAnimationLab.esp` and `FAPTrainDemo.esp` enabled, the train plugin after the lab.

**Steps**

1. Start the game and, in the console, type `coc FAPtraintest`. You land on the first station platform.
2. Watch the train open its door at station 1 a second after the cell loads.
3. Activate the orange control box at station 1, or the car itself, to restart the lap.
4. The circle is centred at (-65, 5000, 0) game units. The planner's default centre (0, 0, 0) and the metro's (-65, -9000, 0) were chosen not to overlap it; use **Find a free spot** if the planner reports an overlap with "the demo train circle".

**You should see**

- A train that makes a lap of about 217 s with its door opening at each of the 13 stops. Each arrival writes a `FAP_TRAIN|arrive|...` line to the Papyrus log.

**If it goes wrong**

- The earlier test with the full mod list stalled or failed in startup; use the isolated test (3.9) for a reliable run.
- Whether the engine carries a player standing on the moving car was never settled.
- Its own README, `Tools\FAPTrainDemo\README.md`, has the rebuild steps.

### 3.13 Troubleshooting table

Find the message you see, check the cause, and apply the fix. Messages from the Summary start the table, then setup and install, then the game.

| Symptom (what you see) | Cause | Fix |
|---|---|---|
| **A loop needs at least 3 points** / **A shuttle needs at least 2 points** | Too few track points. | Add points with **Add point (A)**. |
| **Points N and M are in the same place** | Two points on top of each other. | Delete one. |
| **N and M are only X m apart, less than the Y m train** | Stations closer than one train length. | **Fix: Move ...**, or fewer cars, or fewer stations. |
| **X is on a bend ...** (warning) | Platforms are straight; the train must stand on straight track. | **Fix: Slide ...**, or move the station onto a straight. |
| **Station N needs a name of 1-48 plain characters** | Empty name, or a quote or backslash. | Rename it. |
| **a N s stop is too short for the doors ...** | Dwell under 5.4 s with doors. | Raise the dwell, or set doors `none`. |
| **Crossing N is under the train ...** / **inside the platform ...** | A crossing where a train stops. | **Fix: Move crossing ...**. |
| **Crossing N: warning time must be at least 4 s** | Barriers need 4 s to lower. | Raise **Warning (s)**. |
| **N trains of X m with Y m between them need Z m of track** | More trains than fit on the loop. | **Fix: Run N trains**. |
| **A shuttle runs on single track, so it can only have one train** | Trains set above 1 on a shuttle. | **Fix: Run one train**, or make it a loop. |
| **The timetable sends a train every N game minutes, but one round trip takes ...** | `Every (minutes)` shorter than the loop, at TimeScale 20. | **Fix: Send a train every N game minutes**. |
| **A depot spur needs a loop ...** | Depot on a shuttle. | Remove it, or make the line a loop. |
| **Trains only go to the depot outside timetable hours: add a timetable ...** (warning) | A depot without a timetable never gets used. | Tick **Run to a timetable**. |
| **This line overlaps something already placed in <cell>: ...** (warning) | Another plugin's objects, the demo circle or floor tiles are in the way. | **Find a free spot**, or turn **Ground floor** off. |
| **Choose the .blend file that holds the train** / **The train file does not exist** | `Source .blend` empty or wrong. | Set it with **...**. |
| **Fix the route plan first:** (on setup) | At least one error in the plan. | Fix the errors in the Summary. |
| **The Blender build failed: ...** | Blender not configured, or a mesh name does not exist in the `.blend`. | `python pipeline.py doctor`; check mesh names with **Scan .blend**; read `object-build.log` in the build folder. |
| **The source plugin ... is not in the game Data folder** | Wrong **Source plugin**. | Choose a plugin inside Data. |
| **Staging failed: ... Route envelope ... exceeds the 32767-unit object bound** | The line reaches more than about 468 m from its centre. | Make it smaller, or move the centre closer to the middle of the line. |
| **... Use a nonlocalized regular ESP for cell placement** / **Choose an interior cell defined in the source plugin** | Unsuitable plugin or cell. | Use `FAPAnimationLab.esp` / `FAPtraintest`, or another regular plugin with an interior cell. |
| **... The source plugin must master Fallout4.esm** | The source plugin does not list it as a master. | Choose another plugin. |
| **The ground would need N floor tiles (limit 196)** | Ground margin too big for the line. | Turn **Ground floor** off or use a smaller margin. |
| **Fallout 4 is running. Close the game, then install again.** | Install and uninstall need the game closed. | Quit the game. |
| **The installed FAPObj_X.esp was changed outside this tool (probably saved in the Creation Kit)** | You saved it in the CK. | See 3.8: copy it out, delete it from Data, install again. |
| **An installed file was edited or belongs to something else: ...** | A mesh or script in Data was changed or is not ours. | Move it away, then install again. |
| **Enable <plugin> in your load order (Plugins.txt) first** | A required master is not enabled. | Enable it, then install again. |
| **Older object plan: rebuild and stage it again before publishing** | Staged with an older tool. | Press **Set everything up** again. |
| **Install the line first (setup with install), then playtest.** | No install receipt. | Use **Install and test in game**. |
| **A previous test did not finish cleanly ...** | Lock file from an interrupted test. | Close the game and run `python test_session.py --recover`. |
| **Uninstall stopped: Refusing to replace a file edited after installation** | A file in Data changed after install. | Restore or move it, then uninstall again. |
| Test report: "No train messages were logged" | Wrong cell, plugin not loaded, or the train did not start. | In the console, `bat <identifier>`; if you use a timetable, wait for the first departure slot. |
| Test report: "The game closed unexpectedly (crash or forced exit)" | A real crash, or the game was ended from outside. | Quit from the game menu and run again. If it repeats, see the next row. |
| Normal launch (F4SE plus full plugin list) crashes after loading `FAPtraintest` | Unknown. On the author's machine the crash needs F4SE together with content from the full plugin list, and happens with or without the metro; Idle Life is not the cause. | Use the isolated test (3.9). To hunt it: enable Buffout 4 or Crash Logger to name the faulting module, or halve the enabled plugins per run. |
| No sound, no announcements, no commuters | Not verified in game. | Treat as not yet working; check the Papyrus log for `FAP_TRAIN|` lines to prove the controller itself runs. |
| Player falls through or is not carried by the train | Moving collision is experimental. | Stay on platforms; see 3.11. |
