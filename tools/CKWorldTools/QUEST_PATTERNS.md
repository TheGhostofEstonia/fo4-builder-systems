# Native delivery, escort, defense and conversation recipes

These are playable native QUST/alias/Papyrus patterns. Conversations use real
MESG choice menus with native quest-stage conditions; they do not generate the
Fallout 4 dialogue wheel, scenes, new recorded speech or lip files.

The current Elise v4 quest is preserved. The four examples below have distinct
plugin and quest identities. A source build and record inspection are not proof
that navmesh, combat or save/load behavior has passed an in-game test.

## Authoring

Use the existing native pipeline from the CKWorldTools directory:

```text
python quest_native.py recipe --input projects/QuestGraphExamples/NativePatterns/base-delivery.json --spec projects/QuestGraphExamples/NativePatterns/delivery-recipe.json --out delivery-next.json
python quest_native.py build --input delivery-next.json --out delivery-build-next
python quest_native.py inspect --plugin delivery-build-next/CKWTPatternDelivery.esp
```

Replace `delivery` with `escort`, `defense` or `conversation` in the fixture
filenames. Expanded `blueprint-<kind>.json` files are also supplied. A new output
file/directory is required. Publication uses the existing transactional
`publish` command and requires CK/game closed; it does not enable plugins.

A recipe is `{kind, pattern}` plus optional `stages`, `objectives`, `aliases`,
`actors`, `contacts`, and `rewards` arrays. The companion arrays use the existing
native blueprint formats. The implementation and CLI remain the same for an
assistant adapter and manual use. `recipe.schema.json` describes the recipe
surface; Python validation additionally checks native identity, form, alias and
stage relationships.

Reapplying a recipe is idempotent. New rows must use unused identities, or match
an existing row exactly. A revision of an existing pattern can revise its
referenced stage/objective/reward rows, while preserving pattern ID, alias IDs,
stage IDs, and existing conversation message IDs. Changes to existing actors,
contacts or aliases use the explicit blueprint patch interface. In particular,
a recipe cannot silently replace an unrelated existing stage or actor. Review
selected stage/objective IDs when extending an existing quest.

Patterns require `run_once: true`. Saved one-time guards belong to that quest
instance; repeatable radiant quest design is outside this version's contract.
Rebuilt scripts include explicit disposable-session regression reset handlers:
quest OnReset clears reward guards, and alias OnAliasReset clears saved
pattern/timer state while run-generation checks reject stale callbacks. This
requires rebuilt generated scripts; older installed example bundles and Elise
v4 lack the handlers. Reset never restores inventory, caps/XP, actor life or
position. Escort v7 cleared native quest state on reset. Run Once retains the
already-run restriction, so restart was refused after both bridge and manual
console reset. Replay needs a repeatable quest; these recipes still require
run_once and no repeatable replay has been live verified.
Script names derive from stable pattern IDs, so array reordering preserves the
same script identities. All sources are written before the first Papyrus compile
so a helper import cannot accidentally resolve an older installed source.

## Delivery

`deliveries` entries contain `id`, `player_alias`, `recipient_alias`, `item`,
`count`, `requires_stage`, `ready_stage`, and `stage`.

The PlayerRef alias checks inventory when the active stage starts, when matching
items are added, and after loading a save. Once the player holds the required
count, it advances from `requires_stage` to `ready_stage`. The recipient's
player-only OnActivate transfers exactly the specified count using native
RemoveItem, checks both inventories, marks its saved delivery guard and advances
to `stage`. The normal one-time reward helper can run at that success stage.

If the player drops or uses the items after reaching the ready stage, activation
does not pay or advance; a notification explains the missing items. The quest
remains at its return objective until the items are reacquired. A transfer the
engine refuses cannot award success. This is a base-form inventory delivery,
not a unique-reference provenance system; quest-protected items and concurrent
inventory modifications need project-specific design. Use ordinary transferable
items in a dedicated recipient's inventory.

Stages must increase, the player alias must be PlayerRef, the recipient must be
an actor, and item records must resolve to an inventory form in the declared
masters. Count is bounded to 1..1,000,000. The recipe never creates or removes
items merely by starting the quest.

## Escort

