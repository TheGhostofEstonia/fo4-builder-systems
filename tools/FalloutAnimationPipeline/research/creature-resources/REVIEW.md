# Creature resources: review and pipeline implications

Reviewed 2026-10-22. This is a reference review and implementation plan, not evidence of completed creature integration. Key pages were checked as rendered pages as well as extracted text. The supplied PDFs and companion assets remain unchanged.

## Sources

The creature series is by IceStormNG, commissioned by Velvet Goat. Its concrete authoring workflow uses 3ds Max 2013, Bethesda's exporter, Havok Content Tools 2014.1-r1 and Havok Animation Tool. Translate its file/data requirements into our Blender workflow; do not assume its historical statements about community exporters describe current PyNifly.

- [Part 1: Skeleton, 29 pages](<C:/Users/taavi/Downloads/New Creatures Behavior and Implementation Tutorial-56676-1-00-1639800561/New Creature Tutorial/New Creatures - 01 Skeleton.pdf>)
- [Part 2: Behaviors, 25 pages](<C:/Users/taavi/Downloads/New Creatures Behavior and Implementation Tutorial-56676-1-00-1639800561/New Creature Tutorial/New Creatures - 02 Behaviors.pdf>)
- [Part 3: Creation Kit integration, 35 pages](<C:/Users/taavi/Downloads/New Creatures Behavior and Implementation Tutorial-56676-1-00-1639800561/New Creature Tutorial/New Creatures - 03 Integration in CK.pdf>)
- [Object modifications reference, one long page](<C:/Users/taavi/Downloads/Explanation of F4 Object Modifications.pdf>): archived forum material credited to OpheliaNeoma, with additional observations by neptEuropean. Some entries explicitly describe uncertainty or untested behavior.
- [Companion Havok Behavior Patcher documentation, seven pages](<C:/Users/taavi/Downloads/New Creatures Behavior and Implementation Tutorial-56676-1-00-1639800561/New Creature Tutorial/Files/HavokBehaviorPatcher_1.3.2/Documentation.pdf>)

`resources.json` inventories 114 source files with absolute paths, sizes and SHA-256 hashes. There are 90 pages in the four supplied PDFs, plus seven pages in the companion patcher manual. All 33 inventoried XML files parsed successfully; this establishes XML syntax only.

## Findings that affect the existing pipeline

### 1. A matching animated model is only part of a creature

Part 1, pages 4, 6-8, 13 and 20-28, distinguishes the rendering/physics skeleton NIF from the Havok animation skeleton. The NIF can also hold attachment nodes, controller geometry, bounding information and ragdoll data. Havok's animation rig can be a subset; its bone names, hierarchy and order must remain consistent across exports.

Our `blender_model_export.py` currently creates a skinned `model.nif`, an animation `skeleton.hkx` and a profile. It does not build the complete physical `Skeleton.nif` described in the tutorial. Validated skin bone names are therefore not enough to claim a finished new creature.

Future work: define separate animation-bone and NIF-node manifests; export/validate `Skeleton.nif`; distinguish controller, optional bumper, hit/ragdoll shapes and constraints. Do not treat the existing static object collision exporter as a replacement for a character controller or articulated ragdoll.

### 2. Grounded character jumps need a separate motion policy

Part 2, pages 5-8 and 21-22, distinguishes engine-driven, graph-driven and animation-driven movement. It describes temporary animation-driven states using `bAnimationDriven`, `bAllowRotation` where needed, and a `BSIsActiveModifier`. It puts planar travel on `Root` and jump height on `COM`.

Our current `full` extraction mode really writes XYZ extracted-motion samples, and its binary tests remain valid. Those tests do not prove that a character controller will use vertical Root displacement as a jump. This is an important limit, not a reason to silently rewrite all existing clips.

Future work: a grounded-character jump preset with planar Root motion and COM elevation; explicit movement-mode settings; state enter/exit checks; an in-game test measuring actor movement and visible body movement separately. Preserve generic XYZ extraction for experimental or asset-specific uses.

### 3. A behavior build needs project and character descriptors

