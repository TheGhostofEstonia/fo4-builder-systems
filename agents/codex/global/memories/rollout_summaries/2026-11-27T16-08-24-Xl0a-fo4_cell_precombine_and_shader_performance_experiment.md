thread_id: 01a21dc3-daac-79a1-a74e-e62f0b696b46
updated_at: 2026-11-27T20:43:51+00:00
rollout_path: C:\Users\taavi\.codex\sessions\2026\11\27\rollout-2026-11-27T18-08-24-01a21dc3-daac-79a1-a74e-e62f0b696b46.jsonl
cwd: \\?\E:\000UEProjects

# Investigated Fallout 4 performance and completed a cautious offline shader optimization experiment

Rollout context: Work took place across a disposable experiment workspace under `C:\Users\taavi\.codex\visualizations\2026\11\27\01a21dc3-daac-79a1-a74e-e62f0b696b46\fallout4-performance`, the FO4 tools installation, and the Community Shaders source tree. The rendered rollout has no direct user messages; preserve conclusions as agent/tool evidence, not user-stated preferences.

## Task 1: Build and structurally validate an isolated 256-reference precombine fixture

Outcome: partial

Key steps:
- Created a new interior plugin, `CKWCellCompileBench.esp`, with 256 repeated static cubes, preserving the existing one-cube fixture. Encoded new records with the actual creation date and pinned source asset hashes.
- The guarded Creation Kit stages exited successfully: precombine 29.8 s, CompressPSG 7.2 s, BuildCDX 22.8 s, and PreVis 32.8 s. Readback confirmed 36 clusters, all 256 reference placements, 3,072 triangles, shared CSG/PSG linkage, and decoded collision geometry and body properties.
- Installed the fixture and diagnostics transactionally for a fresh-process baseline. The probe observed the source references and collision registrations. Its native screenshot was explicitly inconclusive for visual regression.

Failures and how to do differently:
- Existing shared-geometry and final-product validators were deliberately cube-only; the shared metadata’s `combined` field represents repeated instances. A bounded fixture-specific reader/validator was required. Early checks also incorrectly expected byte-identical Havok output and per-cluster CDX shared-stream records; CK reserializes Havok, and the shared source stream has one offset-zero CDX record. Corrected checks compare decoded collision semantics and validate cluster keys separately.
- The baseline player began falling at the arrival position, so neither a safe floor/contact baseline nor the compiled runtime arm was established. Do not describe the fixture as runtime-accepted or a gameplay/performance result.

Reusable knowledge:
- xEdit’s `wbTimeStampToString` decodes FO4’s 16-bit date as day bits 0–4, month bits 5–8, and year bits 9–15 plus 2000. The fixture used this observed encoding for newly authored references; do not backdate existing references.
- Native job acceptance/exit code zero alone is not product acceptance. Require structural readback and a separate runtime test.

References:
- Experiment artifacts: `fallout4-performance/cell-experiment/create_fixture.py`, `cell_geometry.py`, `build_phases.py`, `validate_cell.py`, and `validation.json`.
- Fixture plugin: `CKWCellCompileBench.esp`; worker: `D:\CKWAutoPrevisWorkers\cell-compile-20261127-a`.
- Validation result: `native_products_structurally_verified`, 256 refs, 36 clusters, 3,072 triangles; runtime and collision-contact acceptance remain false.

## Task 2: Prepare and measure a scoped Community Shaders probe-gather optimization

Outcome: partial

Key steps:
- Prepared a staged shader change sharing one ambient/shadow probe gather for a narrowly scoped directional-light family. Original installed files remained untouched after temporary transactions were rolled back.
- Offline correctness evidence: 810 helper boundary cases passed with identical helper outputs; unaffected variants compiled to byte-identical DXBC. The full controlled replay showed four channel values differing by one final-format ULP, with no zero/NaN/Inf classification changes. A controlled alternating replay on the RTX 4060 measured 0.453120 ms versus 0.417792 ms for the isolated draw (7.8%, or 0.035328 ms), with a fixed white shadow mask. This is not a whole-frame or FPS claim.
- QASmoke’s same-process comparison completed: estimated engine FPS 143.696→143.665; aggregate CPU per engine frame 10.352→9.924 ms. Both runs were near the 144 FPS cap, and PresentMon returned no frames, so whole-frame conclusions are limited.
- Sanctuary’s original arm completed, but the first live-reload candidate arm exited before measurement; cause was not established. A fresh static-candidate Sanctuary run then completed with process exit code 0 and a five-second CPU stack sample. Comparing that separate process with the earlier baseline gave estimated engine FPS 112.789→109.231, CPU per engine frame 26.730→26.803 ms, and diagnostic frame average 8.799→9.031 ms. Three within-session windows varied and do not establish a causal regression or benefit. The shader was not retained.
- Rollback verified normal saves unchanged and restored original runtime/configuration files.

Failures and how to do differently:
- The full-shader image replay initially drifted because the screen-space shadow mask changed between replays. Holding that mask fixed enabled a valid offline comparison, but does not prove byte-identical output with the live varying mask.
- A live shader/cache/scene-control cycle crashed/exited once without a matching crash dump, Windows application error, or GPU-reset event. Source review did not establish a defect. The fresh static candidate avoided the reload/second-scene transition and completed; this is a safer measurement path, not proof of a crash fix.
- Never promote a scoped replay speedup to an FPS claim. The final in-game comparisons were not repeated pairs; Sanctuary arms were separate processes, timing was near cap/variable, and PresentMon output was absent. Keep the optimization staged until repeatable, valid measurements support it.
- A diagnostic JSON hash changed after report regeneration; verify proof artifacts against their current contents before rerunning and keep frozen raw evidence separate from derived reports.

Reusable knowledge:
- The installed `communityshaders.shadercache` action `clear` clears memory variants and prewarms; poll `communityshaders.inspect` `kind=shadercache` until `compiling=false`, `failedTasks=0`, and completed equals total. Exclude compilation and warmup from measurements; do not delete the disk cache for this comparison.
- DevBench, fixed camera/scene controls, and a process-scoped stack sampler can collect post-measurement diagnostics. Do not launch or forcibly kill the stack sampler under a timeout; it suspends target threads and has its own safe cleanup.
- For this environment, `timeScale=0` is invalid; the verified scene-control value is `timeScale=10`. Native screenshot captures were returned as inconclusive and should not be treated as visual acceptance.

References:
- Offline proof and review: `fallout4-performance/cpu-gpu-pass/fused-probes-stage/FINAL-REVIEW.txt`, `controlled-timings.json`, `probe-equivalence-results.json`, `numeric-classification.json`, and `packed-differences.json`.
- Runtime runner and analysis: `cpu-gpu-pass/run_shader_pair.py`, `run_static_candidate.py`, `analyze_shader_pair.py`; results in `cpu-gpu-pass/comparison-summary.json` and `cpu-gpu-pass/static-candidate/`.
- Safely scoped stack sampler: `cpu-gpu-pass/stacksampler-safe.py`; use `python -I SCRIPT --pid PID --out FRESH_DIR --seconds 5 --threads 3 --max-depth 32 --min-busy 0.2`.
- Exact staged shader targets: `Data/Shaders/DFLight.hlsl` and `Data/Shaders/FO4/SkylightingConsumer.hlsli`. The rollout ended during interpretation of variable Sanctuary subwindows; no accepted production change resulted.
