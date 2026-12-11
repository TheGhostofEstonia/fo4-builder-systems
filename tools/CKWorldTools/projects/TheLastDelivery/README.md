# The Last Delivery

## Playing

In Sanctuary Hills, look for the weathered blue GAZ-51 beside the streetlamp on the residential road. Ward's wooden sawhorse nearby is the clinic receiving gate. Activate the sawhorse for the delivery notice, or climb onto the truck bed and read the clipboard. The broken glass beyond the bed leads to Ivo Reed and the last medicine case.

The signed manifest and Ivo's confession give you two ways to get the medicine home. Follow the active journal objective. After the handover, spend time elsewhere or use a chair to wait until the next 6 a.m. Return to the named keyholder to finish. Conversations use text and native message buttons. The case is carried in the actor's or player's inventory.

The installed plugin is `Data/UPTLastDelivery.esp`. It uses Fallout4.esm and the loose mesh `Data/Meshes/000UPT/GAZ51/GAZ51_Complete.nif` with its existing materials and textures. The asset-test hall is a separate placement. Playing the quest requires neither that hall nor the diagnostic runtime.

## From a pitch to a playable quest

[blueprint.json](blueprint.json) is the authoring source. It names each role, records what the player can actually touch, and gives each choice an observable consequence. Here, both routes leave Ward with one medicine case and the signed carbon. The unique truck key distinguishes the outcomes.

1. Bind locations and actors first. This example reuses Quest Workshop's tested Sanctuary Travel destination. Check the actual route in-game whenever an actor has to walk.
2. Use `props` for model-backed objects. Each model declares its record type, local ID, model path relative to Meshes, and six object bounds in game units. Each placement specifies a persistent vanilla exterior anchor, XYZ offset, and optional yaw in degrees or target alias. An activator can use `start_stage` so a player can discover the story on an existing save. Give generated starter objects short, project-specific EditorIDs.
3. Put decisions in `conversations`, handovers in `deliveries`, and walks in `escorts`. Use stage fragments for specific consequences such as exchanging keys at dawn. Keep local IDs and stage numbers stable once a version has shipped.
4. Build to a new directory with `quest_native.py build`, publish with `quest_native.py publish`, and run `quest_native.py verify` against the installed plugin. For updates, use the tool's replacement mode on both build and publish. Keep the installation receipt.
5. Define each branch test by the menu button, the observed stages, and physical state. The [playtest runner](playtest.py) verifies the case, signed copy and key in actual inventories. It requests activations as PlayerRef, answers a dialog only when its text matches, and checks that the other ending remains unset. The escort test rejects its timeout fallback and measures Ivo's position at the handover.

## Repeating the test

The [quest workflow](../../QUEST_WORKFLOW.md) now handles the temporary F4SE setup, save/load, both endings and restoration. From the Fallout 4 directory, run `python Tools/CKWorldTools/quest_workflow.py run Tools/CKWorldTools/projects/TheLastDelivery`. The maintained [route definitions](routes.json) describe both branches.

For an already prepared disposable session, the original project-specific runner also remains available. It uses the local Quest Runtime and DevBench. Configure the installed blueprint with `quest_runtime.configure`, start a disposable game in SanctuaryExt and enable DevBench's console and control actions. The runner moves the player between interactions and advances game time for the dawn check. From this directory use:

    python playtest.py confess --out confession.json
    python playtest.py expose --out manifest.json
    python playtest.py both --out paired-run

Each command expects an unstarted quest. Single-route runs write a new JSON file. The paired run requires DevBench game actions for save/load and a new output directory. It saves once before Ivo's choice, plays one ending, reloads that save, and plays the other. The start report records the unique QA save name. The final installed build is in [build-v3](build-v3/).

## Verified in Fallout 4

Both endings completed on build v3 from the same pre-choice save. On the confession route, Ivo walked to Ward with the case, stayed for the handover and kept the only ignition key after dawn. On the manifest route, the player delivered the case and Ward kept the only key. Ward received the medicine and the signed copy in both runs. The runner used the normal activation handlers and dialog buttons, moved the player between references, and accelerated the game clock for the overnight wait.

A separate fresh-game check exercised the physical interaction. From inside the cargo bed, looking down at the clipboard showed **Read the signed manifest**. Pressing **E** opened the document and started the objective to find the driver.

