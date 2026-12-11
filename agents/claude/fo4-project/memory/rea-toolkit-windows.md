---
name: rea-toolkit-windows
description: "How to run the REA reverse-engineering toolkit (rea-agents 6.10.1) with Ghidra on this Windows machine, and its pitfalls"
metadata:
  type: reference
---

- Portable runtimes (user-approved downloads, 2026-12-08): `Tools/runtimes/node-v24.23.0-win-x64`, `Tools/runtimes/jdk-25.0.5.1+2`; Ghidra 12.2 in `Tools/Ghidra/ghidra_12.2_PUBLIC`; REA in `Tools/rea/node_modules/rea-agents`. CLI wrapper `sh Tools/rea/rea.sh <cmd>`.
- REA on Windows refuses `REA_GHIDRA_PROJECT_PATH` (existing projects need Linux/macOS), so every REA process re-imports Fallout4.exe. Use `Tools/rea/rea_mcp.py CALLS.json OUTDIR` (drives `rea mcp` over stdio) so one import serves many calls (`open_binary`, `batch_decompile`, `procedure_callers`...).
- Set `GHIDRA_HEADLESS_MAXMEM=10G` (default 2G makes the Fallout4.exe import crawl at 1 core) and `REA_GHIDRA_DISABLED_ANALYZERS="Decompiler Parameter ID,Decompiler Switch Analysis,Stack,Create Address Tables,Aggressive Instruction Finder,Embedded Media"`: import then takes about 11 min, ~7 GB RAM. Do not run game measurements while it runs.
- Addresses: `ram:0x140000000 + RVA`. Results: `structuredContent.normalized_result` (batch: `items[].pseudocode`).
- A separate REA MCP server from `D:\PSHAnalysisTools\rea` may be running; it is not ours, leave it alone. REA leaves `%TEMP%\rea-ghidra-*` project folders.
- See [[fo4-runtime-setup]] for what the 2026-12-08 analysis found.
