"""Hand a checked, committed NIF to the owning native-build queue.

The selected project owns placement scope. This module never invents a CELL from
a filename, edits a plugin, or performs a native build on Blender's UI thread.
"""
import importlib
import json
from pathlib import Path
import sys


def _backend(project):
    if project.stat().st_size > 1024 * 1024:
        raise ValueError('Native build project is too large')
    recipe = json.loads(project.read_text(encoding='utf-8-sig'))
    if not isinstance(recipe, dict) or recipe.get('schema') != 1 or recipe.get('kind') != 'native_previs_export':
        raise ValueError('Choose a native_previs_export project recipe')
    game_value = recipe.get('game')
    if not isinstance(game_value, str) or not Path(game_value).is_absolute():
        raise ValueError('Native build project needs its absolute Fallout 4 game folder')
    # Installed alongside trusted add-on code by the guarded installer. A
    # project is data: it cannot choose which Python package this process runs.
    owner_file = Path(__file__).with_name('native_build_owner.json')
    owner = json.loads(owner_file.read_text(encoding='utf-8-sig'))
    if (not isinstance(owner,dict) or set(owner) != {'schema','game'} or owner['schema'] != 1
            or not isinstance(owner['game'],str) or not Path(owner['game']).is_absolute()):
        raise ValueError('Native build owner must be bound by the add-on installer')
    game = Path(owner['game']).resolve()
    if Path(game_value).resolve() != game:
        raise ValueError('Project game does not match the installed native build owner')
    tools = game/'Tools/CKWorldTools'
    package_file = tools/'lighting_lab/__init__.py'
    queue_file = tools/'lighting_lab/build_native_queue.py'
    if not (game/'Fallout4.exe').is_file() or not package_file.is_file() or not queue_file.is_file():
        raise ValueError('Native build queue is not installed for this project game')
    # A second game installation must not inherit another one's cached package.
    loaded = sys.modules.get('lighting_lab')
    if loaded is not None and Path(getattr(loaded, '__file__', '')).resolve() != package_file.resolve():
        raise ValueError('Another game owns the loaded native build package; restart Blender')
    tools_path = str(tools)
    if tools_path not in sys.path:
        sys.path.insert(0, tools_path)
    importlib.invalidate_caches()
    package = importlib.import_module('lighting_lab')
    if Path(package.__file__).resolve() != package_file.resolve() or Path(package.GAME).resolve() != game:
        raise ValueError('Native build package belongs to another game')
    backend = importlib.import_module('lighting_lab.build_native_queue')
    if Path(backend.__file__).resolve() != queue_file.resolve():
        raise ValueError('Native build queue belongs to another game')
    # The queue owns only stateless validation and file jobs. Refresh that owner
    # so an open Blender session cannot silently keep an older queue contract.
    return importlib.reload(backend)


def notify(project_path, nif_path):
    """Queue after successful export, returning an explicit placement/build state."""
    if not project_path:
        return {'state':'pending', 'job':None, 'status':None,
            'message':'Precombine/PreVis pending: assign a placed-mesh build project.'}
    project = Path(project_path).resolve()
    nif = Path(nif_path).resolve()
    if not project.is_file():
        raise ValueError('Native build project does not exist')
    if nif.suffix.lower() != '.nif' or not nif.is_file():
        raise ValueError('Native build handoff requires the successfully exported NIF')
    result = _backend(project).enqueue(project, nif)
    if not isinstance(result, dict) or result.get('state') not in {'queued','reused','unplaced','pending','error'} or not isinstance(result.get('message'), str):
        raise ValueError('Native build queue returned an invalid status')
    return result