`escorts` entries contain `id`, `alias`, `destination`, `requires_stage`, `stage`,
`fail_stage`, `timeout_seconds`, `arrival_distance`, and `speed`.

The build creates a native Travel `PACK` attached through the actor alias's
`ALPC` list. Its owning-quest stage condition makes it eligible only during
`requires_stage`; `EvaluatePackage(True)` asks the actor to select that package.
The engine owns movement. A separate 0.5-second script poll requires a living
actor actually within `arrival_distance`, with matching worldspaces and, for
interiors, the same parent cell. An actor already there succeeds immediately.
Death, a missing actor/destination, or timeout selects the failure stage. The
saved start guard prevents repeated OnLoad/stage notifications from restarting
the timeout. A saved terminal claim prevents competing callbacks from executing
both success and failure. Timers are canceled on exit/shutdown, and package
reevaluation releases the actor after the active stage ends.

This is a bounded **protect an actor walking to a fixed destination** pattern.
It is not a companion/follower framework, teleportation, or a general route
planner. Use a short connected navmesh in one worldspace or interior. The Travel
package uses normal native interruption rules; an interruption alone is not an
immediate failure, but arrival must still occur before the saved timeout.
The original example uses a 384-unit Sanctuary walk, 128-unit arrival radius and
60-second timeout; later live fixtures have separate placement revisions.
`speed` selects native preferred walk at 0, jog for values strictly between 0
and 1, and run at 1. It is not a continuous speed multiplier. Arrival radius is
32..512 units; the package's smaller destination radius leaves the script's
independent arrival test in charge of success.

The actor must use a required `allow_dead` alias and be mortal. Generated talk
contacts are essential and cannot be escort subjects. `actors` now supports
`friendly: true`: it removes inherited factions, sets unaggressive AI, and retains
the direct donor's mortal combat data, inventory and appearance. It does not
change the donor record or create a player teammate.

## Timed defense

`defenses` entries contain `id`, `controller_alias`, `protected_aliases`,
`requires_stage`, `stage`, `fail_stage`, `seconds`, and optional `enemy_aliases`.

The controller is a PlayerRef alias. It starts one native seconds timer on entry
to the active stage. Saved state prevents a reload or repeated notification from
starting the duration again. On expiry, a global helper taking native `Quest`
checks that every protected alias resolves to a living actor and that the quest
is still at the active stage; only then can success advance. Missing/dead actors
fail. The single controller registers native remote OnDeath/OnLoad events on
the protected actors and owns both terminal outcomes. Its saved decision flag
is claimed before native terminal calls, so competing timer/death callbacks
cannot both execute success and failure fragments. The escort uses the same
single-owner rule. Stage gates also reject events after the active stage ends.

Optional dedicated enemies receive native `StartCombat` against the first
protected actor when defense starts. They are ordinary placed actors, not
spawned waves. Pre-killed enemies are skipped. Surviving enemies remain ordinary
actors after the objective ends. The recipe's success invariant is survival for
the duration, not killing every enemy. Native seconds timers follow the engine's
pause/save semantics, which must be tested in the intended quest context.

The protected actors require mortal, non-player, `allow_dead` aliases. Their
active stage cannot simultaneously belong to a kill group, escort or competing
OnDeath stage binding. Failure stages cannot contain success rewards. Timers
are canceled on stage exit and alias shutdown. A missing required alias may
prevent the quest starting at all; the helper also fails closed if a reference
becomes unavailable after startup.

## Branching conversations

`conversations` entries contain `id`, `alias`, and `nodes`. Each node contains
`local_id` (a new MESG ID), `requires_stage`, `title`, `text`, and 1..9 `choices`.
Each choice contains its button `text` and destination `stage`. A single button can acknowledge a linear handover or epilogue.

Player activation opens the eligible native message box. Buttons have native
GetStage conditions on the owning quest; the script rechecks the stage after
the modal menu closes, then sets the selected stage. If that stage has another
node in the same conversation, it opens next. Reentry is guarded while a menu
is open. Every choice must advance to a later stage, so menu chains are bounded
and do not loop. Distinct outcomes can run normal stage fragments/rewards.

Only one activation owner is allowed per alias/stage: generated greetings,
delivery turn-ins, raw OnActivate bindings and menu nodes cannot compete there.
Message IDs cannot collide with quest, actor, reference or INFO IDs. Native
readback independently decodes messages, titles, button text and CTDA stage
conditions; it rejects unsupported fields/owners and malformed conditions.

