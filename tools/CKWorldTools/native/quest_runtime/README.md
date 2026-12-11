# Quest Workshop runtime bridge

This is a real F4SE DLL plus an independent Papyrus service quest, with a Python
client in `../../quest_runtime.py`. It supports **Fallout 4 1.11.240 / F4SE 0.7.9**
only. Other versions fail closed. No plugin or script has been installed merely
by building this directory.

Current delivery state: bundle-v10 is installed, with receipt
`../../runtime-installs/20261201-161029-ed046f71/receipt.json`. Native reset cleared
quest state in the live v7 escort case, but its subsequent Run Once restart was
refused. Run Once retains its already-run restriction after both bridge and
manual console ResetQuest; this is native reset behavior, not a replay facility.

## Build and installation

From `Tools/CKWorldTools`:

```powershell
& native/quest_runtime/build.ps1
python quest_runtime.py build --out native/quest_runtime/bundle-NEW
python quest_runtime.py install --bundle native/quest_runtime/bundle-NEW
python quest_runtime.py configure --input projects/QuestGraphExamples/NativeWorkflow/blueprint-v4.json
```

The build destination must be new. The build compiles both service scripts with
Bethesda's installed compiler and creates a separate `CKWTQuestRuntime.esp`.
Install requires Creation Kit and Fallout 4 closed, validates every bundle hash,
and uses the existing recoverable file-transaction owner. Its receipt includes
the previous files and the two plugin lists. Other load-order entries retain
their order; an existing service entry is enabled in place. The target quest
ESP is never edited. To stage without enabling, call `install(bundle, enable=False)`.
First installation refuses pre-existing unowned service files. Updates require
every installed service hash to match its previous ownership record. Process,
asset, ownership and plugin-list baselines are rechecked immediately before the
transaction; intervening user changes are refused.

Launch through `f4se_loader.exe`. Start a fresh disposable game. Once a player
has loaded, the service polls every 0.25 seconds. Keep gameplay unpaused while
requesting snapshots. A missing/disabled service reports `service_ready:false`
and requests time out with a structured error. No game produces `game_not_running`.

## Python contract

```python
import quest_runtime
quest_runtime.configure(current_blueprint_path)
quest_runtime.capabilities(timeout=2)
snapshot = quest_runtime.inspect('CKWTNativeWorkflow', timeout=10)
session = quest_runtime.action('CKWTNativeWorkflow', 'begin_test', disposable=True)
token = session['session']
quest_runtime.action('CKWTNativeWorkflow', 'set_stage', stage=10, session=token)
quest_runtime.action('CKWTNativeWorkflow', 'travel_alias', alias=1, session=token)
quest_runtime.action('CKWTNativeWorkflow', 'end_test', session=token)
```

Always check `ok` before consuming a snapshot or session. `inspect` returns a
plain snapshot with `quest`, `generation`, `stage`, `running`, `completed`,
`active`, stage completion flags under `stages`, objective flags under
`objectives`, and alias fill/reference/death/loaded state under `aliases`.
Dictionary index keys are decimal strings. Player data includes caps, level,
Experience AVIF 0x2C9, current location and parent cell. `locations` maps the
blueprint's file-relative location-form decimal IDs to `available` and
`player_inside`; `IsInLocation` includes child locations. Forms are resolved
from plugin-local identity; no current load-order prefix is hardcoded.
`deliveries` maps declared delivery IDs to required quantity, player item count,
and recipient item count. The declared own-plugin recipient reference is used
after a completed quest clears its aliases, preserving transfer observations.
Player and filled aliases also expose `position: {x, y, z}`, `cell`, and
`worldspace` from ordinary Papyrus reference getters. Coordinates are engine
game units; form IDs are unsigned runtime IDs. Interior references can have
`worldspace:null`; unfilled aliases have `position:null`, `cell:null`, and
`worldspace:null`. Check the alias `loaded` flag when interpreting an unloaded
reference's engine-reported coordinates. These additive diagnostics expose no
new actions or arbitrary-form lookup.

Unfilled aliases have `form_id:null` and `dead:null`. Private generated-script
reward flags remain unavailable (`reward_state.paid:null` with reason). Reward
tests compare observed caps/experience and progression. Experience remains null
with a reason if its native ActorValue cannot be resolved. Snapshots are sampled
sequentially by Papyrus, not an atomic freeze of the game; poll eventual invariants.

The original actions are `begin_test`, `end_test`, `set_stage(stage=...)`,
`kill_alias(alias=...)`, `travel_alias(alias=...)`, `activate_alias(alias=...)`,
and `supply_delivery(id=...)`. The latter adds exactly the declared delivery
item/count for test setup; callers cannot supply arbitrary items or quantities.
Installed v10 additionally exposes `reset_quest` (no action arguments) and
`evaluate_alias(alias=...)`. Check the live `actions` capability list first.
All argument sets are exact. Mutations require an explicit disposable test token.
An ordinary F4SE-observed new game records token origin `f4se_new_game`.
Live testing confirmed that main-menu `coc QASmoke` starts the service while
F4SE emits no NewGame event (generation remains zero). That initial console path
can acquire a token only with `disposable:true`, generation exactly zero, and a
nonzero service heartbeat younger than three seconds. The token records origin
`console_bootstrap`. Main-menu requests with no heartbeat and stale heartbeat
requests are refused. Capabilities report `console_bootstrap_eligible` separately
and do not grant freshness or start a session. The explicit `begin_test` request
promotes this state under the same mutex used by F4SE invalidation callbacks;
generation does not change, preserving snapshot provenance.

