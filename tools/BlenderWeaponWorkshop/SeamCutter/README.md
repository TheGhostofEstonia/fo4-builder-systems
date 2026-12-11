# M-7 Seam Cutter

Start Fallout 4 through F4SE. The Mine Survey Tool Chest near the entrance to `UPTAssetTest` contains the cutter. Hold the mapped primary attack to cut. Heat starts dissipating 0.35 seconds after release. From cold, 6.25 seconds of continuous output reaches thermal lock. A full vent takes five seconds. Release the trigger and press again to restart.

The weapon uses one persistent optical effect. Each gameplay frame the controller picks a point from the active camera, checks for intervening cover from the aperture, and updates the same effect. Actor contact deals 42 health per second. It consumes zero ammunition. The heat budget belongs to the player and is saved through F4SE. Dear Modding UI supplies the heat slider.

## Authoring

Edit the procedural model and materials in `art.py`. The build writes `M7SeamCutter.blend`, creates the Texture Workshop DDS and BGSM files, and exports Fallout meshes. Keep a separate copy of hand edits before regenerating the Blender source. `package.py` assembles the weapon and the hall companion. `cutter.cpp` owns the player trigger, beam contact, heat, audio and HUD. The Papyrus alias keeps the optical reference in the player's cell.

Run `Build.ps1` from this project for the local staged build. Add `-Install` to install with change receipts. The native DLL targets Fallout 4 1.11.240 and requires the installed F4SE, Address Library and Dear Modding UI. The hall companion also requires `000UPT_AssetTest.esp`.

## Live verification

Use the Weapon Workshop's disposable `test_equipped.py` session with `--field-case UPTW_M7SeamCutter_Hall.esp 801 --hold`. Run `accept.py` against its evidence directory with the local Pillow-enabled Python. The test records the supplied inventory, contact damage, a sweep off target, overheat, cooldown and a new trigger press. Screenshots and measurements from the delivered build are in `final-check`.

## Mining

Three mineral samples sit south of the tool chest. Cut one deposit continuously for 1.5 seconds to break off an ore-bearing plate. Every deposit has four plates. The thermal overlay shows the mineral, cut progress and remaining yield. Changing targets or releasing the trigger discards the unfinished cut.

Each plate releases one collectible chunk at the beam contact. Its faceted mesh and dynamic convex Havok body share their vertices. Fallout handles gravity, collisions, settling and world-reference persistence. Aim at the chunk and use Take to collect one Raw Copper Ore, Raw Lead Ore or Raw Aluminum Ore. The M7OreChunk script owns the pickup, and the F4SE SEAM record owns the missing plates. Previous cuts retain their depletion state.

The Ore Smelter stands beside the aluminum deposit at the west end of the row. Activate the stove and open **Refine Ore**. Each recipe consumes one matching ore and makes one unit of the vanilla crafting material. The raw ores have no scrap components. To use the station in another cell, place the M7OreSmelter furniture record. Its M7WorkbenchSmelting keyword selects the three native crafting recipes.

After confirming a casting, exit the crafting menu and look at the crucible. The ore melts into a shimmering bath, sparks rise from the rim, and molten metal runs into the casting cup. The bar cools for about 2.5 seconds. Aim at it and press **E** to take one unit of the matching crafting material. The bar is Fallout 4's own copper, lead or aluminum item, with its native pickup and collision.

Multiple recipes in one visit queue one pour per unit, grouped by metal. Once the next cast starts, the smelter releases the previous uncollected bar onto the metal collection table beside the stove. Uncollected bars remain in the world across saves. The recipe produces a temporary casting order so the workbench can queue a batch without paying out the material twice.

Under **Smelt Alloys**, **Aluminum Bronze Casting** consumes one copper ingot and one aluminum ingot. Exit the menu to watch both feed bars melt. The finished Aluminum Bronze Ingot has a brushed golden finish, paired bands and an AB foundry mark. Pick it up from the mold after it cools. Its inventory form is `M7AluminumBronzeIngot`.

At a weapons workbench, select **M-7 Seam Cutter → Sealed cutting head → Aluminum Bronze Cooling Jacket**. Building it costs one Aluminum Bronze Ingot. The new head has eight brushed bronze fins and a folded cover. The equipped cutter gains 10 heat per second with the jacket and 16 with the stock head. Either head reaches thermal lock at 100 heat.

To repeat the comparison, start the equipped field-case test with `--extra-plugin UPTW_VesperPrism_Hall.esp` for the hall's weapons workbench and enable the controller's existing `M7SeamCutter.trace` flag before launch. Run `test_jacket.py <equipped QA directory> <alloy-in-cup .fos>`. The test collects the cast ingot, holds the trigger from zero heat to lock, builds the jacket through the workbench, verifies the inventory cost, and repeats the timed trigger hold on the same cutter.

The station uses the matching indices in `M7CastingOrders`, `M7CastingCharges` and `M7CastingProducts` for the recipe receipt, melting mesh and physical output. Append new entries to all three lists so existing save files keep their queued metals. To replay the alloy check, run `test_alloy.py <equipped QA directory> <previous ingot-test .fos>`. It loads a copy of the earlier checkpoint, takes both feed ingots, confirms the alloy recipe and saves with the alloy still in its mold before reloading and collecting it.

`smelter_art.py` builds the stove, ore charges and casting meshes using the Effect Workshop. `M7SmelterCue.psc` binds the timeline and the ingot pickup to the furniture. Run `test_smelter.py <evidence directory>` in a fresh equipped hall session to mine three deposits, cast all three, save with the bars uncollected, reload, and take each material. The separate `test_smelter_fx.py` check supplies test ore and verifies the FX sequence resets.

To add a deposit, place M7CopperDeposit, M7LeadDeposit or M7AluminumDeposit in the Creation Kit with the cutter plugin as a master. Build the models through mining_art.py and the records through package.py.

Run test_chunks.py from a fresh Weapon Workshop field-case test session with Pillow available. It cuts all three deposits, samples world references and inventory, uses E for pickup, and reloads a checkpoint containing loose ore. test_mining.py checks cut timing and depletion. test_fracture.py checks which sections remain visible across a reload.
