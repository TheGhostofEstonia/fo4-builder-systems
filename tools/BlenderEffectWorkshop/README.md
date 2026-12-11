# Fallout 4 Effect Workshop

Open **Examples/EffectGallery.blend** in Blender 5.2. In the 3D View, press **N** and open **Fallout FX**. Each of the four scenes is an editable camera source and one Fallout effect. The preview below shows individual compressed sprite tiles. The game adds the particle motion, gradients, animated sheets, other layers and lighting.

![One decoded tile from each exported atlas](Examples/AtlasSamples.png)

## Create an effect

1. Save a copy of the gallery as your own project. For a fresh effect use a new Blender scene, select an effect family, then **Load native layers**. Reloading resets that scene's layer settings. If you copy a scene, assign a new local FormID and Effect ID before including both copies.
2. Give the scene a plugin name and an Effect ID. Use the same plugin name on scenes that belong together. Keep local FormIDs stable after shipping. The gallery uses decimal 2048–2051. Switching a published record between an explosion and an ambient object should use a new FormID.
3. Select a particle layer. Size, speed, lifetime, birth rate, base brightness and RGB tint are multipliers. A value of 1 preserves the donor setting. Speed, lifetime and birth-rate edits include applicable native scalar animation keys and their tangents. Birth rate and lifetime share a fixed particle pool. Increasing them too far can saturate it. Base color and brightness may also be driven by native shader controllers and gradients.
4. Use the shipped texture, select a compatible DDS atlas, or frame your own Blender effect with the scene camera. Set the first and last frame and **Bake camera into selected layer**. The baker samples the camera across that range, assembles frames in the actual native UV order and assigns the resulting DDS to the layer. The example uses shader nodes for flame, emissive geometry for sparks, backlit droplets for spray, and a turbulent volume for the blast cloud. Cached smoke or fluid simulations can use the same camera workflow. Keep the subject inside frame and leave a transparent margin. The game controls whether atlas tiles advance or are chosen as variations.
5. Save the blend, then **Export bundle to Fallout 4**. This publishes all included scenes with the current plugin name. The *Data folder override* accepts a staging Data directory for offline builds. With it empty, output goes directly into the selected game installation. The exporter writes an ESP, loose NIFs and any custom DDS atlases. It prints the record IDs, pool capacities and receipt in Blender's system console.

## Bake a storm shelf

From **N > Fallout FX > Bake storm cloud layer**, choose a seed, cool daylight or copper sunset lighting, and the destination DDS. The seed changes the three-dimensional cloud field. The output is a transparent 2048 by 512 hemispheric BC7 texture with mipmaps for a weather dome or curved effect surface. The bake runs in the installed Texture Workshop Python environment. The current Blender scene can be empty. Safe Haven uses this same baker for its moving weather layer.

## Use the assets in the Creation Kit

### Author variations and timed cues

In Creation Kit opened with **CKWorldTools.exe**, choose **CK WORLD TOOLS → FX Variation Workshop…**. This starts a separate Blender process with a fresh project and a unique bundle name. Save the project, then use **N → Fallout FX**. To use the supplied examples directly, load **UPTFX_VariationLab.esp** as the active file in CK, or open **Examples/VariationLab.blend** in Blender. An existing Blender process needs a restart to pick up the updated add-on. The CK launcher uses the Blender executable on PATH or the local Steam installation. An alternative executable can be set with the **Blender** key in the **[Runtime]** section of CKWorldTools.ini.

1. Select **Duplicate FX settings** on a loaded effect. The copy gets an unused FormID in the bundle and its own effect settings. The two scenes share the camera, materials and bake geometry. To paint the sprite differently, assign a separate atlas to the copy.
2. Enable **Override emission volume** on a sparks or waterfall layer. Width, height and depth are full dimensions in local emitter units. For a line source, widen one dimension and keep the other two small. **Gravity multiplier** scales the existing force fields on layers that have them. Zero removes their strength and negative values reverse them. **Override color over life** sets birth, midlife and death RGB while retaining the source alpha fades and phase timing. The atlas and native shader still contribute to the final color.
3. Give each participating scene a distinct positive **Cue order**. Set **Seconds before this step** for its lead-in. For a movable static, set **Emitter duration** to the time it should remain visible. At the end of that interval the button disables and deletes its spawned emitter. An explosion plays its native one-shot animation. A zero order keeps the effect available as a standalone record.
4. Export the bundle and place **UPTFX_&lt;bundle&gt;_Cue** from the CK Activator list. Local ID **0xFFF** is reserved for the button. For a mixed cue, link the button to an XMarker, then link that marker to the next, in playback order. Use unkeyworded links. Each placement of the same button can have its own chain. A single link directs all steps to one point. Without a link, the button is the origin.
5. The script properties **Effects**, **Delays**, and **Durations** are parallel arrays. **Effects** accepts Movable Static and Explosion forms, including stock smoke. For explicit destinations, supply a **Markers** array with the same ordering on the same script binding. When overriding a placed reference's script properties, keep the full sequence binding together. Unset marker slots use the button's first link or the button itself. Legacy explosion-only buttons use **Bursts** and **Delays**. A button can be activated again after its last step.

