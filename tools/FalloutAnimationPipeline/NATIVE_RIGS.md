# Native skeletons and ragdolls

`native_rig.py` builds both files Fallout 4 needs: the complete animation and
ragdoll `Skeleton.hkx`, and the physical `Skeleton.nif`. This is native Havok
2014.1 data. Blender rigid-body settings alone are not exported game ragdolls.

The Creature Project's optional `physics` field names a `creature_physics` JSON
specification. Creature Studio's normal Check and Build operations validate and
build it. Its optional `behavior` field selects an authored ground-creature role
graph, which permits an independent bone vocabulary and hierarchy. Projects
without `behavior` retain the inherited-graph workflow and its compatibility rules.

## Authoring

1. In Creature Studio, choose **Author a new ground-creature graph**. Export
   the weighted mesh, armature and Actions through Blender's creature tools.
   The receipt supplies the exact bone names, parents and rest transforms.
2. On **Physics**, use **Read exported bones**, choose a separate head bone
   when wanted, then **Generate from exported rig**. The new-graph route uses
   `generic_spec`: it suggests major physical bones from this rig rather than
   requiring the molerat's indexed bone names.
3. Review the body table: bone, physical parent, endpoint, radius, mass and
   joint type. Review controller radius, overall height and center as well.
   Generated capsules are a starting draft, not an anatomical fit or solver test.
   Existing angular limits are retained when a body keeps the same joint type;
   full joint settings remain editable in its physics JSON.
4. Save, **Check project**, then **Build staged creature**. Complete **Generate
   CK animation data → Install checked creature → Install CK animation data**
   before a separate game check. Missing/invalid CK speed or offset data must
   be resolved even when the skeleton and graph files pack successfully.

The inherited-graph route still uses the molerat's 20 semantic physical slots.
Its compatible default draft remains available through the same UI and through
`python native_rig.py defaults profile.json physics.json`. Keep that graph's
required ordered bone roles when changing proportions or appending bones.

The standalone backend also accepts an unrelated hierarchy and authored capsule
tree. It can be used directly after preparing the profile and specification:

```powershell
python native_rig.py build profile.json physics.json fresh-output-folder
python native_rig.py audit fresh-output-folder\native-rig.json
```

The backend accepts 2–512 unique animation bones in parent-first order, with
finite unit-scale rest transforms. A physical setup has 1–128 capsule bodies
and exactly one joint for every body after the first. Physical parents must be
ancestors in the animation hierarchy. The currently installed molerat assets
provide class defaults; their original anatomy, dimensions and masses do not
dictate the new authored skeleton or ragdoll.

Each body specifies `bone`, `parent`, `end`, `radius`, `mass` and `joint`.
`end` is another bone whose rest position defines the other capsule endpoint;
using the same bone gives a spherical capsule. Distances are **game units**,
mass is kilograms, and angles are radians. The legacy key `body_part` is a
**Havok skeletal-part tag** used by physical collision filters, from 0 to 31.
Generic drafts use **BODY = 2** and optional **HEAD = 1**. CK Body Part Data
(BPTD) uses a separate numbering system: **Torso = 0**, **Head = 1**, **Root = 18**.
The BPTD Root entry must name the exported profile's actual animation-root bone;
it is a native actor/body-part role, not physical body number 18. It does not
require putting a capsule on that animation root. Configure each system with
its own enum; the physical tag is not a BPTD row index.

```json
{
  "bone": "Head",
  "parent": "Neck",
  "end": "Nose",
  "radius": 8,
  "mass": 4,
  "body_part": 1,
  "joint": {
    "type": "ragdoll",
    "twist": [-0.35, 0.35],
    "cone": 0.65,
    "plane": [-0.5, 0.5]
  }
}
```

A `hinge` joint uses `type` and `twist`, with optional `axis: [x,y,z]`: a unit
axis in child-bone space. Its default is local Z, transverse to the local X
direction of a typical leg bone. Matching frames in the parent and child keep
the joint aligned at rest. All limits must contain the rest pose.
The controller specifies `radius`, overall `height` including its caps,
and `center: [x,y,z]`; height must be at least the capsule's diameter.
Its wider bumper retains the stock rig's positive ground clearance, so enlarging
that capsule does not push its lower cap into the floor. Skeleton bounds include
the resulting body transforms and collision extents.

Reusing an existing behavior graph imposes **additional restrictions**. The
inherited molerat path preserves its animation-bone prefix and physical slots,
retargets retained clips to the new rest pose, and permits appended animation
bones. The authored ground-graph route instead generates its character/behavior
data and body-part/attack links for the supplied skeleton. It currently covers
ground locomotion, turns, attacks and native ragdoll; flying, swimming, arbitrary
Havok modifier networks and other creature-specific systems need separate work.
Build also creates native action-to-event IDLE registrations for movement,
available turns, living/dead initialization and ragdoll/death. These supported
mappings need no manual Animation Manager setup. Authored ground graphs get a
typed native walk/run movement default and disable inherited warning-radius
behavior; inherited donor graphs retain both original settings.
The generated lifecycle handles native equip/unequip notifications, separate
calm/combat locomotion and return from attacks to combat readiness. These are
the ground creature's native AI/animation connections, without a Papyrus driver.
Use the full [FullCreature project](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/FullCreature/FullCreature.creature.json)
and [Blender source](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/FullCreature/FullCreature.blend)
for the current asset workflow. It reuses complete rat art/rig with a new authored
graph. BPTD Root18 targeting the animation root restored visibility. Corrected
graph/animation drive flags and fresh CK data are built and installed; the
[latest passive runtime report](C:/Users/taavi/source/fo4-roadmap-work/creature-authoring-v3/full-restage-20261118-153716/runtime-proof.json)
establishes autonomous approach toward a stationary player, repeated attack
events and player damage. The user confirmed other systems function but did
not notice whether the legs moved. Leg motion and complete visual poses remain
unconfirmed. No new visual ragdoll or player-blocking validation is claimed;
earlier RatLab ragdoll evidence does not transfer to this graph. The older
invisible-actor run only demonstrated short-range walking after player approach,
not long-range pursuit or rendered poses.
NewAnatomy remains a historical minimal anatomy example.