## Validation and playtesting

Run the new focused suite separately:

```text
python -m unittest discover -s tests -p test_quest_patterns.py
```

Also run the existing native, contacts and encounters suites after all feature
implementation is complete. Do not use broad `test_quest*.py` discovery because
the legacy QuestAuthor harness has a different invocation contract. Tests cover
repeatable expansion, identity and stage collisions, bounds, saved guards,
native VMAD/MESG readback, typed references, friendly actors, and unchanged v4
Elise sources/readback. Source contract regressions do not execute Papyrus in
the engine. See `projects/QuestGraphExamples/NativePatterns/PLAYTEST.txt` for
the required fresh-session gameplay checks. Enable only one example at a time:
their Sanctuary placements overlap, and defense enemies can attack other actors.

Implementation evidence: the installed Base `Actor.psc` declares EvaluatePackage
and StartCombat; `ScriptObject.psc` declares timers and remote
events; `Quest.psc` declares OnStageSet; `Message.psc` declares Show; the local
xEdit `research/wbDefinitionsFO4.pas` supplies MESG, PACK and ALPC layouts.
`quest_ai_packages.py` owns Travel generation and independent strict readback,
using the vanilla Travel template and direct-reference Travel instance as local
record evidence. No guessed engine offsets or generated fragment-script casts
are used. Native-PACK escort v5/v6 failed at stage 200 without success rewards.
The native audit confirmed an encoding defect: generated record version 131
requires Any month 00 in PSDT; FF is the pre-version-122 encoding and was rejected
before CTDA evaluation. The writer now emits 00. Readback labels the historical
bad encoding with `schedule_error` so an installed broken bundle can be inspected
and repaired; that diagnostic is not valid-schedule acceptance. See
`test-output/quest-system-20261201-live/runtime-package-audit/SCHEDULE_FINDING.md`.
Corrected v7 PASSED its fresh live selection/movement/arrival case in 18.245 s:
CKWTTravel_5f00ed77_ShortWalk was current, distance changed 140.76 -> 74.89, and
stage 100/objective completion paid 50 caps and 25.75 observed XP once. The
separate reset case cleared native state but errored when the Run Once quest
refused restart; the later audit confirmed the retained already-run restriction.
See the evidence index for both reports, reset semantics and retained failures.

After this live pass, selective cleanup disabled the three original fixtures,
removed only the added Defense list entries, and restored temporary logging.
Runtime v10 and Elise remain enabled. The final evidence index links the receipt
and matching installed-file hashes; the disposable game is closed.

## Evidence and world changes

Use an `investigation` recipe when the player can find different combinations of evidence and decide when to submit a report. A clue names a placed activator or actor alias and a dedicated journal objective. Player activation displays and completes that objective. The review alias counts the distinct completed objectives at the active stage. It selects `stage` on meeting the threshold and `insufficient_stage` otherwise. Either stage can continue the story. Reserve the clue objectives for this system and keep the alias/objective pairs stable across published revisions. The state survives ordinary saves.

The Flood Mark requires two of three clues. Its route suite saves with the sample already collected, tries the shift log, reloads and repeats the sample, then reloads and tries the gauge. The two valid combinations reach the same ending. The repeated sample counts once. [Investigation recipe](projects/FloodMark/recipes.json) · [Test routes](projects/FloodMark/routes.json)

Use the independent `world_changes` array on any native blueprint to change the physical scene at a stage. Each entry names one stage and two lists, `disable` and `enable`, containing project-owned placement EditorIDs. Set `initially_disabled: true` on a placement to start it hidden. The generated stage fragment disables the old props and enables the replacements before executing that stage's authored code. A decision stage followed by a terminal stage lets the player receive the physical consequence before the quest closes. Both lists may reference multiple placements. A placement may change again at a later stage.

For in-game proof, use a `world` route assertion with the placement EditorID and expected `enabled` boolean. If the player is in the area, add `attached` to check the actual 3D model. This separates a disabled object from an enabled object in an unloaded area. The probe records the resolved form ID, runtime flags and 3D attachment. [Physical placements and stage changes](projects/FloodMark/blueprint.json)