For overlapping effects, enable **Use overlap timeline** on each participating scene. Set **Start time (seconds)** from button activation, in ascending **Cue order**. Equal start times play together. **Emitter duration** sets how long each movable static stays up. **Burst tail (seconds)** reserves time for an explosion to finish before the button rearms. In CK, the parallel **Starts** array selects this mode. To extinguish a fire on a blast, schedule the blast at the fire's start time plus its duration. The script starts the blast and then removes emitters ending on that beat. Further presses during playback are ignored.

To let the player interrupt a timeline, place an activator with an activation prompt. On the placed **cue**, add a linked reference to that activator with the base-game keyword **LinkCustom01**. Keep the unkeyworded link to the FX marker. The cue listens for player activation of that switch during playback. A press clears the cue's live emitters, skips its remaining steps, and selects the shutoff ending. A one-shot explosion already on screen finishes naturally. The switch can be an ordinary unscripted activator.

To play alternate endings, give each ending its own overlap timeline. In CK, place each exported ending cue as a persistent reference, or attach **UPTFXTimedCue** and its timeline properties to a persistent XMarker. On the main cue, link **LinkCustom02** to the shutoff ending and **LinkCustom03** to the uninterrupted ending. Either link may be omitted. Put mutually exclusive events such as the explosion in the appropriate ending. Each ending starts at time zero and uses the main cue's FX origin and marker chain unless its own **Markers** array supplies destinations. The player can restart the cue after the selected ending finishes.

Timeline cues send a **BranchFinished** Papyrus custom event after the selected ending clears. Its first argument is true for shutoff and false for uninterrupted completion. A Quest Workshop blueprint can use **fx_cues** to turn that decision into persistent stages and journal objectives. [Quest authoring example](../CKWorldTools/projects/AfterTheFlash/blueprint.json)

**UPTAssetTest demos.** The **Four-Stage FX Demo** console stands on a plinth in the southern extension at (12, -1500). From its north side the pads run left to right: Sparks02Large, SplitLogFire, SmokeSaugusFoundry, IonFlash. Each pad has its own persistent marker. The emitter holds are 4, 2.6, and 4 seconds with a quarter-second lead-in between stages.

The **Ignition and Blowout** console is east of it at (780, -1500). Face south and press **E**. Sparks ignite the logs, then smoke builds. Leave the fire burning for the eight-second main timeline and IonFlash detonates. Low red embers and a smoke plume linger on the charred bed before it goes cold.

For the other ending, press **E** on **Fire Shutoff**, the pedestal to the right as you face the logs. The flames go out, a steam vent plays, and lighter mist carries the cooling effect to its finish. The ignition console rearms after the bed clears on either path. Authored timings can run slightly longer under script load.

The sample has **RibbonSparks** (100 × 3 × 2 emission box), **IonFlash**, and **CinderAftershock**. **UPTFX_VariationLab_Cue** plays IonFlash immediately and CinderAftershock 0.85 seconds later. Each burst has zero damage and force. The CK handoff uses plugin files; reload the exported data in CK to view a new build.

**verify_variations.py**, run with Blender in background mode, reopens the sample, reads the installed NIF modifiers and the CK script's FormID arrays, and repeats the export into staging. **Runtime/UPTFXTimedCue.psc** and its compiled PEX ship with the workshop.

### Original effect gallery

Load **UPTFX_EffectGallery.esp** as data alongside your working plugin. Filter the Object Window for **UPTFX_EffectGallery**. The gallery contains new base records and can be loaded on demand. It makes no world placements and exporting does not edit the player's load order.

