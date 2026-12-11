---
name: fo4-default-female-face
description: Default female chargen face (EmilyDefaultFemaleFace.esp) and body sliders (LooksMenu BodyGen) baked from a save; rebuild tools, formats, test method
metadata:
  node_type: memory
  type: project
  originSessionId: d5584eae-cf10-4dd4-aa8c-2390f8899122
  modified: 2026-12-10T15:41:13.951Z
---

2026-12-10, at the user's request: `Data/EmilyDefaultFemaleFace.esp` (ESL-flagged, masters Fallout4.esm + The Eyes Of Beauty.esp) overrides NPC_ 000A7D35 MQ101PlayerSpouseFemale. The game copies that NPC when you choose female at the Vault 111 mirror. No active plugin overrides it, and it has no FaceGen files. Rebuild for another character with `python Tools/DefaultFaceFromSave/build_face_plugin.py <save.fos> <out.esp>`. Plugin-list backups are in `Backup/pre-claude-defaultface-20261210`. The plugin was added to the game's plugins.txt and to Vortex profile PKQAb1szB while Vortex was running; Vortex may still disable it.

Save face block (player NPC_ change form, refID 40 00 07, flag 0x800), in order: faction vsval and 4-byte entries, name wstring, u8 1, u8 1, hair CLFM refID, face texture refID, QNAM RGBA bytes, refID, head parts (vsval count, the list includes extra parts), u8 1, u32 count of MSDK/MSDV pairs, u32 count of FMRI entries (u32 + 36 bytes), u32 count of tints (u16 index, resolved RGBA, f32 value), u32 count of MRSV floats, MWGT 3 floats. Tint template indices are not saved; they are recovered by matching the color against the race's TTEC CLFM colors. Not in-game verified yet. See [[fo4-runtime-setup]].

Body, added the same day: `build_body_bodygen.py <save.f4se> Data/F4SE/Plugins/F4EE/BodyGen/Loose` writes `zEmilyDefaultFemaleBody_templates.ini` and `_morphs.ini`, which map Fallout4.esm|7|Female and |0A7D35|Female. LooksMenu reads every Loose `*_morphs.ini`, and a later line for the same NPC wins, so the `z` prefix sorts after Silhouette's generated `Silhouette_morphs.ini`. Silhouette (Vortex-managed; its BodyGen files are generated, so don't edit them). Its player template is a plain default (Plain F01/M02), and the "Silhouette_Plain_F01@653667" entry is its marker. BodyGen fills only the morphs for the actor's current sex.

F4EE co-save layout: STTB string table, then MRPM (male) or MRPH (female) holding a u32 ref/base formID, followed by MRVM: count, then for each entry the string id, keyword count, and (keyword formID, f32) pairs. Keyword 0 = a LooksMenu slider.

Verified in-game on 2026-12-10. scratchpad `bodygen_test.py` drove menu_coc helpers: coc qasmoke, Enter ×4 to clear the AAF message box (it blocks console `save`), `player.sexchange`, console save, then the test save was deleted. The female player and the placed spouse had exactly Emily's 22 values. When typing in the console, '.' needs VK 0xBE (ord('.') is VK_DELETE).
