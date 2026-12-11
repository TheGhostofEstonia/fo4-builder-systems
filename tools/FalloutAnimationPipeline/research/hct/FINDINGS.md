# HCT backend probes

All original inputs were preserved. All generated content remains under this directory. No game Data writes.

## Working exact 95-bone conversion

Run `python probe_exact95.py` to repeat. `commands.json` in `exact95/` contains full literal command arrays and captured logs.

Input `WPNUnequip_casecorrect95.fbx` was created with Blender 5.2.2 from the Autodesk FBX2013 binary-normalized sample in `../skeleton_backend/WPNUnequip_2013_binary.fbx`. Blender renamed Head, Spine1, Spine2, Weapon to HEAD, SPINE1, SPINE2, WEAPON and exported one baked active action, no leaf bones, all bones, no NLA or all-actions. Generation code: `make_fixture.py`. Read-back report: `fixture-inspection.json`.

Read-back found exactly one action, 1.8 seconds, 94 Blender bones plus promoted Root armature object, no nonfinite samples or nonunit bone scale, no animated object/root transforms.

`exact95/rig95.txt` uses exact ordered names from `../skeleton_backend/2-H3-reference.json`. `exact95/exact95.hko` patches both rigNodes and absolute rigFile, sets CreateAnimations rigFilename to an empty string, sets absolute HKX destination, and preserves the Blender-kit seven-filter pipeline including its coordinate transform.

Results:

- FBXImporter: exit 0, 45 intervals/frames reported, 1.8 seconds.
- HCT: exit 1, 0 Errors, 1 Warning (no bind pose; first keyframe used), 95 bones, 45 frames, spline compression.
- Output: `exact95/exact95.hkx`, 15,888 bytes, magic 57 e0 e0 57 10 c0 c0 10, layout bytes 08 01 00 01, version hk_2014.1.0-r1.
- A warning-only HCT run returns 1. Exit code alone is insufficient: require completion log, no errors, nonempty animation metadata, expected track count/names/binding, and full decode validation before accepting.
- The `--logfile` option did not create the requested log in these runs. Captured stdout is preserved as `command-1.stdout.txt`.

This proves file generation and Blender fixture inspection. Animation decoder validation, transform parity, Creation Kit playback and game playback are separate checks.

## Failure evidence retained

- Root `vanilla95.*`: original ASCII WPNUnequip sample imports with zero animation frames, HCT emits no animation yet writes a 672-byte HKX. Reject it. Autodesk binary normalization repairs the FBXImporter animation timing issue.
- `normalized95/`: normalized sample imports animation, but old FO4_Human_3rd_Rig.txt differs in exact case for Head/Spine1/Spine2; output has only 92 tracks. Reject it.
- Previous exact-reference test before fixture renaming produced 91 tracks. The latest exact95 output replaces that attempt and has 95.
- `animated95/`: Blender-kit animated source has WEAPON whereas old vanilla list says Weapon; only 94 tracks. Reject it for an exact 95-bone profile.
- `extended/`: 128-track extended-skeleton conversion generated a valid-shaped 22,816-byte 8011 HKX, but multiple-root warnings remain. It is not a vanilla fixture.

## AssetCc limitations

Both installed AssetCc1 and AssetCc2 are built for 32-bit layout. AssetCc2 attempting to read an 8011 HKX exits 3 with an explicit incompatible pointer-size/layout error. AssetCc1 also failed to produce XML on that input. Do not use these tools to read or downgrade game-format 64-bit HKX.

AssetCc help supports `--rules=8011` for writing a target layout from an input it can read. Its ability to emit 64-bit output does not imply it can read that output.

## Root-motion limitation

The seven-filter kit pipeline aligns Root and has no Extract Motion filter. It is an in-place-clip starting point. Locomotion extraction and gameplay integration are not tested.
