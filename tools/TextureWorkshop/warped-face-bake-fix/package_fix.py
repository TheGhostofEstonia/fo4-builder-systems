"""Keep the installed fix and its rollback sources together."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import shutil

root=Path(__file__).resolve().parent
addons=Path.home()/r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons'
with ZipFile(root/'texture_workshop-2.12.1.zip','w',ZIP_DEFLATED) as archive:
    for path in sorted((addons/'texture_workshop').rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts and path.suffix not in {'.pyc','.pyo'}:
            archive.write(path,path.relative_to(addons))
shutil.copy2(addons/'io_scene_nifly/pyn/bhk_autopack.py',root/'bhk_autopack.fixed.py')
print(root/'texture_workshop-2.12.1.zip')
