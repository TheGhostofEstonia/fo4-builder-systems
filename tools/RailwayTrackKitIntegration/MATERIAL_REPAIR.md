# Railway material correction

## Remaining visible fault resolved, 2026-10-25

The earlier gamma repair did not solve the uniform pale rendering. Native Creation Kit testing identified the missing Fallout 4 `OWN_EMIT` shader flag (bit 22). Without it, CK reported that each surface had external emittance and controller-animated emission, despite the material having emission disabled.

A controlled native CK comparison of custom BGSM, vanilla BGSM and inline-texture variants reproduced the washout. Setting only `OWN_EMIT` removed all 322 geometry warnings across the three track variants and test floor, and the viewport showed the distinct dark ballast, concrete sleepers, rusty rails and fittings. This flag selects the surface's own emittance settings; it does not turn on a glow. BGSM emission remains disabled.

The corrected track and test-floor NIFs are installed at their existing Data paths. Geometry counts and collision payload bytes are unchanged. `own-emittance-fix-report.json` records the backup location, hashes and verification scope. `editor-diagnosis/CK_OWN_EMIT_Verified.png` is native CK evidence, and `editor-diagnosis/CK-after-own-emittance.txt` is the warning log after the fix. The original `FalloutSafeHavenFinal.esp` was inspected to confirm its model path and lack of material swaps; it was not edited.

The native test lives in `Tools/RTKCKTest` with a small standalone diagnostic plugin. It avoids the full game's slow form initialization. Main Creation Kit INIs were temporarily configured for test autoload, then restored byte-for-byte from `editor-diagnosis/*.before-autoload`. Game load order was not changed. The actual game and the user's cell lighting were not play-tested. Reopen the original editor to release cached NIFs before viewing the fixed model.

`export_track_nif.py`, `finish_nif.py`, `repair_materials.py` and `verify_installation.py` now preserve/check `OWN_EMIT` for future rebuilds. `install_own_emittance_fix.py` is the backed-up installation helper. `InstalledNIF_MaterialCheck.png` is a separate Blender render of installed NIF geometry and installed DDS albedos; it is not CK evidence.

The installed track and test-floor NIFs and ten diffuse DDS maps were corrected in place. No ESP, source artwork, game load order or user Creation Kit project was edited by this repair.

## Confirmed faults and changes

- The original conversion treated untagged source PNG colour values as linear while writing an sRGB DDS. This added an unintended gamma transform. The rubber diffuse's average RGB changed from source `(35.9, 39.2, 37.0)` to `(105.1, 109.5, 106.6)`. The corrected conversion preserves the source colours.
- Diffuse output is BC7_UNORM (DXGI 98), containing sRGB-encoded colour data. `texconv -srgb` declares both input and output colour handling and preserves the encoded values. All ten diffuse maps retain 1024 x 1024 resolution and eleven mip levels. Normal and smooth/spec maps remain linear BC5.
- NIF shader bit 8 had been set using the Skyrim RECEIVE_SHADOWS interpretation. In Fallout 4 that bit is RGB_FALLOFF. It was removed. BGSM receiveShadows remains enabled. Polished rail retains anisotropic lighting.
- UVs, all 1,200,090 render triangles, twelve material assignments, and the 45,812-triangle native static collision are preserved.

The installed BGSM files parsed correctly and their texture paths resolve. Their structure was compared with the upstream Material Editor serializer and vanilla Fallout 4 materials.

## Validation and evidence

`material-repair-report.json` lists original and repaired hashes, colour measurements, installed paths and the backup location. `validation.json` is the current installed-file read-back result. `dds-diffuse-audit.png` shows the original converted DDS colours; `dds-diffuse-corrected.png` shows the corrected DDS colours. These texture sheets are not in-engine render evidence.

The initial repair's desktop helper timed out before CK verification. That limitation was resolved with the subsequent native test described above. The full game remains untested.

## Files

- Track: `Data\Meshes\Static\RailwayTrackKit\SM_Track_01_StandardStraight_12m.nif`
- Textures: `Data\Textures\RailwayTrackKit`
- Materials: `Data\Materials\RailwayTrackKit`
- Generated test plugin: `Data\RTK_RailwayTrackTest.esp`, cell `RTKTrackTest01`.
- Original installed assets and previous manifests: `backups\materials-20261025-024525`.

`repair_materials.py` contains the backed-up correction workflow. `convert_textures.py` and `export_track_nif.py` also include the corrections for future rebuilds. Run `verify_installation.py` using the bundled Python with Pillow and NumPy to check the installed asset closure and source/DDS colour consistency.

References: [DirectXTex colour-space switches](https://github.com/microsoft/DirectXTex/wiki/Texconv#colorspace-options), [Material Editor BGSM serialization](https://github.com/ousnius/Material-Editor/blob/master/MaterialLib/BGSM.cs).
