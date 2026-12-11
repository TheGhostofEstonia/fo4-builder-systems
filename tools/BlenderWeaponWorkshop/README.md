# Fallout Weapon Workshop

Create a rigid melee weapon or a modular fusion-cell rifle in Blender and export it as a standalone Fallout 4 item. Each export builds a weapon record and a recipe in **Chemistry Station → Utility**. Both examples cost one copper and one glass.

## Make a ranged weapon

1. In the 3D View, press **N → Fallout Weapons → New ExpRifle01 rifle scene**. The editable source is also available in `Examples/ExpRifle01.blend`.
2. Edit the crystal, vanes and aperture rings, or replace the artwork collection. The collection represents the emitter. The origin fits the native laser barrel socket and **+Y** points toward the beam origin. Keep the end of the artwork near the example's forward aperture for the laser and sight to line up.
3. Keep **Fusion-cell rifle** selected. Give a new design its own Asset ID and inventory name. **Base damage** sets energy damage for this profile. The game supplies the stock, sights, laser effects and reload animation.
4. For interchangeable emitters, assign a separate **Second emitter artwork** collection. Set each emitter's workbench name and beam effect in the sidebar. Both collections use the same local socket coordinates. In the example the Azure Halo collection is hidden in the viewport. Toggle its eye in the Outliner and hide the Ruby artwork to edit it in isolation. Both collections export together.
5. Enable **Interchangeable receivers** to export semi-auto and full-auto options. Drag **Semi-auto RPM** (60–300) and **Full-auto RPM** (120–720), or enter a whole-number value. The semi-auto setting caps repeated clicks. The automatic setting controls the rapid laser animation while the trigger is held. Frame timing and the player's click timing affect measured RPM. ExpRifle01 ships at 180 and 480 RPM respectively.
6. Choose **Export weapon to Fallout 4**. At a weapons workbench, select the rifle. The first mod slot changes the receiver and the second changes the emitter. A new part costs one copper and one glass. The bench returns the removed part to Mods inventory for reuse. Rifles with either one or two authored emitters can use the receiver pair.

The **ExpRifle01 Field Case** is on the metal table beside the entry point in `UPTAssetTest`. It holds the rifle, 90 fusion cells, three copper and three glass. A weapons workbench stands beside the display. New rifles start with the semi-auto receiver and Ruby Prism's red beam. Azure Halo fires a light-blue Institute beam. An existing rifle with the earlier Standard Capacitor can fit either receiver at the bench.

The shipped rifle retains its released plugin filename `UPTW_VesperPrism.esp` and local weapon FormID `000800` so existing saves keep their references. Its Creation Kit EditorID is `UPTW_ExpRifle01`. The optional display remains in `UPTW_VesperPrism_Hall.esp`.

## Make a weapon

1. In Blender's 3D View, press **N** and open **Fallout Weapons**. Choose **New Orrery example scene** to work in a separate scene, or open `Examples/ParallaxOrrery.blend`.
2. Select your **Artwork** collection. Put the grip at the world origin and point the weapon head along **+Y**. Use scene metres. Each mesh part needs UVs and one material. Use separate mesh objects for surfaces with different materials.
3. Select each material's mesh and set **Active material BGSM** to its game material path, relative to `Data/Materials`. You can reuse the example materials. If you create your own BGSM and textures, install those dependencies in the game as well.
4. Set a new **Asset ID** for each distinct weapon. Keep that ID when revising an existing weapon so existing inventory copies still refer to it. Set the inventory name, base damage, weight and caps value.
5. Choose **One-handed cane** or **Two-handed bat** for the grip, attack animations and approximate dropped-object collision. Model the grip and overall proportions around the animation you choose.
6. Click **Export weapon to Fallout 4**, then launch the game. With **Enable plugin on game export** checked, the item is available at a chemistry station. To preview the example immediately, use the Fallout console command `player.additem UPTW_ParallaxOrrery 1` and equip it from the Pip-Boy.

## Output and repeat builds

