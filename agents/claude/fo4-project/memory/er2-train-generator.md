---
name: er2-train-generator
description: ER2 post-apocalyptic train asset (E:/000UEProjects/Meshes/ER2_PostApocalyptic) — generator is the source of truth; how live fixes were applied and what is still stale
metadata:
  node_type: memory
  type: project
  originSessionId: 1101af06-95fc-45a5-bea3-42f5ff1a4ffb
  modified: 2026-11-30T19:43:32.006Z
---

`E:\000UEProjects\Meshes\ER2_PostApocalyptic\Tools\build_er2.py` procedurally builds every mesh of the ER2 train. In the 4-car consist .blend, cars 1/4 (Head) and 2/3 (Motor) share mesh data. Pipeline: build_er2 → verify_car (Head/Motor/Trailer/Consist) → export_nif → install_delivery (copies into the game Data). A full build **overwrites ER2_PostApocalyptic.blend**, so never run it in place while the user has that file open. To test, run it in a scratch copy (Tools/ + materials.json; texture paths are absolute).

2026-11-30: fixed the geometry (floating parts, z-fighting, nose floor overhang, bogie stack, pantograph, partitions) in the generator. build_er2.py is now importable: `main()` sits behind `__main__`, and `build_cars(parent, kinds)` reseeds random(867) so the rust scars reproduce. The fix reached the open scene by regenerating in the live Blender and swapping mesh data into the existing objects, via [[blender-mcp-socket]].

Later the same day the user approved a full rebuild. Ran build → verify ×4 → export_nif ×4 → render_previews ×5 → install_delivery, all passing; 52 files installed and hash-verified. Pre-rebuild deliverables are in `backups/pre-claude-rebuild-20261130/`, and install_delivery keeps the old game NIFs in `PreviousInstall/`. prepare_materials.py was skipped because the materials didn't change; it needs PIL and the GAZ51 texture library.
**Why:** keeping the installed NIFs in step with the generator. The pre-fix live snapshot and script backup are under `backups/pre-claude-geometry-fixes-20261130/` and `Tools/backups/pre-claude-geometry-fixes-20261130/`.
**How to apply:** for future geometry work, edit build_er2.py and regenerate. Don't hand-edit the meshes.
