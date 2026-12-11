"""LOD registration for exported Safe Haven meshes.

An exported mesh marked LOD1-LOD5 is listed in <game>\\Tools\\CKWorldTools\\lod-assets.json
(model path -> preset). lod_from_plugin.py reads that list together with the plugin's placed
references to build original-geometry object LOD. Presets: LOD1 250 m, LOD2 500 m,
LOD3 1 km, LOD4 2.5 km, LOD5 always drawn.
"""
import json
import os
from pathlib import Path
import tempfile

PRESETS = {1: "250 m", 2: "500 m", 3: "1 km", 4: "2.5 km", 5: "always drawn"}


def model_path(nif):
    """Returns (game folder, 'meshes\\...\\x.nif') for a file inside <game>\\Data\\Meshes."""
    parts = Path(nif).resolve().parts
    lower = [p.lower() for p in parts]
    for i in range(len(parts) - 2, 0, -1):
        if lower[i] == "meshes" and lower[i - 1] == "data":
            return Path(*parts[:i - 1]), "\\".join(["meshes", *lower[i + 1:]])
    raise ValueError("Export into the game's Data\\Meshes folder to use LOD")


def register(nif, preset):
    """Lists the mesh with `preset` (1-5), or removes it with 0. Returns the model path."""
    game, model = model_path(nif)
    path = game / "Tools" / "CKWorldTools" / "lod-assets.json"
    registry = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if preset:
        registry[model] = preset
    elif model not in registry:
        return model
    else:
        del registry[model]
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write beside the registry, then replace it, so a failed write never truncates it.
    fd, temp = tempfile.mkstemp(prefix=".lod-assets-", suffix=".json", dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(dict(sorted(registry.items())), file, indent=2)
        file.write("\n")
    os.replace(temp, path)
    return model
