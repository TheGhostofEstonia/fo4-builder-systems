"""Copy the live Fallout 4 / Blender systems and agent workflows into this repo.

Run from anywhere:  C:\\Python314\\python.exe -I sync.py
It rebuilds the managed folders (tools/, blender-addons/, er2-train-generator/,
agents/, docs/) and the two root guides from their live locations, copying only
hand-written source and config files. It refuses to finish if a copied file
looks like it holds a credential. Review `git status` before committing.
"""
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FO4 = r"D:\SteamLibrary\steamapps\common\Fallout 4"
TOOLS = os.path.join(FO4, "Tools")
HOME = os.path.expanduser("~")
ADDONS = os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "5.2", "scripts", "addons")

# (live source, path in repo). A source may be a file or a folder.
SOURCES = [
    (os.path.join(FO4, "AGENTS.md"), "AGENTS.md"),
    (os.path.join(FO4, "AI_COLLABORATION.md"), "AI_COLLABORATION.md"),
    (os.path.join(TOOLS, "TUTORIALS.md"), "docs/TUTORIALS.md"),
    (os.path.join(TOOLS, "EXPANSION-CONCEPTS.md"), "docs/EXPANSION-CONCEPTS.md"),
]
for name in ["BlenderAutoCollision", "BlenderEffectWorkshop", "BlenderOvergrowth", "BlenderWeaponWorkshop",
             "CKWorldTools", "DefaultFaceFromSave", "FalloutAnimationPipeline", "FAPTrainDemo", "LoadProfiler",
             "RailwayTrackKitIntegration", "RailwayTrackKitBatchIntegration", "TextureWorkshop", "UPTAssetTest", "rea"]:
    SOURCES.append((os.path.join(TOOLS, name), f"tools/{name}"))
for name in ["fap_animation_studio", "fo4_auto_collision", "fo4_effect_workshop", "fo4_weapon_workshop",
             "texture_workshop", "verdant_wrap"]:
    SOURCES.append((os.path.join(ADDONS, name), f"blender-addons/{name}"))
SOURCES += [
    (r"E:\000UEProjects\Meshes\ER2_PostApocalyptic\Tools", "er2-train-generator"),
    # Anthropic (Claude Code)
    (os.path.join(HOME, ".claude", "CLAUDE.md"), "agents/claude/global/CLAUDE.md"),
    (os.path.join(HOME, ".claude", "RTK.md"), "agents/claude/global/RTK.md"),
    (os.path.join(HOME, ".claude", "settings.json"), "agents/claude/global/settings.json"),
    (os.path.join(HOME, ".claude", "skills"), "agents/claude/global/skills"),
    (os.path.join(FO4, ".claude", "settings.local.json"), "agents/claude/fo4-project/settings.local.json"),
    (os.path.join(HOME, ".claude", "projects", "D--SteamLibrary-steamapps-common-Fallout-4", "memory"),
     "agents/claude/fo4-project/memory"),
    # OpenAI (Codex)
    (os.path.join(HOME, ".codex", "AGENTS.md"), "agents/codex/global/AGENTS.md"),
    (os.path.join(HOME, ".codex", "config.toml"), "agents/codex/global/config.toml"),
    (os.path.join(HOME, ".codex", "hooks.json"), "agents/codex/global/hooks.json"),
    (os.path.join(HOME, ".codex", "keybindings.json"), "agents/codex/global/keybindings.json"),
    (os.path.join(HOME, ".codex", "memories"), "agents/codex/global/memories"),
    (os.path.join(FO4, ".codex", "config.toml"), "agents/codex/fo4-project/config.toml"),
]
MANAGED = ["tools", "blender-addons", "er2-train-generator", "agents", "docs"]

EXTENSIONS = {".py", ".ps1", ".psm1", ".cmd", ".bat", ".sh", ".cpp", ".h", ".hpp", ".c", ".cs", ".psc",
              ".md", ".txt", ".json", ".toml", ".ini", ".yaml", ".yml", ".java", ".js", ".mjs", ".ts",
              ".xml", ".rst", ".cfg", ".html", ".css", ".vcxproj", ".sln", ".props"}
MAX_BYTES = 1_000_000
# Generated output, backups, vendored code and caches: never copied.
SKIP_DIRS = {".git", "__pycache__", "node_modules", "backups", "backup", "build", "dist", "logs", "cache",
             "reference", "test-output", "test-sessions", "install-history", "exports", "acceptance", "runs",
             "diagnostics", "ghidra-projects", "disabled_mods", "bake-jobs", "prof", "prof_blk", ".codegraph",
             ".system", ".venv", "venv", "site-packages", "vendor"}
SKIP_DIR_PREFIXES = ("original", "pre-", "out-", "qa-", "capture-")
SKIP_FILES = {".credentials.json", "auth.json", ".env", "settings.json.bak"}
SECRET = re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{32,}|AKIA[0-9A-Z]{16}"
                    rb"|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}"
                    rb"|\"(?:access|refresh|id)_token\"\s*:\s*\"[^\"]{20,}")


def wanted(path):
    name = os.path.basename(path)
    return (name not in SKIP_FILES and os.path.splitext(name)[1].lower() in EXTENSIONS
            and os.path.getsize(path) <= MAX_BYTES)


def files_of(src):
    if os.path.isfile(src):
        yield src, ""
        return
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(SKIP_DIR_PREFIXES)]
        for f in filenames:
            p = os.path.join(dirpath, f)
            if wanted(p):
                yield p, os.path.relpath(p, src)


def main():
    plan, missing, leaks = [], [], []
    for src, dest in SOURCES:
        if not os.path.exists(src):
            missing.append(src)
            continue
        for path, rel in files_of(src):
            with open(path, "rb") as fh:
                if SECRET.search(fh.read()):
                    leaks.append(path)
            plan.append((path, os.path.join(HERE, dest, rel) if rel else os.path.join(HERE, dest)))
    if leaks:
        sys.exit("Refusing to sync: possible credentials in\n  " + "\n  ".join(leaks))
    for d in MANAGED:
        shutil.rmtree(os.path.join(HERE, d), ignore_errors=True)
    for src, dst in plan:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)  # byte copy: keeps each file's CRLF/LF
    print(f"Copied {len(plan)} files.")
    for m in missing:
        print("Missing source (skipped):", m)


if __name__ == "__main__":
    main()
