---
name: blender-static-mesh-delivery-verification
description: Build or review a Blender static-mesh delivery with per-asset export, cleanup, and source/FBX reimport verification.
argument-hint: "[asset folder or delivery root]"
allowed-tools: Read, Grep, Glob, Bash
---

# Blender Static-Mesh Delivery Verification

## When to use

Use for Blender mesh-only/FBX asset deliveries, especially when the user requests a clean scene between assets or an independently verified export. Do not use it to claim Unreal import, runtime, rigging, animation, or gameplay validation unless those checks actually run.

## Inputs and context

1. Identify the requested asset root, output folder, source `.blend` files, FBXs, manifests/README, preview images, and active Blender bridge or CLI endpoint.
2. Check the bridge path and endpoint in the current checkout; do not transfer endpoint assumptions between projects. `RailwayTrackKit` used `blender_bridge.py` and `127.0.0.1:9876`.
3. Record asset-specific constraints before building: units, connection points/gauge, export collection, UV/topology expectations, and whether an empty final scene is required.

## Procedure

1. For each asset, create/save the editable source, export the requested mesh-only FBX, write/update its manifest and preview, then clear the live scene before the next asset.
2. Reopen each saved source independently and import each FBX into a fresh scene. Check object names/counts, vertex/triangle counts, bounds, UV layers, finite coordinates, positive volume, open/non-manifold topology, and asset-specific dimensions or connection constraints.
3. Inspect previews before finalizing. Correct visibly poor procedural surfaces and coplanar/intersecting shared geometry instead of treating a mechanically valid export as sufficient.
4. Audit the final scene for objects, collections, meshes, materials, cameras, lights, hidden construction leftovers, and orphan datablocks. Save an explicit empty-scene file/receipt if required.
5. Read back integrity/verification reports and report source/FBX/static-fit validation separately from unperformed engine/runtime checks.

## Efficiency plan

- Use complete script files through the active bridge rather than embedding large Python strings in shell commands.
- Reuse one structured verifier to produce object/topology/UV/bounds evidence for all assets; keep manifests and receipts beside the deliveries.
- Stop before claiming completion if the final verification receipt is absent, even if build logs or previews exist.

## Pitfalls and fixes

- Inline bridge command raises `SyntaxError: unterminated string literal` -> execute a standalone script file through the bridge.
- Strict Blender/FBX floating-point assertion fails -> use a task-appropriate tolerance (the railway gradient needed `1e-7`, not `1e-9`).
- Clean-looking object lists hide leftovers -> audit hidden collections and orphan datablocks, not just visible mesh names.
- Build logs show exports but no final verification report -> classify the batch as unconfirmed and rerun/read back verification.

## Verification checklist

- [ ] Editable source, FBX, preview, manifest, and README/metadata are present as requested.
- [ ] Every source is reopened and every FBX is imported in a fresh scene.
- [ ] Names/counts, topology, UVs, bounds, finite coordinates, and asset-specific constraints pass.
- [ ] Preview review found no unresolved quality or coplanar-overlap issues.
- [ ] Final cleanup audits visible/hidden/orphan datablocks and records the required scene state.
- [ ] Receipts/hashes are read back when supplied.
- [ ] Final report states exactly which engine/runtime checks were not performed.
