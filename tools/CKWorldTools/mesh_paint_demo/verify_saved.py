"""Fresh-process verification of the retained editable demo and baked textures."""
import array
import json
import sys
from pathlib import Path

import bpy
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ck_mesh_paint
ck_mesh_paint.register()
bpy.ops.wm.open_mainfile(filepath=str(ROOT / 'demo/MeshPaintDemo.blend'))
painted = next(o for o in bpy.data.objects if o.type == 'MESH' and o.ckmp.ready)
assert len(painted.ckmp.layers) == 15
assert painted.ckmp.original and painted.ckmp.original.hide_get()
assert painted.ckmp.original.data != painted.data
assert all(ck_mesh_paint.ATTR + str(i) not in painted.ckmp.original.data.attributes for i in range(15))
weights = ck_mesh_paint.mask_arrays(painted)
assert all(abs(sum(c[i] for c in weights) - 1) < 2e-6 for i in range(len(weights[0])))
assert all(max(c) > .025 for c in weights)
verification = json.loads((ROOT / 'verification.json').read_text())
manifest = json.loads(Path(verification['manifest']).read_text())
assert painted.ckmp.last_build == verification['manifest']
image = bpy.data.images.load(str(Path(manifest['build']) / 'Data' / manifest['textures'][0]))
image.colorspace_settings.name = 'sRGB'
pixels = array.array('f', [0]) * (len(image.pixels))
image.pixels.foreach_get(pixels)
red, green = pixels[0::4], pixels[1::4]
assert max(red) - min(red) > .2 and max(green) - min(green) > .2
verification['checks']['saved_source_fresh_process'] = True
verification['checks']['dds_color_variation'] = True
(ROOT / 'verification.json').write_text(json.dumps(verification, indent=2))
print('SAVED_MESH_PAINT_VERIFIED')
