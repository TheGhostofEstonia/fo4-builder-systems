---
name: ck-body-studio
description: "Body Studio + Clothing tab (CK World Tools) — LooksMenu body types and fitted clothing per NPC; files, CK hook points, tests, pitfalls, what is verified"
metadata:
  node_type: memory
  type: project
  originSessionId: d5584eae-cf10-4dd4-aa8c-2390f8899122
  modified: 2026-12-10T17:19:28.572Z
---

Built 2026-12-10. `Tools/CKWorldTools/body_studio.py` (Tk UI, single instance via pipe `\\.\pipe\CKWorldTools-BodyStudio`) + `body_data.py` (sliders, BodyGen I/O, NPC scan, pynifly preview from `Tools/BlenderAutoCollision/reference/pynifly-29.1.0`, pure-Python z-buffer render; Tk PhotoImage needs *binary* PPM, not base64).
CK side: `native/body_button.h` adds "Body..." beside Cancel in the Actor dialog (resource 3202, detected by controls 5500/1777/1224/5253/OK/Cancel; Traits "Female" box is id 1086 on page 3320) and menu item `Body Studio...` (id 64008); `Launch()` now uses an `AppInfo` table. Test in `native/test_bridge.cpp`; data tests `tests/test_body_studio.py`. Backups: `native/backups/pre-claude-bodystudio-20261210/`.
Output: `Data/F4SE/Plugins/F4EE/BodyGen/Loose/zzBodyStudio_templates.ini` / `_morphs.ini` ("zz" sorts after Silhouette and [[fo4-default-female-face]]'s zEmily files, so its lines win).
**Why:** user wanted CK character creation extended with CBBE/LooksMenu body types assigned to specific NPCs.
**How to apply:** Verified: native suite, data tests, GUI smoke, in-game probe on Piper (refs 0x2F1F got exact values over Silhouette). NOT verified: clicking the button/menu in live CK. Mod XML (BodySlide SliderCategories/CBBE.xml) is malformed, so parse it leniently. Dialog resources can be dumped from CreationKit.exe with LoadLibraryEx(AS_DATAFILE)+RT_DIALOG parsing.

**Clothing tab (2026-12-11):** `clothing_data.py` fits a NIF to the BodySlide body (k-nearest skin weights/morphs, game->skin space shift of +120.84 z), writes NIF+tri with root `BODYTRI`, light `Data/ClothingStudio.esp` (ARMA/ARMO/OTFT, ids in `Meshes/ClothingStudio/clothing_studio.json`), `Data/ClothingStudio_DISTR.ini` (SPID outfit per NPC, no NPC overrides), enables the plugin in plugins.txt + the Vortex profile whose plugins.txt is byte-identical. CK: "Clothing..." button (id 0x4B58, `--tab clothing`) + menu `Clothing Studio...` (64009). Tests `tests/test_clothing_studio.py`. Backups `backups/pre-claude-clothing-20261211/`.
Pitfalls: a TRIP .tri must end with a u16 UV-morph shape count (0) — without it LooksMenu silently skips the clothing morphs. Game harness must snapshot plugins.txt BEFORE anything enables a plugin (once restored a modified copy; fixed from the Vortex profile copy).
Verified in game: SPID gave Piper the outfit, the suit is skinned correctly and follows her extreme Body Studio body (no poke-through). NOT verified: the buttons in live CK.