Part 2, pages 13-19 and 23-25, covers root/core graphs, Bethesda-specific nodes, the character descriptor and the project descriptor. The root must expose the events and variables used by its child graphs. The character descriptor must point at the root behavior; the race's behavior field later points at the project, not directly at the core graph.

The bundle includes:

- `Files/CharacterProject.xml`: actual Havok 2014 project-container template, with a character filename reference and Z-up world convention.
- `Files/CharacterController.xml`: descriptor replacement fragment.
- `Samples/ExampleRootBehavior.xml`: root graph containing `BSBehaviorGraphSwapGenerator`.
- Seeker Mine and Sentry Machinegun Turret projects, export XML and patch fragments, including a `bAnimationDriven` binding.
- A modified `hkxpack-cli.jar`/core JAR and Havok Behavior Patcher 1.3.2.

The tutorial reports that its HAT export is 32-bit and needs conversion for FO4. A future backend must verify 64-bit output and read it back, rather than trust an HKX extension or the packer's exit code.

Future work: template-based project/character generation; root/core event and variable consistency checks; unique object IDs and valid references; correctly ordered root containers; optional dynamic Idle support through `DynamicAnimationTaggingGenerator`; integration tests using the supplied projects. The tutorial's foot-IK section explicitly leaves detailed configuration to HAT documentation, so it is not a complete contact-IK recipe.

### 4. Patching needs semantic validation

The patcher manual and inspected snippets describe replacement by node class/name, variable/property index resolution, `userData` adjustments and root synchronization. Root synchronization can overwrite its selected root file; character-property injection replaces the property array.

Future automation should use working copies, reject ambiguous node matches, resolve names to indices, retain existing property ordering, validate every reference and publish transactionally. The manual's event-token description appears ambiguous; verify supported token syntax before implementing it. Merely reversing an XML node list is not a complete substitute for the patcher.

### 5. CK publication goes beyond an NPC Idle binding

Part 3, pages 4-6, 15, 18, 23-30 and 34, describes body-part data, Race, skin Armor/Armor Addons, movement types, action/event integration, animation metadata and NPC records. Body-part/VATS nodes can be needed even when they are not animated. Skin slot coverage and race links must agree.

The Race's Body Data behavior field points to the packed project file. Animation Manager action/event mappings separately register the root/core graphs. Existing human `PlayIdle` publication does not create these records for a new creature.

Future work: a creature manifest and typed generation/validation of `RACE`, `BPTD`, `ARMO`, `ARMA`, `MOVT`, action/Idle and NPC/reference records. Preserve source plugins, derive master tables and reference mappings, and test a minimal idle/walk/stop creature before adding combat.

### 6. Animation metadata generation must be managed

Part 3, page 30, describes Creation Kit's `-GenerateAnimInfo` workflow and regeneration after relevant graph/animation changes. It also discusses existing loose `AnimTextData` belonging to other mods.

Future work: validate the installed CK command syntax, normalize copied PDF dash characters, generate in an isolated working setup, check nonempty expected outputs, record input/output hashes and install only owned generated files with rollback. Do not reproduce the tutorial's shared-directory deletion procedure against the user's live Data folder.

### 7. OMODs belong in equipment configuration

The object-modification reference is about equipment record properties, types and operations. Useful areas include weapon animation flags, reload/attack timing, keywords, material swaps and stat changes. It does not supply creature behavior graphs or moving train collision.

Future work: a separate equipment-property editor with explicit value types and operation choices. Preserve uncertainty noted in the reference, especially weapon-speed behavior and legacy/untested fields. Verify proposed changes against actual records and runtime behavior before making them defaults.

## Suggested implementation order

1. Add creature validation and the grounded-character motion preset.
2. Build a minimal project/character/root/core bundle from the supplied templates in staging.
3. Complete the physical skeleton/controller path and test one simple creature.
4. Generate its race/skin/movement/action records, animation metadata and a test actor.
5. Add combat and optional IK/advanced graph features once idle, movement and stopping work in game.
6. Keep equipment/OMOD tooling as its own module.

This review did not run the bundled executables/JARs, generate animation metadata, modify game plugins or change runtime code. The existing pipeline's implementation and gameplay-verification status is unchanged.
