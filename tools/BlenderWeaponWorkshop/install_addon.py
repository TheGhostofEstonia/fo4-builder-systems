"""Install into the running Blender version's user scripts, preserving its other preferences."""
import os
import sys
from pathlib import Path
import bpy
import addon_utils

project=Path(__file__).resolve().parent
sys.path.insert(0,str(project.parent/'FalloutAnimationPipeline'))
from installation import transact
source=project/'fo4_weapon_workshop'
target=Path(bpy.utils.user_resource('SCRIPTS',path='addons',create=True))/source.name
wanted={target/f.name:f.read_bytes() for f in source.glob('*.py')}
changes={p:b for p,b in wanted.items() if not p.exists() or p.read_bytes()!=b}
if changes:
    receipt=transact(changes,history=project/'addon-install-history',label='Install Fallout 4 Weapon Workshop')
    print('Add-on files:',receipt['receipt'])
if addon_utils.check(source.name)[1]:
    addon_utils.disable(source.name,default_set=False)
    for name in list(sys.modules):
        if name==source.name or name.startswith(source.name+'.'): del sys.modules[name]
bpy.utils.refresh_script_paths()
addon_utils.modules_refresh()
mod=addon_utils.enable(source.name,default_set=True)
if not mod or Path(mod.__file__).resolve().parent!=target or not hasattr(bpy.types.Scene,'fo4_weapon'):
    raise RuntimeError('Installed add-on failed registration')
bpy.ops.wm.save_userpref()
print('Installed and enabled:',target)