F4SE's official `Hooks_SaveLoad.cpp` dispatches PreLoadGame before reading a saved
game and PreSaveGame before writing one; the registered serialization revert
callback covers reverts. Each of these monotonically increments generation and
clears freshness and the token, so a later heartbeat cannot requalify the
zero-generation exception. No operation sets generation back to zero in the
loaded DLL. Save, load, revert and new-game events invalidate
the token; it also expires after 30 minutes. This intentionally includes autosaves.
The token is also bound to the exact registered quest specification: reconfiguring
that quest cannot redirect an existing token to different forms or another plugin.
Loaded user saves cannot acquire a write token. Read-only inspection still works.

Stages must appear in the registered blueprint. Reference targets must be owned
by that quest plugin; kills are further restricted to declared nonfriendly
enemies and activation to contacts. Unfilled aliases can still resolve their
declared own-plugin placed reference for pre-kill and post-completion tests. A
filled alias with a different identity is rejected. Player targets are rejected.
Kills also require the target actor's 3D to be loaded. Load the target area first;
otherwise `kill_alias` returns `engine_error` with "Load the target area before
killing this test actor". This prevents the observed unloaded-actor no-op. A kill
acknowledgement still requires a subsequent observed `dead:true` assertion.
Activation requests normal actor activation; it does not select dialogue options
or prove a conversation finished. Action acknowledgements are not gameplay
assertions. No console command, COC string, arbitrary form, Papyrus expression,
memory write, or process execution can be supplied through this bridge.

## Runtime v10 reset and package diagnostics

`reset_quest` is bound to the exact registered quest and current disposable
session. It calls Stop, waits at most 20 intervals of 0.1 seconds for IsStopped,
then calls Reset. Session authority is checked during the wait and immediately
before Reset. Timeout or expired authority prevents the later reset call.
Observe the resulting stage/stopped/objective state independently; accepted:true
alone is not proof of the intended reset state. Reset does not renew the token.

This resets quest progression only. It does not restore inventory, caps/XP,
actor life or position. Full saved-script guard/timer reset additionally needs
rebuilt generated OnReset/OnAliasReset handlers and run-generation guards.
Older installed example bundles v2/v3 and Elise v4 lack those new handlers;
escort v7 includes them. Its live reset observed stage 0, stopped:true, cleared
objective flags, unfilled aliases, and unchanged caps/XP. The subsequent stage-10
restart was refused on the Run Once quest; `escort-reset-v7/report.json` records
an error, not a successful second run. A read-only native audit found Run Once
and already_run=1 after reset; manual console ResetQuest also left it stopped
at stage 0. Replay requires a quest designed as repeatable, and repeatable replay
has not been live verified. No runtime flag or unsupported bypass was applied.
Reports under `../../test-output/quest-system-20261201-live/` include
`runtime-reset-audit/findings.json`,
`runtime-package-audit/reset-run-once-160908.json` and
`escort-console-reset-v7/after.json`. The static audit traces console ResetQuest
and Papyrus Reset to the same native reset body; both retain alreadyRun.

`evaluate_alias` resolves a registered quest-owned actor with the usual alias
identity checks and requests `EvaluatePackage(false)`. It cannot select an
arbitrary actor/package or force the intended package to become current.
The v10 snapshot adds quest `stopped` and alias `current_package`/`current_scene`.
Package/scene values are runtime form IDs, or null when unavailable/unfilled.
Use those observations to check the selected package after reevaluation.

## Transport and threading

The pipe is `\\.\pipe\CKWTQuestRuntime-<game PID>`, message-mode, max 64 KiB.
Its DACL grants only the current Windows logon SID; the kernel rejects remote
clients. The first-instance flag reserves its name. The Python client locates
the exact game executable and verifies the pipe's server PID. Protocol 1 requires
a 32-character request ID echoed in every response. Server request timeouts are
100 ms to 60 s; stale requests cannot write a newer result. The client never
retries a timed-out action automatically. `may_have_executed:true` means an engine
call had already been dispatched when its acknowledgement timed out.
After consuming a reply, the client sends its 32-byte request ID as a transport
ACK. The server waits at most two seconds before disconnecting. This prevents
buffered replies being discarded by `DisconnectNamedPipe`, without an unbounded
flush wait. The ACK is unrelated to whether a quest action achieved its goal.

The pipe worker performs no game engine calls. It hands a tokenized request to
`CKWT_RuntimeService`, which uses ordinary Papyrus native methods on the game's
VM scheduler. Native accessors only exchange bounded values. Immediately before
each engine mutation, the service rechecks request expiry and session authority.
No alias casts its owning quest to a generated `_Q` class.

## Source provenance and checks

Official F4SE source: https://github.com/ianpatt/f4se, pinned commit
`6f6a7caa9aeaebc957a70d934b6ab6b80eb768b2` (runtime 1.11.240).
Official common library: https://github.com/ianpatt/common, pinned commit
`64e233c096735551f6ac9a773726a8a3960e46cd`.
JSON: https://github.com/nlohmann/json, single-header v3.12.0 (MIT notice retained).
F4SE compatibility: https://f4se.silverlock.org/.

The SDK provides registration/value marshalling only; this project introduces
no guessed private offsets. SDK relocation constants remain version-bound.
Vendor trees retain their upstream license/readme files.

Focused client regression command, to run after the overall feature build gate:

```powershell
python -m unittest discover -s tests -p test_quest_runtime.py
```

Compilation/client tests do not establish live F4SE loading, main-menu COC event
delivery, service startup, quest gameplay, or duplicate-reward behavior. Record
those separately with the runtime test runner and actual observed snapshots.

The final disposable game is closed. Selective fixture/logging cleanup preserved
runtime v10 and Elise enablement. The final evidence index under
`../../test-output/quest-system-20261201-final/quest-system-delivery.json` links
the cleanup receipt and `final-installed-hashes.json` (runtime files 6/6 match).