## What is generated and checked

- Animation hierarchy and rest pose, a reduced physical hierarchy, and both
  directions of the `hkaSkeletonMapper` mapping.
- Capsule shapes, positive mass and inertia, connected ragdoll/limited-hinge
  constraints, rest-aligned joint frames, and authored angular limits.
- `bhkRagdollSystem`, native BIPED collision objects with matching body indices,
  physical controller and bumper capsules, skeleton bounds and bone LOD metadata.
- Separate unit conversion: animation HKX uses game units; physical NIF Havok
  payloads use game units divided by 69.99125.
- Current source/spec/tool/template hashes, decoded current HKX object graphs,
  complete geometry/constraint/mapper semantics and exact NIF node assignments.
  Audit uses temporary scratch space and does not modify the author bundle.
- An independent native capsule codec checks the actual binary relative-array
  counts and targets, all support vertices, plane geometry, face winding/index
  ranges and disabled SIMD padding planes. HKXPack XML roundtrips cannot validate
  these arrays: its inherited `hkRelArray` handling uses the wrong base and count.

Builds require a fresh folder outside live Data and separate from inputs. Audits
reject edited outputs, stale inputs and changed tools. Even updating a receipt's
output hashes cannot authorize a changed joint or skeleton against its source
specification.

The retained graph's locomotion, attacks, navmesh traversal, death transitions
and powered ragdoll response still require a game check. Offline format checks
and successful Blender rendering do not establish those runtime behaviors.

Walk/run Actions must translate the animation-root bone forward along +Y over
each stride so CK can derive movement speed. The generated ground graph uses
native graph-driven steering and speed, while attacks and authored moving turns
can use animation-driven travel. Check the converted clip's extracted root
motion as well as its pose; keep idle cycles stationary.

## Research and implementation evidence

The installed game's molerat skeleton was decoded as two `hkaSkeleton` objects,
one `hknpRagdollData` with 20 bodies and 19 joints, two skeleton mappers, capsule
shapes and their supporting physics scene. Its physical NIF contains a separate
`bhkRagdollSystem` and a controller/bumper `bhkPhysicsSystem`. This differs from
the older Skyrim `hkpPhysicsData` ragdoll workflow.

The local author tutorial, **Fallout 4: New Creatures**, part 1 by IceStormNG
(under `research/creature-resources`), explains the two skeleton roles, reduced
physical skeletons, n−1 ragdoll constraints, the allowed hinge/ragdoll types and
character controller/bumper roles. Its legacy Max UI is replaced here by the
existing Blender export and direct native generation.

Primary project references:

- [PyNifly animation and skeleton workflow](https://github.com/BadDogSkyrim/PyNifly/blob/main/ANIMATIONS.md)
- [HKXPack packing/unpacking](https://github.com/Dexesttp/hkxpack)
- [PyNifly native FO4 physics implementation](https://github.com/BadDogSkyrim/PyNifly/blob/main/io_scene_nifly/pyn/bhk_autounpack.py)
- [FO4 native physics and Havok class research](https://github.com/ArthurHub/CommonLibF4VR/blob/master/HAVOK_PHYSICS_ADDITIONS.md)

The installed HKXPack initially silently read packed body-shape and joint-data
pointers as null. Its reader bytecode showed a sequential fixup-table consumer;
its writer queued pointers embedded in struct arrays after owning references.
The backend restores declared member traversal order for those existing fixups,
then independently unpacks the resulting binary and compares its entire object
graph. It also normalizes the optional v11 header padding for standalone physics
roots. Both corrections are local to generated files; installed libraries remain
unchanged.

An initial runtime attempt exposed another engine-critical error that an XML
roundtrip missed: empty XML support arrays became count-one native arrays whose
targets escaped the capsule object. `havok_capsule.py` now writes complete native
capsule support data directly, with field-relative offsets and the same structural
counts as vanilla (8 vertices, 8 planes, 6 faces, 24 indices). Its separate decoder
also accepts actual unmodified vanilla capsules and rejects the old invalid
layout. Native physics must still be tested in game; format validation is not
Havok solver execution.

`python -m unittest tests.test_native_rig -v` includes a genuinely unrelated
four-bone hierarchy and three-body/two-joint ragdoll, native NIF library reopening,
read-only audits, stale-input rejection and tampered pose/joint rejection.
