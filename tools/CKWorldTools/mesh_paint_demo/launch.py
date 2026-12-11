"""Launch a fresh Blender instance; no preferences or startup file are changed."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if '--inside-blender' in sys.argv:
    sys.path.insert(0, str(ROOT))
    import bpy
    import ck_mesh_paint
    ck_mesh_paint.register()
    demo = ROOT / 'demo/MeshPaintDemo.blend'
    bpy.ops.wm.open_mainfile(filepath=str(demo))
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.show_region_ui = True
                area.spaces.active.shading.type = 'MATERIAL'
                area.spaces.active.region_3d.view_distance = 14
                area.spaces.active.region_3d.view_location = (0, 0, 0)
    print('CK Mesh Paint is available in the 3D View sidebar.')
else:
    config = json.loads((ROOT.parent.parent / 'FalloutAnimationPipeline/config.json').read_text())
    demo = ROOT / 'demo/MeshPaintDemo.blend'
    if not demo.is_file():
        raise SystemExit('Build the demo first: python mesh_paint_demo/build.py')
    subprocess.Popen([config['blender'], '--factory-startup', '--python', str(Path(__file__).resolve()), '--', '--inside-blender'],
                     cwd=ROOT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
