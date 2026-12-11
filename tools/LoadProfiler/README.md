# LoadProfiler

Stack-sampling profiler for Fallout 4 startup and loads. It needs no admin rights and no symbols. Built 2026-11-26.

- `stacksampler.py`: launches the game (or attaches to it) and samples the busiest threads' stacks with dbghelp.
  It can stop when a log line appears and dump the decrypted exe from memory (`--dump-image`).
  Example: `python -I stacksampler.py --out runs\x --name Fallout4.exe --launch "..\..\f4se_loader.exe" --stop-file "<F4SE logs>\po3_SpellPerkItemDistributorF4.log" --stop-text "MAIN MENU DISTRIBUTION"`
- `symbolize.py PROFILE NAMES TID FROM_MS TO_MS`: splits one thread's time into waiting and running, with leaf symbols and callers.
  It names DLL frames from their exports, and exe frames from `.pdata` plus F4SE 0.7.9 offsets (`f4se_names.tsv`).
- `stacks_for.py`, `timeline_cats.py`: caller chains for one leaf, and per-second activity of one thread.
- `ab_run.ps1 -Label X -ParallelReads N`: one profiled launch to "data ready" with CERemake `parallel_reads=N`.
- `runs\`: the 2026-11-26 runs. A (`parallel_reads=8`): data load 25.9 s. B (0): 14.8 s. A2 (8): 31.7 s.
- `ghidra_scripts\DecompileList.java`: decompiles a list of addresses without full analysis. Ghidra 12.2 needs JDK 25.
- `threads.py PROFILE NAMES START MENU READY`: the busiest threads in each phase, from the F4SE logs' wall-clock marks.
- `owners.py` and `owner_timeline.py`: time on one thread by "owner", meaning the outermost plugin or DLL on the stack, overall and per time slice. Useful for F4SE plugin loads.
- `window_stacks.py`: the most common full stacks in a time window. `func_share.py`: the share of samples with given engine functions, per profile, for A/B comparisons.
- `ini_time.py` and `leaves_under.py`: time in the game's INI reads, and the leaves under one engine function.
- `callers.py RVA...`: direct call sites and vtable slots that point at a function. `rtti.py SLOT_RVA`: the class owning a vtable slot.
- `build_install.ps1`: tests, builds and installs CERemake (needs `ce_env.ps1`). `ab_pair.ps1`: alternates two builds kept in `ab_dlls\old.dll` and `new.dll`, launch by launch.
- `load_run.ps1` and `menu_probe.ps1`: drive the main menu with key presses (scan codes; S/W move, Enter selects). They only press keys while the game window is in front. Never send X in the load menu: it deletes saves.
- `nvapi_time.py`: times NvAPI start-up and a driver-profile load outside the game, read-only.
- `save_plugins.py`: lists saves whose plugins are all active (they load without prompts), read-only.
- `game_run.ps1 -Label X [-PlaySeconds N] [-NoProfile] [-Trace] [-CeProfile] [-Shots] [-Coc cell,...]`: loads the newest save from the main menu, plays N seconds, then teleports to each cell through the console. It then kills the game, backing up and restoring the loaded character's saves.
  - `-CeProfile` turns on CERemake's in-load profiler for that run (`profile_N_*.txt`).
  - `-Trace` turns on `trace_io` for that run.
- `folded_top.py PROFILE [THREADS] [TOP]`: summarizes a CERemake folded-stack profile, with per-thread run/wait, self time and inclusive engine functions.
- `io_sampler.ps1 -Out FILE`: the game's read bytes, read operations and CPU every 100 ms (GetProcessIoCounters), for disk-rate questions.
- `play_phase.py PROFILE NAMES LOADED_HMS LOAD_S PLAY_S`: per-thread run/wait for a `game_run` session's loading screen and play.
- `timeline_filter.py PROFILE NAMES TID FROM TO SUBSTRING`: per-second share of one thread's samples whose stack contains a symbol (for example `D3DCompileFromFile`).

- `menu_coc.py --label X [--cell sanctuaryext] [--runs N] [--ce k=v] [--ini File.ini:Section:k=v] [--file Data/...:Section:k=v] [--shot] [--at S]`: main menu to cell load.
  - Launches through F4SE, answering No to startup prompts with `FalloutAnimationPipeline\dialog_guard.py`.
  - Waits for data ready, types `coc <cell>` into the console, and times until CERemake logs the loading screen closing.
  - Kills the game and removes any save the run wrote. Setting overrides apply to that run only and are restored byte for byte.
  - Results go to `menu_coc\<label>.json` and `menu_coc\results.tsv`.
  - `--dll PATH` runs with another CERemake.dll (relative to this folder) and restores the installed one after.
  - `--stay S` stays S seconds in the cell after CERemake's after-load line before the game is killed.
  - `--off Data/...` (repeatable) moves a game file (a plugin DLL, for example) into `off_hold\` for that run and puts it back afterwards; a file already in `off_hold\` stops the run.
- `mod_switch.py off|on NAME.dll... [--reason TEXT]`, `mod_switch.py list`: turns F4SE plugins off for good by moving their DLLs into `disabled_mods\`, with each file's SHA-256 and the reason in `disabled_mods\manifest.json`; `on` checks the hash and moves it back. Refuses while the game runs. Vortex deploys these files, so its next deployment reports them as removed: disable the mod in Vortex to keep it off, or let Vortex restore the file to turn it back on.
- `res_sampler.py OUT.tsv [--wait-start S]`: logs the game's CPU (cores), working set and private MB, and the NVIDIA GPU's utilisation, memory, power and clock (nvidia-smi) every 0.5 s until the game exits.
- `mem_map.py [--wait-loaded] [--out FILE] [--name EXE]`: read-only map of the game's committed memory by type (private, mapped, image) and size class, the largest allocations, and how much of each is resident. `--wait-loaded` waits for the next after-load line first.
- `ab_res.py CONFIGS NAME [--rounds N] [--stay S]`: interleaved A/B like `menu_ab.sh`, with `res_sampler.py` and `mem_map.py` on every run. Prints per-configuration medians of startup, load, startup CPU-seconds, load CPU and the standing window's CPU, GPU busy/power/clock, VRAM and memory. Rows go to `menu_coc\NAME.tsv`; settings files are hashed before and after, and it reports anything left in `off_hold\`.
  - `fps` is the rendered frame rate in CERemake's 10 s after-load window. The GPU stays 95-99% busy in Sanctuary, so it is the GPU measure. Upscaling's cap divided by the frame-generation multiplier binds (a 60 cap with frame generation is 30 rendered fps), so compare with the user's own cap (144).
  - Each run's `Upscaling.log` is kept in `menu_coc\logs\`; `fg_last` is the last frame-generation multiplier it logged, and `nr_hotkey` says whether DLSS-NR was switched on by a key.
  - 2026-12-08 sets: `ab8.configs` (60 fps cap: base, frame generation off, six plugins off; DLSS-NR was switched on by the harness in these runs, so only startup, load and memory count), `ab6.configs` (user settings: frame generation, graphics settings, Community Shaders features, single plugins off, DLSS-NR files off), `ab7.configs` (Addictol telemetry: plugin timing and memory by DLL), `ab9.configs` (three-round confirmation of the plugins turned off). Results are in `FINDINGS.md`.
  - `menu_coc.py` puts back every `Data\MCM\Settings\*.ini` the game rewrites during a run (Upscaling re-saves its file on each launch) and keeps the game's copy in `menu_coc\rewritten\`.
  - All key presses carry real scan codes. With scan code 0 the game sees key 0, which F4SE Menu Framework matches to unbound hotkeys; that switched Upscaling's DLSS-NR on.
- `startup_order.py RUN_DIR`: per second of a `stacksampler.py` run, samples of renderer/upscaler setup against the data loader's (running and waiting).
- `ghidra_scripts\FastAnalysisOptions.java`: pre-script for a headless Ghidra import of Fallout4.exe. It turns off the six analyzers the function-level work does not need, which brings the analysis down to about 11 minutes.
- `..\rea\out-20261208\`: REA's pseudocode for the 19 hot engine functions of the 2026-12-08 ranking, with the call list that produced it.
- `..\rea\rea.sh` runs the REA CLI with the portable runtimes in `..\runtimes`. `..\rea\rea_mcp.py` drives REA's MCP server, so one Ghidra import serves many queries. On Windows REA cannot open an existing Ghidra project, so each session imports Fallout4.exe again. Set `GHIDRA_HEADLESS_MAXMEM=10G` (REA's Ghidra otherwise gets 2 GB and stalls) and `REA_GHIDRA_DISABLED_ANALYZERS` to the same six analyzers.
- `cache_stats.py [--wait] [--after-load] [--out FILE]`: read-only snapshot of the engine's 64 KB archive read cache in the running game: hits, misses, live/tombstone/empty slots and probe lengths.
- `menu_ab.sh CONFIGS ROUNDS PREFIX`: interleaved A/B, one launch per config per round. Config files are `menu_coc\ab*.configs`, one line per config: label, then `menu_coc.py` options.
- `dll_symbols.py PROFILE DLL [TOP] [THREAD]`: self and inclusive time per function of one DLL in a CERemake folded profile, named from the DLL's PDB (dbghelp).

Stack walks lose the caller after hook trampolines (shown as `?`). Leaf frames are reliable.
