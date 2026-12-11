# Fallout 4 1.11.240 load-time findings and fixes (2026-11-26)

The evidence comes from four sources: stack-sampled startups (`runs\` and the scratch profiles), A/B launches, REA 6.10.1 with Ghidra 12.2 decompiling the clean `Fallout4.exe` (SHA-256 `fdcef37a…`, base `0x140000000`), and the CERemake source (`C:\Users\taavi\source\ceremake-menu-fix`).
Addresses are RVAs. The fixes are uncommitted changes in that repo, built and installed as `Data\F4SE\Plugins\CERemake.dll`. The previous DLL is in `Backup\pre-claude-loadtimes-20261126`.

## Measured, main menu to "data ready"
| Build / setting | Time |
|---|---|
| Before (`parallel_reads=8`) | 25.9 s, 31.7 s |
| Before (`parallel_reads=0`) | 14.8 s |
| Fixes, cold shader cache (`parallel_reads=0`) | 14.0 s |
| Fixes, warm shader cache (`parallel_reads=0`) | **12.2 s** |
| Fixes with the first read fix (`parallel_reads=8`) | 21.0 s |
| Fixes + INI cache with passes (`parallel_reads=0`) | **10.2 s, 10.3 s** |
| Same, after the game re-enabled 6 plugins (73 active), interleaved A/B | 16.47 s avg |
| …plus the absent-string filter, same A/B | **15.19 s** avg |

Loading the save `Save1_A7B1F2E8…` from the main menu, 79 active plugins (see "Load screens and play"):

| Build | Loading screen | Longest frame in the 10 s after it |
|---|---|---|
| Before this round | 5.42–5.68 s | 3,059 ms (Upscaling compiling shaders) |
| Shader cache for `D3DCompileFromFile` | same | 114–470 ms |
| …plus the form-list removal fix | **4.74–5.17 s** | 114–473 ms |
| …plus read-ahead during loading screens | 4.64–4.90 s | |

Teleport to Sanctuary (`coc sanctuaryext`) after that load: **5.37–5.48 s before read-ahead, 4.64–4.90 s with it.** The small test interior (`coc qasmoke`) takes 1.5 s either way.

From F4SE start to the main menu, two launches each:
- Before the INI cache and the font change: 13.3–16.4 s.
- Cache for absolute paths only: 11.5–16.4 s.
- Cache with relative paths and missing files: 12.9–13.5 s.
- **With passes: 10.1 s and 9.8 s.**

CERemake's own startup timer (plugin load to data ready) went from 22.6–30.2 s to 19.9–20.1 s.

## Fixed
1. **CERemake parallel reads: file-identity storm** (`read.rs`).
   - `queue()` now checks whether a request is already registered before asking for its file identity.
   - `file_id()` makes one `FileIdInfo` query instead of `GetFileInformationByHandle`'s two calls.
   - Non-archive files (for example plugins), which never get registered, are remembered per (handle, file object) for 2 s.
2. **ReadLine fetched one byte per virtual call** (`+16BA170`, new `lines.rs`, `fast_read_line=1`).
   - Lines are taken straight from the buffered stream's window (`+16BA380`), and the stream advances exactly as the byte loop would.
   - Any other stream, or a line crossing the window, goes back to the original routine. About 1.12 M lines per startup; 3,147 fell back.
3. **Duplicate check when linking references** (`+2790CB` inside `+2789A0`, new `refs.rs`, `fast_ref_links=1`).
   - The O(n) walk over extra data `0x37`'s handle list now goes through a stub to a per-list hash set, used during loads only.
   - The native list stays authoritative: changed heads trigger a rescan, and "present" is confirmed by walking the list. 52,518 checks per startup.
   - Before patching, I verified that nothing jumps into the replaced 18 bytes: no relative branches within ±1 MB, and no jump-table entries. Both exits read only callee-saved registers.
4. **Runtime shader compiles** (new `shaders.rs`, `shader_cache=1`).
   - `D3DCompile` is hooked once at the export, and results are kept in `CERemake\shader_cache`.
   - The key covers the compiler build, the source, the preprocessed text when an include handler is used, the source name, macros, entry point, target and both flag words. On a warm start, 9 of 9 shaders came from the cache.
5. **String pool cache** (`strings.rs`): 1,024 slots per thread instead of 64, heap-allocated per thread.
   - The pool holds 1.14 M strings in 65,536 buckets (16-bit CRC). The mean chain is 17.4, so a lookup compares about 9.7 entries when the string exists and 17.4 when it doesn't.

6. **INI reads** (new `ini.rs`, `ini_cache=1`).
   - The executable's `GetPrivateProfileStringA`, `GetPrivateProfileIntA` and `WritePrivateProfileStringA` imports are redirected. Each file is parsed once and re-parsed when its size or write time changes; any write empties the cache.
   - For every loaded plugin, `+C3D540` points the INI setting collection at `Data\<plugin>.ini`. It then runs the loop at `+222CB0` (vtable slot 9), which calls `ReadSetting` (`+17A0A00`) for each of about 2,300 settings, one `GetPrivateProfile*` call per setting. That makes 154,780 calls per startup; only 1 of 67 plugin INIs exists. Through Windows, each call opened the file again: 2.5 s of main-thread time.
   - Rules reproduced from Windows, each checked against the real API:
     - Relative paths with `\` or `/` resolve against the current directory. Bare names go to Windows, which looks in its own folder.
     - Names listed under `IniFileMapping` (win.ini, system.ini…) go to Windows, which answers some sections from the registry for such a file anywhere on disk.
     - The last error is 0 when the key is found and 234 when the value fills the buffer. It is 2 for a missing key, and 2 or 3 for a missing file.
     - Lookup, trimming, quotes, truncation and integer parsing follow Windows too.
   - The tests compare about 41k reads against Windows across absolute paths and relative paths with either separator, plus missing files and folders.
   - **Passes.** Even when served from memory, every read still checked the file's size and write time, about 1 s in all, since checking a missing file in `Data` takes about 7 µs. During one run of the slot-9 loop, wrapped in both INI collection vtables after their slots are verified, each file is checked once. Any INI write starts the checking over. Per startup: 154,780 reads, 71 file checks, 0 calls to Windows.
7. **String pool: skip the futile bucket walk** (new `pool_filter.rs`, `string_absent_filter=1`).
   - Most of the pool's time went to the first lookup of each new string. The bucket search (`+167DAE0`) walked a whole chain of about 17 scattered entries, found nothing, and then the string was inserted.
   - Every entry that carries text is created by the allocator `+167D980`: GetEntry, the wide-string variant `+167E2A0`, and the helpers `+167D6C0`, `+167D730`, `+167E87A` and `+167E96A`. Shallow entries (`+167D7A0`) carry no text and point at an allocated entry (`+167EC00` follows them). Entries are created and linked under their bucket group's write lock (128 locks at `+3421900`, lock = bucket & 0x7F), and searched under its read lock.
   - **How it works:**
     - The allocator hook adds each entry's ASCII-folded text to an insert-only 8 MB Bloom filter before the entry exists.
     - At install, entries that already exist are added, each bucket group read under the pool's own read lock.
     - Only then does the search hook answer "not found" for an ASCII query the filter has never seen.
   - **Exactness:**
     - Exact and ASCII case-insensitive matches both imply equal folded text.
     - Queries with non-ASCII bytes always walk.
     - The filter stays off unless ucrtbase's locale is "C".
   - **Checks:**
     - A verification build checked every skip against the real walk: 1,229,064 skips, 0 wrong.
     - The shipped build checks one skip in 64 and turns itself off on the first disagreement. That is reported in loads.txt as `absent-string filter N walks skipped (C checked, W wrong)`.
   - **Interleaved A/B, three rounds each, 73 active plugins:** menu to data ready went from 16.47 s (15.72–16.88) to **15.19 s** (14.58–15.77), and each filtered launch was faster than the launch next to it. Bucket-search samples fell from 390–427 to 138–161 per launch.
8. **F4SE Menu Framework font atlas:** `EnableChinese = false` in `F4SEMenuFramework.ini`. The atlas went from a large CJK set to 4096×8192, which saves about 1.2 s before the menu.

## Looked at, not changed
- **Record decompression:** FastDecompress already uses libdeflate and zlib-ng, so replacing it gains little.
- **The leveled-list "contains item" recursion** (`+47A870`/`+47F810`) runs at data-ready for a plugin's distribution checks. It's 3–6% on the threads involved, off the critical path.
- **`LookupFormByID`** (`+311B80`) is a hash map behind a read lock, with nothing pathological.
- **Hydra's script-type preload** has no switch.
- **`WriteSettingsToProfile` (`+222C40`)** is one 44 ms burst near the main menu: the game saving its preferences. It goes to Windows.

## Where startup time goes now (run I1, after the INI cache)
Launch to main menu takes about 12.6 s. From the owner of each main-thread sample:

| Time from launch | Owner | Notes |
|---|---|---|
| 1.2–2.5 s | `AcousticOcclusionRD.dll` load | 1.3 s; the plugin has no start-up setting |
| 2.5–4.2 s | other F4SE plugin loads | FastDecompress, FullBodyFirstPerson (0.7 s, heap-heavy), PRKF (0.5 s), MCM, XDI (0.25 s) |
| 4.2–5.5 s | Steam's `tier0_s64.dll` | 1.3 s mostly **waiting** in a SleepEx loop |
| 5.8–10.0 s | Streamline, D3D12 and NVAPI | Signature checks, then the driver profile database (`NvMemMapStoragex`). There is also a process launch at about 7.5 s |
| 10.2–10.8 s | F4SEMenuFramework, then engine waits | |

- **NVAPI itself is fast here.** Run standalone, `NvAPI_Initialize` takes 3 ms and a driver-profile load (`DRS_LoadSettings`) takes 0.18 s. The 4 s comes from how Streamline/NGX and D3D12 start on this hybrid laptop (Radeon 760M + RTX 4060). That belongs to the Upscaling plugin and the driver, so it was left alone.
- **Unreadable stacks.** Stack samples cannot be walked through NVAPI's protected code or through plugins' hook trampolines, which have no unwind data. Time inside them can only be attributed to the outermost module.

From main menu to data ready, the loader thread runs 71% of the time:
- **String pool**, about 14% (1.45 s). See below.
- **FastDecompress**, 11%. It is already libdeflate/zlib-ng.
- **CERemake's own hooks**, 5%.
- **Spinning on locks, about 0.4 s.** The sampler showed this as 19% "sleeping", but the thread was mostly spinning: `Sleep(0)` loops show up as `ZwDelayExecution` and the sampler catches threads at their syscalls. `trace_io=1`, which now records every Sleep by caller and thread, measured the real sleep time. It found 300k `Sleep(0)` and 135 `Sleep(1)` calls in the spin lock at `+10BA280`, the slot-11 virtual of `GameScript::ObjectBindPolicy`. That is the Papyrus object-binding lock, contended with other threads. Restructuring script-VM locking is too risky for 0.4 s.
- **Other spin-lock sites** call `Sleep(0)` ×10,000 and then `Sleep(1)`: `+1659400` (read/write lock), `+1EFB1C0` (waiting for a job) and the string pool's bucket locks. Each costs under 0.3 s.
- **`+1638FF0`** is a background ticker thread doing `Sleep(33)`/`Sleep(1)`. It is not on the loader's path.

## String pool: what a bigger cache can and cannot do
A diagnostic build added shadow caches of several sizes to `strings.rs` for one startup. It saw 4,297,275 lookups of 1,054,096 distinct keys, so no cache can hit more than 75.5%.

| Cache | Would-be hits |
|---|---|
| Per thread, 1,024 slots (shipped) | 52.8% |
| Per thread, 4,096 slots | 64.4% |
| Per thread, 16,384 slots | 70.4% |
| Per thread, 65,536 slots | 72.7% |
| Shared by all threads, 16,384–262,144 slots | 70.0–74.0% |

- **Tried and reverted.** A 16,384-slot build with compact verified slots reached 69.2% in the game, cutting misses from 2.05 M to 1.32 M. Interleaved A/B over three rounds each showed no CPU change: samples in the bucket search were 375–442 on the old build and 349–490 on the new one. Menu to data ready averaged 13.00 s against 12.69 s, within noise, with a Visual Studio Installer download running in the background.
- **Why.** The misses it removes were cheap: repeats the native lookup finds partway down a chain. The cost is the first lookup of each string, about 89% of chain-walk work. That lookup walks a full chain of about 17 scattered entries, sometimes twice, before inserting.
- **Done instead: skip the futile walk** (see Fixed, item 7). Every insertion path allocates through `+167D980`, so hooking the allocator instead of GetEntry covers them all.

## Load screens and play in a running game (2026-11-26 evening)
- **Test save.** `save_plugins.py` lists the saves whose plugins are all active, so they load without the "activate Creations" or missing-content prompt. The newest such save is `Save1_A7B1F2E8…_nethRoguelikeStart` (64 plugins).
- **Session script.** `game_run.ps1` launches the game and presses Enter until F4SE's PreLoadGame appears in `FO4CloudShadows.log` (title screen, then Continue). It then plays for N seconds and kills the game, so no exit save is written.
  - Before launching, it copies the loaded character's saves to `Backup\game-run-saves`. Afterwards it removes any save the session wrote and puts back any it deleted.
  - Options: `-NoProfile` (no sampler), `-Trace` (sets `trace_io=1` for that run only), `-Shots` (screenshots).
- **New metric.** CERemake writes `#N after load: F frames in 10.0 s, longest frame L ms, shader cache H hits / C compiled` for the first 10 s after every loading screen. It catches work that runs after the loading screen has closed.

### Fixed
9. **Upscaling compiles its shaders on the first frame after a save loads** (`shaders.rs`, now also hooking `D3DCompileFromFile`).
   - The Upscaling plugin compiles its six `.hlsl` files with `D3DCompileFromFile` from a render hook (engine `+21AD0D0`). Profiled, the main thread spent 6 s compiling right after the loading screen closed, with no frames shown.
   - CERemake's cache only hooked `D3DCompile`. It now also detours `D3DCompileFromFile` (prologue verified: pushes, then `sub rsp,1A8h`).
   - The key is the file's bytes, the preprocessed text (so included files count), the name, macros, entry point, target and flags, tagged apart from `D3DCompile` keys. Non-ASCII names, unreadable files and failed preprocessing go to the compiler.
   - The test compiles from a file twice (miss, then hit). It then edits the include and the file itself, and both edits miss with new bytecode.
   - **Longest frame after the load: 3,059 ms on the first run (5 compiled), then 439, 192, 175 and 114 ms (8–9 hits, 0 compiled).**
10. **Save loads delete forms with a quadratic search** (new `form_lists.rs`, `fast_form_list_remove=1`).
    - `+2F0380` removes one pointer from a per-type form list (data at +0, u32 size at +10h). It scans from the front one element per loop pass, then shifts the tail with `+16598A0` (a checked memmove).
    - During this save's load, the load task (`+C00AB0` → `+66D8B0` → `+2DF910`) made **43,431 removals comparing 948 million entries**: about 12% of the loading thread.
    - The replacement verifies the whole function's bytes and keeps the same steps: first equal entry, the engine's own move helper, the size update. The search is AVX2 (16 entries per step) with a plain fallback. Tests check first-match results against a plain scan, including duplicates and misses, and the removal steps on a mock list.
    - **Loading screen: 5.42–5.68 s (6 runs, average 5.56) before, 4.74–5.17 s (3 runs) after.**

11. **Exterior loading screens wait on one 64 KB disk read at a time** (`read.rs`: reads ahead during loading screens only, `parallel_reads=8`, cap 512 MB).
    - Teleporting to Sanctuary (`coc sanctuaryext`) read 1.29 GB from disk in about 5 s, mostly at a steady 200–250 MB/s: about 3,200 reads of 64 KB per second, roughly 0.3 ms each (`io_sampler.ps1`). The game opens archives unbuffered and its read thread waits for each 64 KB piece before the next.
    - CPU use stayed around 1.5–2 cores. The loader spent 2.8 s in its task wait (`+17AF820`) and 0.6 s in the job wait (`+C54BA4`); the workers waited on events.
    - `read.rs` already reads whole ranges ahead on worker threads, but it was off (`parallel_reads=0`) because it slowed the startup load. It now starts reads ahead only while a loading screen is up (`read::set_active`). The startup line shows `0 MB read ahead`.
    - The read-ahead cap went from 256 MB to 512 MB. Uncapped, an exterior load read about 375 MB ahead; 256 MB had held it to about 250 MB.
    - **Sanctuary teleport: 5.37–5.48 s (3 runs) before, 4.64–4.90 s (4 runs) after. Startup unchanged (23.1–23.6 s), save load 4.64–4.90 s, small interior 1.52 s.**

### Measured and left alone
- **Exterior loads, ruled out one by one** (all Sanctuary teleports, baseline 5.37–5.48 s):
  - the loader's task-wait sleep at 0 instead of 1 ms: 5.39 and 5.48 s;
  - the workers' 8 ms (`+17B2454`) and 16 ms (`+17C6635`) re-check waits at 1 ms: 5.38 and 5.45 s;
  - HighFPSPhysicsFix `DisableAnimationOnLoadingScreens=false` (about 140 fps on the loading screen instead of 4): 5.50 s;
  - letting Windows cache the unbuffered archive reads (clearing `FILE_FLAG_NO_BUFFERING` on read-only opens): first loads got slower (Sanctuary 6.14 s, save load 5.39–5.65 s). Buffered "overlapped" reads that miss the cache complete synchronously and stall the read thread.

  All experiments were removed.
- **The console opens with `~` sent as a virtual key** (`VK_OEM_3`), not as a scan code. `game_run.ps1 -Coc cell1,cell2` uses that. Scan-code-only keys reach the menus but not the console. If the console does not open, the typed letters act as game controls; the session is never saved.
- **The pathfinding thread's `Sleep(1)` between requests** (`PathManagerServer`, `+1E0E020`, return address `+1E0E215`) slept 2,197 times (4.3 s) during one load. Making it `Sleep(0)` during loads changed nothing (5.68 s and 5.67 s), so the load doesn't wait on it. The experiment was removed.
- **`fPostLoadUpdateTimeMS`** (`[Papyrus]`, 500) is not a fixed wait: at 0 the loading screen took 5.42 s, the same as at 500. The INI was restored.
- **The loader's sleeps** at `+17AFA00` (the task wait CERemake already shortens to 1 ms) and `+C54BA4` (Sleep(0)×10,000, then Sleep(1)) are real waits for job threads: 0.85 s and 0.47 s per load. Each `Sleep(1)` lasts about 1.9 ms.
- **The main thread spins in `PeekMessage`** (`+C33950`, 93% of its samples) during a loading screen while the loader thread works. It costs a core but doesn't hold up the loader.
- **Plugin files are re-read during save loads.** The load reads 147 MB from `Fallout4.esm` in 2,357 reads of 64 KB. `.esm` files are opened buffered with `FILE_FLAG_SEQUENTIAL_SCAN`, so the time depends on what Windows still has cached: 254 ms in one run, 39 ms in another. Textures and archives use unbuffered overlapped reads (about 15 µs per 64 KB).
- **LooksMenu's co-save** is read through F4SE with many small `ReadFile` calls: about 7% of the script-data load, about 0.1 s.
- **Gameplay frames** (standing in the start room): the main thread runs 61% of the time and is mostly waiting on Upscaling's frame sync.
  - About 7% of the main thread is NVIDIA Reflex's sleep spinning on the timer (`sl.reflex` → `nvapi`): deliberate pacing.
  - The game's own code is about 10% of the main thread.
  - The frame is GPU/frame-generation bound there, so engine CPU fixes would not raise the frame rate in that scene.
- **Gameplay frames outdoors** (Sanctuary, 15 s, CERemake's gameplay profiler, `folded_under.py`): the main thread is busy 90% of the time, so here the frame is CPU-bound on render submission.
  - D3D11 and the NVIDIA driver take 26% as self time, under the engine's renderer (`+21F9C90`).
  - Each plugin's own work: Upscaling 15.9% (DLSS evaluation, Streamline, D3D12 interop), Community Shaders 8.6%, NMN_DeformableTerrain 3.5% (it wraps the 19.6% of terrain rendering it hooks), and HighFPSPhysicsFix, FO4CloudShadows and F4SEMenuFramework about 1% together. Their larger inclusive shares are Upscaling's Present underneath their hooks.
  - Nothing is a safe CERemake target. Fewer draw calls (shadow and object distances) or a lighter upscaler mode are graphics choices.
- **No auto-load.** A delay between Enter and the load starting came from my single Enter only passing the title screen. Never press X in the load menu: it deletes saves.

# Main menu to SanctuaryExt (2026-12-08)

Measured with `menu_coc.py`. It launches through F4SE and answers No to startup prompts. It waits for data ready (SPID's `MAIN MENU DISTRIBUTION`) plus 4 s, then types `coc sanctuaryext` into the main-menu console. It times from Enter until CERemake logs the loading screen closing. The game is then killed (no exit save), and any save the run wrote is removed. `menu_ab.sh` interleaves configurations one launch at a time (`menu_coc\ab*.configs`), and every result is in `menu_coc\results.tsv`.

Every launch shows an F4SE prompt for `HHS.dll` (High Heels System 1.9.2, built for 1.11.221: "disabled, incompatible"). It blocks startup until someone clicks No.

## Baseline
| | Command to in-game | Loading screen (CERemake) |
|---|---|---|
| First launch, cold file cache | 6.63 s | 5.98 s |
| Three launches, 17:45 | 5.16, 5.40, 5.34 s (mean **5.30 s**) | 4.47, 4.74, 4.69 s |
| Baselines inside the later A/B rounds | 5.21–5.79 s | 4.46–5.11 s |

- **Before the loading screen.** About 0.7 s passes between Enter and the loading screen opening. Fade settings and HFPF's black-screen option do not change it.
- **Data ready.** Launch to data ready takes 27–31 s. CERemake's startup line went from about 15 s on 2026-11-26 to 24–28.5 s now.
- **Console timing.** A `coc` typed 15 s after launch, before data ready, was ignored.
- **The load itself.** It reads about 1.78 GB, 600 MB of it read ahead, and inflates about 950 MB of textures.

## Where the loading screen goes (CERemake profile, `menu_coc\prof\profile_2_loading_screen.txt`)
- The load runs on two threads:
  - **Loader.** Runs 56% of the time. It waits 1.17 s in the task wait (`+17AFA00`, already shortened to 1 ms) and 0.32 s at `+C54BA4`.
  - **One background worker.** Runs 62% of the time.
  - The other ten hardware threads are nearly idle, and the window thread only pumps messages.
- **On the worker:**
  - Addictol is 31%: libdeflate `deflate_decompress_bmi2` and zlib-ng `inflate_fast_avx512`, already about as fast as decompression gets.
  - LooksMenu (f4ee) is 11%.
  - It spins about 0.27 s on the spin lock `+2DD800` (called from `+337A60`) while the loader holds it.
- `dll_symbols.py` names DLL frames from their PDBs (Addictol and BakaFramework ship theirs).
- **`cached_reads=1` in `CERemake\ce.ini` is not read** by the installed DLL (Codex's 2026-11-27 build from `ceremake-focused-loading`), so the setting does nothing.

## Tried, none faster (interleaved, one launch per config per round)
| Config | Command to in-game, mean | Runs |
|---|---|---|
| baseline (ab1) | 5.66 s | 3 |
| `cached_reads=0` (dead key, so a second baseline) | 5.51 s | 3 |
| `texture_inflate_threads=8` | 5.60 s | 3 |
| Addictol `sAllocator="mimalloc"` | 5.65 s | 3 |
| Addictol `sZlibBackend="hybrid-isa-l"` | 5.68 s | 2 |
| `parallel_reads=16` | 5.78 s | 3 |
| Addictol `bIOCacher=false` | 5.80 s | 3 |
| baseline (ab2) | 5.65 s | 2 |
| `fFadeToBlackFadeSeconds=0.05` + `fLoadGameFadeSecs=0.05` | 5.75 s | 3 |
| `bUseOptimizedTextureLoading=1` | 5.69 s | 3 |
| baseline (ab3) | 5.54 s | 3 |
| HFPF `DisableBlackLoadingScreens=true` | 5.44 s | 3 |

The two identical configurations differ by 0.15 s, which is the noise floor. Every setting was restored byte for byte after each run (hashes in `menu_coc\settings-before-ab*.sha256`).

## Startup leads, not changed (`menu_coc\prof\profile_1_startup.txt`, `io_1_startup.txt`)
1. **The Papyrus bind lock now costs about 3.5 s of the data load** (0.4 s on 2026-11-26).
   - **Where the loader waits.** The loader (`InitGameDataThread` `+C41840` → `+2E8020` → `+2EA560` → `+20E37B0`) waits in the lock at `+10BA280`. It made 1,779 `Sleep(1)` calls (3.1 s) and 375k `Sleep(0)` calls.
   - **Who holds the lock.** The background worker, while it loads Papyrus classes (`+10B8940`/`+10BAA83` → linker `+215E300` → file reads `+10DD3F6` → `+16AF0A1` → `+1681560`).
2. **Under that lock, 2.8 s goes to one hash lookup (`+1682D90`).**
   - **What the lookup is.** The lookup in the engine's 64 KB block read cache: cache object fields at `+1F8` (slots), `+210` (tombstone) and `+218`, with hit and miss counters at `+1B8` and `+1C0`.
   - **Why it is slow.** The table has 16,384 slots with probing `i = (5i+1) & 0x3FFF`. A lookup stops only at an empty slot. Evictions leave tombstones, so once the table fills, every miss probes all 16,384 slots and dereferences each live entry.
   - **The call site.** There is one, `+16845EC`. It re-checks key, archive and refcount on a hit, and a miss queues an async read (`+16834B0` request pool). The insert path has its own inline probe (around `+1684F67`).
   - **Why a fast replacement needs more tracing.** Entries come from a fixed pool and are reused in place, so a shadow-key fast path needs proof that a stale key can only cause a miss. The engine's own lock-free lookup can already miss a block being inserted, which suggests misses are tolerated.
   - In the cell load this lookup is only about 0.2 s.
3. **BakaFramework 5.0.0 spends about 1.35 s inside F4SE's data-ready dispatch.** That dispatch runs on the loader thread (`+C3EF7E` → f4se → `BakaFramework+3A112`).
   - The work is building the cell index for the console `help` command (`ObScript::Help::FORM::CELL::Build`). It decompresses each cell's record.
   - No setting controls it. Its INI knows `bEnableEDIDConflictCheck`, `bEnableLoadingEditorIDs` and `sBetaCommentFileName`. Editor IDs (about 0.35 s) stay on because SPID INIs and other mods look forms up by editor ID.

# Read-cache lookup hints (2026-12-08, installed)

Follows startup lead 2 above. New CERemake module `block_lookup.rs` (`fast_block_lookup=1`), built from `C:\Users\taavi\source\ceremake-focused-loading`.

**What the cache did.** `cache_stats.py` reads the cache's slot table from the running game. At data ready:
- **Lookups.** 7.55 M hits and 14.8 k misses. Startup reads Papyrus scripts in many small pieces, and each piece looks up its 64 KB block.
- **Slots.** 8,192 live entries (the whole pool), 3,211 tombstones and 4,981 empty slots.
- **Probe length.** A hit probed about 148 slots on average (up to 1,853), reading each live entry it passed. The probe starts at `block & 0x3FFF`, so block 0 of every small file shares one chain.

So the cost was in hits. A filter that skips misses (like `string_absent_filter`) would not have helped.

**The change.** The lookup (`+1682D90`) returns a slot: the one holding the key, or for a miss the slot an insert would use. Its only caller (`+16845EC`) reads that slot once and checks the entry again (reference count, key, state, archive).
- The hook remembers each slot where the game's walk found a key, in 32,768 hints indexed by a hash of (file id, block).
- The next lookup of that key reads the hinted slot and returns it if it still holds an entry with that key. That is the walk's answer, because entries stay in their slot until evicted, the insert path finds an existing key before inserting, and slots never become empty again.
- Anything a hint cannot confirm walks as before.
- **Checks.** The whole 183-byte function must match before the hook installs. One hinted lookup in 64 per thread also walks; a second slot holding the same key would turn hints off and be counted.
- **Tests.** A test replays the game's walk with inserts and evictions on a fixed entry pool, 400 k lookups, and checks that every hinted answer equals the walk's.

**Result.** Interleaved, one launch per configuration per round (`menu_coc\ab4.configs`, `menu_coc\ab4-*.json`):

| Configuration | Launch to data ready | CERemake startup | Command to in-game | Runs |
|---|---|---|---|---|
| Old installed DLL (Codex 2026-11-27) | 29.62 s | 26.20 s | 5.51 s | 4 |
| New DLL, `fast_block_lookup=0` | 29.35 s | 25.94 s | 5.48 s | 4 |
| New DLL, `fast_block_lookup=1` | **26.43 s** | **23.34 s** | 5.42 s | 3 |
| Installed, confirmation run | 24.14 s | 21.10 s | 4.93 s | 1 |

- **Startup.** About 2.9 s faster to data ready. Every run with hints on was faster than every run without them.
- **Lookups.** At startup 7.23 M were answered from hints and 16.9 k walked. 114.8 k were checked against the walk, with 0 wrong.
- **The cell load.** It changed within noise: about 1.9 M hinted lookups there, and the lookup was only about 0.2 s of that load.
- The fourth "on" run lost window focus before the console command; its startup line still logged 22.23 s with 0 wrong.

**Files.**
- The old DLL, its PDB and `ce.ini` are backed up in `backups\ceremake-20261127-installed`.
- The new DLL is also in `ab_dlls\block_lookup.dll`.
- `menu_coc.py --dll` runs one launch with another CERemake.dll and restores the installed one afterwards.
- **Build.** `ceremake-focused-loading\plugin\lib\commonlibf4` is empty, so the DLL was linked in `ceremake-menu-fix\plugin` (same plugin source) against focused-loading's `ce_runtime.lib`. Menu-fix's own lib and DLL were put back.
- Nothing is committed: focused-loading still carries Codex's uncommitted `read.rs`/`inflate.rs`.

# Ranked improvements: REA, profiles, A/B (2026-12-08, evening)

Sources: REA 6.10.1 decompiles of the hot engine functions (below), CERemake folded profiles (`menu_coc\prof_blk`), Addictol telemetry (plugin timing and live memory by DLL, `menu_coc\telemetry\ab7-memtel`) and interleaved A/B sets run by `ab_res.py` (`menu_coc\ab8.tsv`, `ab6.tsv`, `ab9.tsv`; `ab7` is the telemetry launch). Every run restored its settings and held-aside files; `ab_res.py` checks both.

**A harness fault found on the way.** `menu_coc.py` tapped Alt with scan code 0 to bring the game window forward. F4SE Menu Framework matched key 0 to Upscaling's unbound DLSS-NR toggle (`Upscaling.ToggleDLSSNR -> NONE (handle 0)`). So in every run, DLSS Neural Rendering switched on just before the console command, and Upscaling saved `bEnabled = 1` (the one time no override protected the file, ab7, it stayed changed; it was put back by hand, byte for byte). Neural Rendering costs about 8.5 ms a frame here: the after-load frame rate was 37-44 fps with it and 70 fps without. Gameplay GPU and CPU numbers taken by these scripts before the fix (the 2026-12-08 profiles and ab8, and possibly the 2026-11-26 `game_run.ps1` play phases) describe that state, not the user's. Startup and load times were not affected: the toggle came after data ready. Fixed: Alt now carries its real scan code in `menu_coc.py`, `game_run.ps1`, `load_run.ps1` and `load_run_types.ps1`, and `menu_coc.py` puts back any `Data\MCM\Settings\*.ini` the game rewrites during a run (Upscaling re-saves its file without the byte-order mark on every launch; copies in `menu_coc\rewritten\`). Playtest scripts elsewhere do the same Alt tap and were not changed: `BlenderWeaponWorkshop\Meridian64\playtest.py`, `test_surfaces.py`, `test_workbench.py` and `CKWorldTools\MoonGarden\capture.py`. A real keyboard never sends key 0, but any program that taps Alt with scan code 0 to take focus can switch Neural Rendering on the same way; binding that hotkey to a real key closes it.

## Baseline (the user's settings: 144 fps cap, DLSS-G frame generation on, DLSS-NR off)
Five baseline launches (`ab6` `ua`/`uc` and `ab9` `base`), medians:
- **Load.** Launch to data ready 26.4 s; `coc sanctuaryext` to in game 5.74 s.
- **GPU.** 72.9 fps in the 10 s after the load (the game's own `Present` calls, so rendered frames; frame generation adds one generated frame per rendered frame while it is engaged). The GPU is 95-99% busy at about 83 W, so the frame rate is the GPU measure.
- **CPU.** 1.64 cores while standing in Sanctuary; about 2.9 cores during the cell load.
- **RAM.** Working set 5.3 GB; private commit 8.4 GB, of which 4.5 GB is resident. About 4 GB of the commit is not resident, most of it in 16-141 MB blocks that are committed but never touched: that costs commit charge (page file), not RAM. VRAM 4.4 GB.
- **Noise.** One launch varies by about ±4% in fps, ±1.5 s in startup and ±0.5 s in the load.

## Ranked list
Percentages are against the baseline above. "One run" rows come from `ab6` (one launch per configuration) and are inside the noise unless they say otherwise.

| # | Change | Kind | Load time | CPU | GPU | RAM | Status |
|---|---|---|---|---|---|---|---|
| 1 | Keep DLSS Neural Rendering off (bind its toggle to a real key) | Upscaling quirk | none | none | avoids **-40% fps** (8.5 ms a frame) when key 0 switches it on | about 160 MB resident while on | harness fixed; the binding is the user's choice |
| 2 | Loading screen waits for messages instead of spinning (`+C3B030`) | engine patch | none (the loader is not held up) | **-1 core during every load**, about -35% of a cell load's CPU | none | none | not done |
| 3 | Community Shaders Dynamic Cubemaps off | setting, costs reflection quality | none | none | **+8% fps** against the same set without it (80.2 vs 74.4, three rounds each; +11% in its one `ab6` run), about -7% GPU time a frame | VRAM -150 MB (-3%) | not changed |
| 4 | Seven plugins with a cost and no dependants off (list below) | plugins | startup **-1.7 s (-7%)**, and no prompt to click; cell load -0.1 s (noise) | startup -2.2 core-s (-6%); gameplay -0.05 cores (-3%, noise) | +2% fps (noise) | within noise: commit -20 to -50 MB, VRAM -60 MB | **applied** |
| 5 | Anatomy physics (`cbp.dll`) off | plugin with dependants | startup -0.26 s (-1%) | 1.8% of gameplay CPU (profile) | +6% fps (one run) | VRAM -280 MB (-6%), commit -430 MB (-5%) (one run) | kept: the Overture/Rapport/AAF body stack uses it |
| 6 | BakaFramework builds its console `help` cell index lazily | third-party fix | startup **-1.5 s (-6%)** | -1.5 core-s at startup | none | none | needs the author, or a hook |
| 7 | String-pool compare without CRT `_stricmp` (`+167DAE0`) | engine patch | startup -0.6 to -0.9 s (-2 to -3%) | about -1.5% of gameplay CPU (half of its 3.1%) | none | none | not done |
| 8 | Community Shaders Screen-Space Shadows off; Skylighting off | settings, cost shadow/ambient quality | none | none | +3% and +2% fps (one run each, noise) | Skylighting: commit -190 MB (one run) | not changed |
| 9 | Table-driven CRC-32 (`+12936A0`) | engine patch | cell load -0.15 s (-2.5%) | same | none | none | not done |
| 10 | Papyrus bind lock wakes on release (`+10BA280`) | engine patch | startup -0.3 to -0.6 s (-1 to -2%) | fewer `Sleep(0)` spins | none | none | not done |
| 11 | Frame generation off | setting, halves presented frames | startup CPU -1.5 core-s, time unchanged | none | rendered fps unchanged within noise | VRAM -180 to -260 MB, commit -320 to -370 MB | not changed: it doubles the frames shown |
| 12 | F4SE Menu Framework holds 166 MB of live allocations (Addictol telemetry) | lead | | | | up to 166 MB | framework kept (Upscaling's menu and hotkeys use it) |

**Looked at, no gain:**
- **Removing the DLSS-NR files.** While Neural Rendering stays off, `nvngx_dlssnr.dll` is never resident. Removing it frees 158 MB of file-backed image commit and no RAM. Upscaling copes without the files, but they stay.
- **Graphics settings.** Shadow map 2048 with 10,000-unit shadow distances was slower in its one run (63.8 fps), and SAO off made no difference. Volumetric lighting off, screen-space reflections off and depth of field off each crashed the game as the cell load started (one try each, no crash log, no Windows error event). They need a look before anyone uses them.
- **Plugins with dependants or content.** RobCo_Patcher costs 0.46 s at data ready but applies the installed patches (ITO armour, `wrsw`, Nuka Ride). XDI (0.24 s) and Silhouette (0.14 s) carry dialogue and body-shape mods. LooksMenu (f4ee) is 11% of the load worker but keeps characters' looks.
- **Streamline/NGX device setup.** It costs 4-5 s on the main thread before the data load starts. Frame generation off does not change it, and only removing the upscaler would.
- **The form-initialisation drain (`TESInitJL`, 2.8 s) and the load-progress wait.** Both wait for real work.

Per-plugin startup cost, from Addictol's plugin timing (one launch, `menu_coc\telemetry\ab7-memtel`): BakaFramework 1.55 s (data ready), FullBodyFirstPerson 1.01 s (load), RobCo_Patcher 0.46 s, PRKF 0.35 s, cbp 0.26 s, XDI 0.24 s, Silhouette 0.14 s, FO4CloudShadows 0.12 s, Hydra 0.12 s, MCM 0.10 s. Every other plugin is under 0.08 s, and all F4SE callbacks together take 4.8 s.

## Turned off (2026-12-08, at the user's request: "disable all mods that do not have a net positive impact on performance")
Only F4SE plugin DLLs with a measured cost were turned off. Kept: frameworks other mods use (F4SE Menu Framework, BakaFramework, MCM, XDI, Hydra, LooksMenu, AAF, LL_FourPlay), anything that applies content (RobCo_Patcher, Silhouette, Commonwealth Ballistics), the user's own plugins, the performance plugins (CERemake, Addictol, High FPS Physics Fix, Community Shaders, Upscaling), SPID (the harness reads its log) and every .esp/.esm (turning those off breaks saves).

| Plugin | Why |
|---|---|
| HHS.dll | F4SE refuses it on every launch (built for 1.11.221) and shows a prompt that blocks startup until someone clicks No. It never loaded, so nothing is lost |
| PRKF.dll | 0.35 s at plugin load. Its only rule file (`Data\PRKF\SampleIni.ini`) is empty, so it did nothing |
| FullBodyFirstPerson.dll | 1.01 s at plugin load on the main thread. Loses the visible body in first person |
| FO4CloudShadows.dll | 0.12 s at startup, 0.6% of gameplay CPU (profile). Loses cloud shadows |
| NMN_DeformableTerrain.dll | 0.9% of gameplay CPU (profile). Loses footprint deformation |
| AcousticOcclusionRD.dll | Maps three more 252 MB views of `f4rd-runtime.bin` (mostly not resident). Loses sound occlusion. Commonwealth Ballistics, which shares that runtime, still loads |
| FallrimPriority.dll | Changes the process priority (`priority=3`) and keeps the game off CPU 0. No measured gain on any of startup, load, CPU or fps (one run each) |

Together, three rounds each against the baseline (`menu_coc\ab9.tsv`): launch to data ready 26.38 -> 24.66 s (-1.72 s, -7%), startup CPU 38.5 -> 36.3 core-s, cell load 5.74 -> 5.65 s, after-load 72.9 -> 74.4 fps, gameplay CPU 1.64 -> 1.59 cores, private commit and VRAM within 60 MB. The memory savings the six-plugin set showed in `ab8` (commit -415 MB, VRAM -344 MB) came from `cbp.dll`, which stays. A launch in the installed state afterwards (`menu_coc\applied-check-20261208.json`) showed no prompt, data ready at 25.0 s, the load in 6.06 s and 74.3 fps.

**Undo.** `mod_switch.py` moved the DLLs into `Tools\LoadProfiler\disabled_mods\`, with each file's SHA-256 and the reason in `manifest.json`. `python -I Tools\LoadProfiler\mod_switch.py on NAME.dll` checks the hash and moves a file back; `mod_switch.py list` shows what is off. Vortex deployed these files, so its next deployment reports them as removed: disable those mods in Vortex to keep them off, or let Vortex restore the files to turn them back on.

## What REA's decompiler showed
REA ran as an MCP server (`Tools\rea\rea_mcp.py`) so one import served every query: `batch_decompile` of 19 hot functions, plus `procedure_callers`/`procedure_callees`. On Windows REA cannot reuse an existing Ghidra project, so it imports Fallout4.exe itself (about 11 minutes with `REA_GHIDRA_DISABLED_ANALYZERS` set to the six slow analyzers and `GHIDRA_HEADLESS_MAXMEM=10G`; with REA's default 2 GB heap the import stalls). Pseudocode is in `Tools\rea\out-20261208\pseudo` (with the call list); the conclusions:

| Address | What it is | Cost measured | Improvement it allows |
|---|---|---|---|
| `+C3B030` | Loading-screen loop: queues the load job, then calls `PeekMessageA` in a loop with no wait until the job is done | One full core for every loading screen (about 35% of the CPU a cell load uses) | Wait for messages with a 1 ms timeout (`MsgWaitForMultipleObjectsEx`) between checks. CPU only: the loader is not held up (2026-11-26 tests) |
| `+12936A0` | CRC-32 (polynomial `0xEDB88320`), computed one bit at a time with branches, no table | 6.4-7.8% of the loader's running samples in two cell-load profiles (0.16-0.22 s) | Table-driven or PCLMUL CRC with identical results (`state' = ~crc32(~state)`), about 5-20x faster |
| `+167DAE0` | String-pool bucket search: 65,536 buckets (`hash & 0xFFFF`) for about 1 M strings, no stored hash, CRT `_stricmp` on every chain entry | 1.1 core-s at startup on the loader (plus 0.7 s in `+167DD20` and CERemake's string hooks); 3.1% of gameplay CPU | Inline ASCII case-folding compare with a first-character reject (the game runs in the C locale); the walk is the cost, about 17 entries per chain |
| `+10BA280` | Papyrus object-bind lock: recursive spin lock, 10,000 x `Sleep(0)` then `Sleep(1)` polling (about 1.9 ms per wake) | 1.1 s of `Sleep(1)` on the startup loader | Wake-on-release (`WaitOnAddress`) instead of polling. Only the wake latency is saved; the holder (Papyrus class loading) still has to finish |
| `+2ECB50` -> `+16891C0` | Data handler's form initialisation: about 160 `InitsJob` jobs on job list `TESInitJL`, drained by a `SwitchToThread` loop (a zero-length delay on this Windows build) | 2.8 s of the startup loader (1.7 s waiting for the jobs) | Real dependency on the job threads; only faster jobs help |
| `+17AF820` | Load-progress task wait, `Sleep(1)` per pass (CERemake already shortens its `Sleep(50)`) | 2.3 s of main-thread sleep per cell load | None: it waits for real work (2026-11-26 tests) |
| `+140BFA0`/`+140BBC0` | String-keyed hash map, x31 hash, linear probing, hash checked before the compare | 1.3% of a cell load | Nothing pathological |
| `+22A3990`, `+1820BF0`, `+21F9C90` | Renderer submission | 3.5%, 2.3% and the D3D11 caller of the driver's 29% in gameplay | Fewer draw calls is a graphics-settings question |
