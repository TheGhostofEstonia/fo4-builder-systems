# Meridian 64

Meridian Instrument Co.'s 1964 survey pistol fires Aurora No. 64 cartridges from an eight-round detachable magazine. The instrument face, seafoam enamel, ivory trim and amber indicators carry through to its ammunition carton.

## Getting it

In UPTAssetTest, open **Meridian Instrument Co. | Demonstrator** beside the weapons workbench. It contains one sidearm and 48 cartridges. A chemistry station also offers the pistol and 24-round refill packs under **Utility**. Use the normal attack, aim and reload controls.

## Finish and effect sources

The editable original model is **Meridian64.blend**. **instrument_mesh.py** constructs the cast shell, open optical cage, turned and fluted nose, instrument face, molded palm scales and moving components. **References.md** links the photographic references for each component group. The first mesh-only checkpoint is **build/Meridian64-form.blend**.

In Texture Workshop, select **Lagoon pressure shell**, **Knurled focusing collar** or **Pressed palm scale** to edit the finish stack. The casting carries six masks for the recesses, rubbed finish, lettering, inspection marks, primer and alloy. The nickel has separate patina and bright-land masks. The phenolic has independent polished and protected areas over diamond-relief checkering. **graphics.py** creates the coverage masks. **finish_workshop.py** bakes color, tangent normals and specular/smoothness for Fallout. The NIF exporter checks all three baked material paths after serialization.

Each trigger pull uses one Aurora cartridge. The native beam lasts 0.21 seconds. The weapon's impact set follows the material reported at the collision point. Metal develops a hot pool, sheds world-space droplets and cools to a dark scar. Flesh gets a small contact burn and a wisp of vapor. Concrete and stone shed mineral dust around a chipped mark. The three-second burn damage is independent of the surface art. **surface_fx.py** builds the three contact models, projected scar textures and shared particle systems. **beam_fx.py** calls it as part of the ordinary art build. **package.py** binds their impact and material records, including metal armor variants. The workbench lists the assembled weapon with its Survey Division factory finish.

**clips.py** supplies the weapon's first- and third-person firing and reload animations. **preview.py** renders close-ups from the same baked surfaces used in the installed NIF. **test_workbench.py** verifies the placed hall bench with only the Meridian in inventory. **test_pulse.py** records a single shot, cartridge consumption, the contact sequence and health after the effect ends. Both checks use a disposable equipped test session.

## Local build and verification

Run the following from the Fallout 4 directory in PowerShell, with the game closed. Use Blender with the Weapon, Texture and Effect Workshop add-ons enabled.

```powershell
$project = 'Tools/BlenderWeaponWorkshop/Meridian64'
$blender = 'C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe'
& $blender -b --python-exit-code 1 --python "$project/art.py"
& $blender -b --python-exit-code 1 --python "$project/beam_fx.py"
& $blender -b --python-exit-code 1 --python "$project/clips.py"
python "$project/package.py"
python "$project/metadata.py"
python "$project/install.py"
```

The CK animation compiler uses a private working directory and stock-compatible archives. The installer stores rollback receipts and merges the generated subgraph keys with the installed animation registry. For a playtest, start the workshop's `test_equipped.py` with `UPTW_Meridian64.esp`, a fresh evidence folder, `--field-case UPTW_Meridian64_Hall.esp 801 --extra-plugin UPTW_VesperPrism_Hall.esp --hold`. Run `playtest.py` against that folder using the Pillow-enabled test Python after `equipped.json` appears. Write an empty `finish` file in the evidence folder to close the owned session and restore the active profile.

For a surface regression test, launch the equipped session with the Meridian hall case and run **test_surfaces.py** using the Pillow-enabled test Python against that session's folder. It shoots a stock steel filing cabinet, a slab with concrete-tagged collision and a workshop brahmin. **review_contacts.py** reads the resulting screenshots and shot receipt to make before-and-after evidence. The test fixtures and neutral fill lights live in the disposable session.
