# FO4 Builder Systems

The owner's Fallout 4 Creation Kit and Blender systems, plus the agent workflows (Anthropic Claude Code and OpenAI Codex) used to build them. Agents working from this repo start with [AGENTS.md](AGENTS.md) and [AI_COLLABORATION.md](AI_COLLABORATION.md).

This repo is a **source snapshot**. The live copies stay where they run on the owner's Windows PC; `sync.py` copies them in.

## Layout

| Folder | What it holds | Live location |
|---|---|---|
| `tools/` | Pipelines and tool sources: FalloutAnimationPipeline, CKWorldTools (incl. native CKPE bridge), TextureWorkshop work folders, Blender workshops, LoadProfiler, Railway Track Kit, REA helper | `D:\SteamLibrary\steamapps\common\Fallout 4\Tools\` |
| `blender-addons/` | Installed Blender 5.2 add-ons written for these projects | `%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\` |
| `er2-train-generator/` | ER2 train generator; `build_er2.py` is the source of truth | `E:\000UEProjects\Meshes\ER2_PostApocalyptic\Tools\` |
| `docs/` | Tutorials and expansion concepts | `Tools\TUTORIALS.md`, `Tools\EXPANSION-CONCEPTS.md` |
| `agents/claude/` | Claude Code: global `CLAUDE.md`, `RTK.md`, `settings.json`, skills; FO4 project permissions and memory | `~\.claude\`, `Fallout 4\.claude\` |
| `agents/codex/` | Codex: global `AGENTS.md`, `config.toml`, hooks, memories and memory skills; FO4 project config | `~\.codex\`, `Fallout 4\.codex\` |

## What is deliberately left out

- Bethesda game files and tools (Fallout4.exe, Creation Kit, Archive2, Elric, LipGen, Material Editor, the game Data folder, vanilla script sources) and mod archives.
- Saves, credentials (`auth.json`, `.credentials.json`), session history and agent databases.
- Generated output, logs, backups and pre-edit copies (`test-output`, `runs`, `backups`, `original-*`, `pre-*`, …), binaries, images, `.blend` and `.nif` files, and any file over 1 MB.
- Vendored upstream code. CKWorldTools' native build expects these checkouts:
  - `Tools/CKWorldTools/native/vendor/ckpe` — https://github.com/Perchik71/Creation-Kit-Platform-Extended @ `39b2f2d688904e11592614dcf236f1042b515041`
  - `Tools/CKWorldTools/native/quest_runtime/vendor/common` — https://github.com/ianpatt/common @ `64e233c096735551f6ac9a773726a8a3960e46cd`
  - `Tools/CKWorldTools/native/quest_runtime/vendor/f4se` — https://github.com/ianpatt/f4se @ `6f6a7caa9aeaebc957a70d934b6ab6b80eb768b2`
  - `vendor/minhook` (MinHook) and `quest_runtime/vendor/json.hpp` (nlohmann/json).
- The PyNifly reference copy (`BlenderAutoCollision/reference/pynifly-29.1.0`) and Python virtualenvs.
- Projects with their own repos, such as CREATION-ENGINE-REMAKE (https://github.com/TheGhostofEstonia/CREATION-ENGINE-REMAKE).

Because binaries are left out, tools here can be read, reviewed and unit-tested, but Creation Kit, in-game and texture-asset checks still run on the Windows PC.

## Updating the snapshot

On the Windows PC:

```powershell
C:\Python314\python.exe -I C:\Users\taavi\source\fo4-builder-systems\sync.py
```

Then review `git status` and commit. The script rebuilds `tools/`, `blender-addons/`, `er2-train-generator/`, `agents/` and `docs/` from the live locations, copies bytes as-is (line endings preserved), and stops without copying anything if a file looks like it holds a token or private key.

Changes made here (for example by a cloud agent) do not flow back automatically: apply them to the live copy on the PC, following the backup convention in the agent memory notes, then re-sync.
