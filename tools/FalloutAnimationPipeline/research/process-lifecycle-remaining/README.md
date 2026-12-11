# Launch-owned process lifetimes

## Observed failure

The 2026-11-11 carrying run's session journal
`test-sessions/20261111-205725-b07f1c4c/session.json` recorded launcher/game
PID 172152 exiting with 3221225477 (`0xC0000005`). At inspection, a different
Fallout4.exe PID 178268 was running, created at 21:03:59, with already-exited
parent PID 179028. The original launch was at 20:57:25. The surviving evidence
does not prove an ancestry link between these two games. In particular, this
must not be described as a confirmed legitimate relaunch.

Previously the direct adapter observed only its initial Popen object. The F4SE
adapter selected one same-path game and also tracked only that game. Thus a
process handoff could end monitoring early. The independent profile-restoration
guard correctly refused restoration while another Fallout process existed;
that guard was not the defect and is retained.

## Implemented boundary

`owned_process.py` shares one tracker across direct, F4SE and debugger wrappers.
The root is the process actually launched after preflight has required no
existing game. Every adopted descendant requires an observed Toolhelp parent
chain, an exact resolved executable path for game control, and creation time
between the parent's creation and its exit. Retained process handles preserve
creation/exit identity and prevent terminating a later process that reused a
PID. Intermediate helper handles are query-only. Game control uses only the
retained verified handle.

A two-second empty interval accommodates an observed normal handoff. F4SE gets
a 30-second no-game startup interval; the constructor no longer blocks before
the outer session can monitor and journal startup. A replacement game's PID,
parent and creation identity appear in `session.json`. The final game's exit
code is retained even if an older bootstrap process exits later. An owned
bootstrap still alive prevents restoration.

Stop terminates owned games and the owned root loader, including a proven game
first discovered after Stop. It never terminates unrelated helpers or games.
An unattributed Fallout process holds the profile active with an explicit
manual-close message. Recovery independently refuses every live Fallout
process, even if the monitor was forcibly ended.

The debugger drains/detaches its old connection before following an adopted
game, retains per-process module inventories, tags events by PID and calls
`DebugSetProcessKillOnExit(False)` for its own debugging session. Attachment is
never attempted for an unattributed process. Session cleanup closes retained
handles after successful restoration.

## Explicit limits

Steam or another broker may create a game through IPC without a surviving
observable parent chain. A very short-lived intermediate helper may disappear
between snapshots. These cases remain unattributed and require manual close;
the code does not guess ownership from the executable name, path or launch
time alone. More than 256 observed descendants is a retained-profile error.
The final independent restore guard also covers a late process racing the
last ownership snapshot.

`on_tick` may now receive `pid: null` and states such as `waiting-for-game`,
`waiting-for-handoff` or `waiting-unattributed-game`. Runtime-only observation
must begin only when an owned PID is present and state is `running`.

No game or editor was launched for this change, and the active real test
profile was not recovered or changed by this work. Native checks only read
the test Python process's own identity and enumerate process names. This is
source/fake-lifecycle verification, not a new successful carrying or F4SE
baseline result.

## Verification

- 12 tests in `tests/test_process_lifecycle.py` passed: direct and F4SE
  descendant handoff, observed intermediate helper, creation-time/PID reuse
  rejection, broker refusal, final-child exit status, Stop before and after
  discovery, journal handoff, delayed restoration, hard-kill recovery guard,
  debugger handoff and read-only native identity.
- 21 existing tests in `tests/test_studio.py` passed.
- 5 existing tests in `tests/test_crash_finder.py` passed.

Original `test_session.py`, `f4se_test.py` and `windows_debug.py` were retained
under `backups/pre-codex-remaining-20261111/` before editing. The tracker and
focused lifecycle tests are new files.

## Windows reference basis

- [Microsoft: snapshots of the system](https://learn.microsoft.com/en-us/windows/win32/toolhelp/snapshots-of-the-system)
- [Microsoft: why parent process IDs need creation-time checks](https://devblogs.microsoft.com/oldnewthing/20150403-00/?p=44313)
- [Microsoft: process times](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes)
- [Microsoft: debugger kill-on-exit setting](https://learn.microsoft.com/en-us/windows/win32/api/debugapi/nf-debugapi-debugsetprocesskillonexit)
