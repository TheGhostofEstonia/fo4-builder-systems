# PSH helper tools and export continuation pointers

User explicitly requested reusable applications and notes for future efficiency.

- Current inspected project is `E:\000UEProjects\PSH\PSH.uproject` (UE 5.8), not the older environment path `E:\000UEProjects\ProjectSH`.
- Lightweight local helpers: `E:\000UEProjects\PSH\Tools\ProjectHelper\ProjectHelper.cmd`. Three read-only inspection scripts cover export status/free space, Unreal log diagnostics, and project/plugin/source snapshots. Optional JSON report writes only. README, HANDOFF.md and Tests/Test-Helpers.ps1 live alongside them.
- Export helpers are beside UModel at `C:\Users\taavi\Downloads\umodel_win32 (3)`. `Export-Trilogy.ps1` queues ME1/ME2/ME3 to `I:\UEViewerExports`; ME1 reads old completion markers from `D:\UEViewerExports\ME1`. Existing successful ME1 assets remain on D:, not consolidated on I:. The single-game helper still defaults to E:; always pass explicit output.
- Queue advances on a completed pass with failures (exit 2), stops on low space (exit 3) or fatal errors. Completion does not mean every package succeeded. Keep each game's source isolated to prevent cross-game texture-cache collisions.
- At helper validation, queue/export processes were absent and the latest I: launcher log ended at ME1 package 5230 without a final summary. Cause unknown; no restart was performed by this helper task. Refresh status next time, do not assume running or finished.
- Preserve user input requirements (I inventory, Q wheel, J journal, Enter menu advance, X bypass; E sprint may conflict with dialogue). They are requirements, not verified implementation. Separate source/build/runtime evidence.