A blank **Staging Data folder** publishes to this installation's `Data` folder. Choose a separate folder to build a package without changing the active plugin list. Each package contains `UPTW_<AssetID>.esp` and its meshes under `Meshes/Weapons/UPTW_<AssetID>/`. Melee exports have separate world and first-person NIFs. Rifle exports have one shared NIF per emitter. Paired emitters also produce two weapon mods, loose mod items and workbench recipes. The plugin depends on `Fallout4.esm`.

The exporter records hashes and installation receipts in `Tools/BlenderWeaponWorkshop/exports`. Re-exporting the same asset updates its owned files. If another tool has changed an output, export to a staging folder to compare the versions before replacing it.

## Install and verify

Use `Install.ps1` to reinstall the add-on for this Blender installation. It reuses the installed PyNifly, Texture Workshop, FX Workshop and Fallout Animation Pipeline.

- Run Blender in background mode with `--python-exit-code 1 --python Tools/BlenderWeaponWorkshop/verify.py` from the Fallout 4 folder to check the melee and ranged profiles, including the rifle's ammo, energy damage and beam origin, against the installed examples.
- With the game closed, run `python Tools/BlenderWeaponWorkshop/test_equipped.py UPTW_ParallaxOrrery.esp Tools/BlenderWeaponWorkshop/acceptance/new-run` from the Fallout 4 folder. Use a fresh output directory for each run. The runner opens an isolated F4SE session in UPTAssetTest, adds and equips the item, records the engine inventory, and restores the profile. Add `--hold` to keep that test session open for up to five minutes for visual inspection.

## Make a ballistic gun with ammo and mods

The **Ballistic gun (weapon, ammo, mods)** panel under **N → Fallout Weapons** builds a rifle, its ammunition, its projectile and its workbench parts in one export. The editable example is `Examples/SlagCaster.blend`, or click **New Slag Caster example scene**.

1. Click **Load Combat Rifle guide** to import the base-game Combat Rifle parts as a wireframe. Your gun uses Combat Rifle animations, so keep the grip, trigger, magazine well and handguard near the guide.
2. Model each part as its own collection in the assembled position: grip at the origin, muzzle along **+Y**, scene metres. Each mesh needs UVs and one material with an **Active material BGSM** (vanilla BGSMs work).
3. In **Parts**, add one option per slot: Receiver, Barrel, Stock and grip, Magazine, Sights. The first option of each slot is fitted when the gun is crafted. Further options in the same slot become workbench mods. Each option can change damage, range or weight by a percentage, and set magazine size or fire rate.
4. Optional: put the charging handle in its own collection and pick it as the receiver's **Moving bolt**, so it moves with the bolt animation.
5. Set the weapon stats, the ammo name and the projectile: speed (game units per second; base-game plasma bolts fly at 16000), drop, glow colour, splash damage, splash size and whether the splash leaves a burning pool.
6. Click **Export gun to Fallout 4**. The gun and its ammo are crafted at a chemistry station (**Utility**). Parts are fitted at a weapons workbench. Console: `help UPTW_<AssetID> 4` lists the new forms.

**Sights.** With **Align sights to aim line** on (default), the export moves the Sights part up or down so its highest point matches the top of the Combat Rifle rear sight, which is where the aim animation looks. Model the front post the same height as the rear sight. The export reports the move in millimetres.

Keep the order of part options once a gun is released: each option's record ID comes from its position in the list.

What the exporter does: each part is written into a copy of the matching Combat Rifle part NIF, which keeps its connect points, animated nodes and drop collision. The barrel's projectile and muzzle points move to the end of your barrel. The projectile is the base-game plasma bolt graph with generated slag textures (`Textures/Effects/UPTW_<AssetID>`), an orange light and heavier dripping trail particles. The splash is the base-game molotov burst at a reduced scale. Fire damage is a separate fire damage value on the weapon. The weapon has its own mod keyword, so base-game Combat Rifle mods do not appear for it.

Not handled yet: custom drop collision (the Combat Rifle part collision is kept), custom sounds, automatic receivers and scopes.
