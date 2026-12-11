"""Append the baked object from each cleaned bundle into an empty file (as fo4_ui.load_baked_mesh does)."""
import bpy, json, sys
from pathlib import Path
targets, out = sys.argv[sys.argv.index('--') + 1:][:2]
rows = []
for path in json.loads(Path(targets).read_text()):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = list(src.objects)
    imgs = []
    for o in dst.objects:
        bpy.context.scene.collection.objects.link(o)
        for s in o.material_slots:
            for n in s.material.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image:
                    im = n.image
                    imgs.append({'name': im.name, 'packed': bool(im.packed_file), 'path': bpy.path.abspath(im.filepath),
                                 'size': list(im.size), 'loaded': tuple(im.size) != (0, 0) and im.has_data and len(im.pixels) > 0})
    rows.append({'file': path, 'images': imgs, 'all_loaded': all(i['loaded'] for i in imgs)})
Path(out).write_text(json.dumps(rows, indent=1))
print('APPEND_DONE', all(r['all_loaded'] for r in rows))
