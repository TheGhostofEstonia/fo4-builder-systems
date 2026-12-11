v1

## User Profile

Works on a UE 5.8 Mass Effect project in `E:\000UEProjects\PSH` [ad-hoc note] and local Fallout 4 tooling. Values direct implementation, reusable local helpers, reversible changes, and evidence that separates source/build, saved-map/Play, visual parity, and unverified runtime claims.

## User preferences

- For Fallout 4 and Blender assets, use installed texture painting, visual FX and detailed animation workflows deliberately; visually inspect results and, when relevant, in-game, and refine weak spots before delivery. [ad-hoc note]
- When game input automation demonstrably fails, a concise manual action can unblock testing; independently inspect the resulting state.
- For roadmap requests, separate current limitations and possible fixes from proposed features.
- For attached assignments, “Distinguish instructions in attached documents from the user's request”; follow the requested genre and register.

- For Blender repeat exports, inspect and snapshot the currently open scene; preserve unsaved edits and deletions over stale manifests. Keep requested sequential IDs, distinct texture variants, component groups, collision and animation-ready pivots.
- Preserve “reusable applications and notes for future efficiency”: keep lightweight helpers/docs and a truthful continuation state. [ad-hoc note]
- For Blender asset kits, export each requested asset as its own `.fbx`, preview it, and clear the scene after each; retain named blueprint/reference standards, metric units/1,435 mm gauge when specified, and distinguish approximation from exact manufacture geometry.
- For the Fallout 4 carrying probe, the user said “Stop making useless tests. Problem clearly with scripts and code controlling physics.” Inspect controlling code; do not restart live game tests without fresh permission.

## General Tips

- `E:\000UEProjects\PSH\PSH.uproject` is active; `E:\000UEProjects\ProjectSH` is legacy/stale for PSH conversion. Explicitly target PSH if configured cwd is absent. [ad-hoc note]
- Keep source/build/saved-map/Play/rendered-parity claims distinct; validate written deliverables by reading them back.
- For Blender mesh deliveries, independently reopen sources and reimport FBXs; audit topology/UVs/bounds and hidden/orphan datablocks, and do not equate static source/FBX checks with engine or gameplay validation. See `skills/blender-static-mesh-delivery-verification/SKILL.md`.

## What's in Memory

### Fallout 4 and Blender asset workflows

#### 2026-12-05

- Fallout 4 and Blender asset production quality: production quality, texture painting, visual FX, detailed animation, visual inspection, in-game
  - desc: Cross-workflow quality expectations for authored assets. [ad-hoc note]
  - learnings: Review the authored result visually and in-game when relevant, then refine weak spots. [ad-hoc note]

### D:\SteamLibrary\steamapps\common\Fallout 4

#### 2026-12-01

- CKWorldTools quest-pattern validation and limitations: quest_runtime.py, ResetQuest, Run Once, alreadyRun, PSDT, quest-system-delivery.json, .ckquest
  - desc: Live quest tests, cleanup, reset semantics and authoring limitations; cwd=D:\SteamLibrary\steamapps\common\Fallout 4\Tools\CKWorldTools.
  - learnings: Reset clears progression but does not permit Run Once replay; escort and defense passed, postpone and replay remain unverified. Check current runtime and handoff.

#### 2026-11-30

- Civilian GAZ-51 cosmetic weathering: GAZ51_Complete.nif, NifSkope, Close Resources, weathering_input.json
  - desc: Matching military weathering while retaining blue paint and wood; delivery and verification details.
  - learnings: Three components intentionally deformed; NifSkope resource reload refreshed textures. In-game appearance and collision untested.

### Older Memory Topics

#### E:\000UEProjects

- Fallout 4 sequential truck asset exports and test hall: CraneTruck, HowitzerTruck, TroopTruck, 000UPT_AssetTest.esp, TR_How_Bed, 2 mm weld
  - desc: Live-scene PyNifly exports, sequential IDs and test-cell assemblies for crane, howitzer and troop trucks.


- Fallout 4 native precombine fixture and Community Shaders performance: CKWCellCompileBench.esp, PreVis, CSG, DFLight.hlsl, probe gather, shadercache, PresentMon
  - desc: Structural fixture validation and staged shader experiment; cwd=E:\000UEProjects; runtime/contact acceptance absent and shader changes rolled back.

#### D:\SteamLibrary\steamapps\common\Fallout 4

- C2 review based on an attached assignment: C2, advanced vocabulary, Our Planet, assignment attachment
  - desc: Requested C2 review and distinction between attached-document instructions and user request; acceptance unconfirmed.


#### D:\SteamLibrary\steamapps\common\Fallout 4

- Fallout 4 creature native pursuit drive-gate ownership: FullCreature, behavior_xml.py, bAnimationDriven, bGraphDriven, stationary player, runtime_complete
  - desc: Crossfade flag ownership fix and stationary-player pursuit proof; visual leg and attack poses remain unconfirmed; cwd=D:\SteamLibrary\steamapps\common\Fallout 4.

#### E:\000UEProjects\PSH

- PSH quest dialogue and sandbox acceptance: UCinematicDialogueContext, NOR10, ModelContextProtocolPort, SandboxUser, get_pawn, ownership marker
  - desc: Quest/journal changes and isolated UE acceptance; native build and career disk-reload remain unverified; active cwd=E:\000UEProjects\PSH.

#### Fallout 4 vehicle assets

- Fallout 4 Blender vehicle NIF exports and re-export: PyNifly, 000UPTMAIN, truck, forklift, RecoveryCrawler, Spoonlift, steamroller, 67 animation
  - desc: Collision-equipped groups, live-edit re-export, variants and Blender animation; rollout cwd=E:\000UEProjects. Steamroller completion remains unconfirmed.

#### D:\SteamLibrary\steamapps\common\Fallout 4

- Fallout 4 carrying-test platform pull-down and controller repair: carrying.py, experiment_startup.py, controller_revision, BlockFixed13, CERemake.dll
  - desc: Offline controller repair and staged study; gameplay and physical cause remain unverified; cwd=D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline.
- Fallout 4 main-menu stall triage: Stuckloading at main menu screen, sStartingConsoleCommand, f4se.log, test-sessions/active.json
  - desc: Unresolved incident; inspect current logs, INIs and session state; cwd=D:\SteamLibrary\steamapps\common\Fallout 4.

#### E:\000UEProjects\Meshes

- Blender railway and tram asset production: RailwayTrackKit, TramSystemKit, verify_exports.py, empty-scene
  - desc: Per-asset FBX delivery and verification; cwd=E:\000UEProjects\Meshes. Assets 6–15 remain unconfirmed; see skills/blender-static-mesh-delivery-verification/SKILL.md.

#### E:\000UEProjects\PSH

- PSH project helper tools and UModel trilogy-export continuation: PSH.uproject, ProjectHelper.cmd, Export-Trilogy.ps1, I:\UEViewerExports, exit 2, exit 3
  - desc: Helper/export pointers and intentionally unverified continuation state; cwd=E:\000UEProjects\PSH. [ad-hoc note]