| EditorID | Type | Use in CK |
| --- | --- | --- |
| UPTFX_EffectGallery_Fire | Movable Static (MSTT) | Drag into the Render Window and position the emitter at the flame source. |
| UPTFX_EffectGallery_Sparks | Movable Static (MSTT) | Place at an electrical fault. The model retains the shipped autoplay graph and burst sequence. |
| UPTFX_EffectGallery_Waterfall | Movable Static (MSTT) | Align the top of the animated falling sheet with the lip of the drop. The editable particle layer supplies the spray. |
| UPTFX_EffectGallery_Explosion | Explosion (EXPL) | Use the record wherever CK expects an Explosion, for example on a test projectile. It has a visual model and zero damage, force and spawned projectiles. |

The NIFs can also be selected as models in existing CK designs under **Meshes/UPTFX_EffectGallery**. The core workflow reuses four native graph families. A Blender simulation supplies baked appearance. Fallout evaluates the donor's emitter topology, animation timing, native forces and LOD in real time.

## Base-game evidence

The exporter reads each source from the local **Fallout4 - Meshes.ba2**. The following record and block combinations were inspected against **Fallout4.esm**.

| Family | Shipped record and model | What drives it |
| --- | --- | --- |
| Fire | FireHitFXS, EFSH 0014237E, Effects/ShaderParticles/Fire02SmallFXSP.nif | Two mesh-emitter systems share an emission surface. Flame and flying bits have separate atlases, lifetimes and native controllers. The workshop exposes the model as a placeable ambient object. A different shipped small-fire arrangement uses a BSValueNode marker and a separate BSMasterParticleSystem model. |
| Sparks | Sparks01, MSTT 00045604, Effects/Sparks01.nif | Three box emitters, timed birth/visibility keys, an autoplay behavior, color and scale modifiers, drag, gravity and LOD. |
| Waterfall | FXWaterfall512x128, MSTT 001B8D75, Water/FXWaterfall512x128.nif | Animated effect-shader sheets, a spray billboard and one foam/spray particle system. The shipped billboard names WaterFoam.dds, absent from the base texture archives here. Export uses WaterFoam_d.dds, the map used by the adjacent sheets. |
| Explosion | MS16fragMineExplosion, EXPL 00123F1A, Effects/ExplosionGrenade01.nif | Four particle systems driven by a two-second sequence for the fireball, dark spots and two smoke layers, alongside light controllers. Gameplay settings live separately in the EXPL record. |

The exporter retains block IDs, unknown data, the graph, geometry, LOD modifiers and unedited texture references. It edits typed fields using the installed NifTools schema and updates the NIF block-size table when a field changes length. Format reference: [NifTools NIF object definitions](https://www.niftools.org/nifxml/niobject_list.html).

## Fidelity and cost

Camera baking moves shading, smoke and droplet rendering into Blender. The runtime samples BC7 atlases with mipmaps. Tile size controls texture memory. Doubling a tile's side roughly quadruples its memory footprint. Using the same DDS in several layers shares one content-addressed file. Native LOD settings are retained.

**Fold constant float curves** turns a provably fixed curve into a fixed native interpolator value. For cubic keys the optimization also requires zero tangents. Time-varying curves and event tracks retain their data. In the gallery this removes two float-curve lookups from the fire graph and six from sparks. The four families retain their original total of **594 particle slots**. Those are capacities, not a simultaneous-alive count. This optimization does not reduce translucent pixel overdraw. The workshop has no measured in-game FPS gain or visual-parity result.

For a visual/performance comparison, export the same design with curve folding on and off, and compare the same effect count, camera, lighting and distance. Keep atlas size and emission settings fixed. Assess runtime appearance in both daylight and darkness. For a fill-rate comparison, include a close view with multiple transparent layers overlapping.

## Installation and verification

The installed add-on uses the local FalloutAnimationPipeline archive reader and transaction writer, NifTools' nifgen library from the existing Blender installation, and Tools/Elric/texconv.exe. Run **Install.ps1** to install an updated copy into the Blender user add-ons directory. An already-open Blender process picks it up after restart. Save any open work first.

**build_examples.py** recreates the supplied examples, bakes the atlases and publishes the gallery. **verify_gallery.py** opens the saved gallery in a separate Blender process, runs the normal export operator and checks record types, local IDs, NIF dependencies, DDS layout, the neutral byte-for-byte NIF round trip and constant-curve equivalence. Both scripts use Blender's Python. Effect records can also be authored by script using scene.fo4fx, read_layers(scene) and publish.export(), as in the example builder.

Export history is under **Tools/BlenderEffectWorkshop/exports**. Its receipts work with FalloutAnimationPipeline's installation.rollback. Publishing refuses to replace independently edited files and leaves unused atlases available for older projects.
