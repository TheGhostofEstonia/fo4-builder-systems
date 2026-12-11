"""Read-only audit: for each .blend in targets.json, measure packed data and what a cleanup would remove.

Run: blender -b --factory-startup --python cleanup_audit.py -- targets.json audit.json
Never saves. For bundle files it checks every packed image against the DDS of the same name in the bundle.
"""
import bpy, json, sys, hashlib
from pathlib import Path

args = sys.argv[sys.argv.index('--') + 1:]
targets = json.loads(Path(args[0]).read_text())
out_path = Path(args[1])
rows = []


def packed_bytes(images):
    return sum(len(im.packed_file.data) if im.packed_file else 0 for im in images)


for path in targets:
    row = {'file': path}
    try:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        p = Path(path)
        imgs = list(bpy.data.images)
        row['images'] = len(imgs)
        row['packed_mb'] = round(packed_bytes(imgs) / 2 ** 20, 2)
        row['objects'] = len(bpy.data.objects)
        if p.name == 'baked_mesh.blend':
            tex = list((p.parent / 'Data' / 'Textures').rglob('*.DDS')) + list((p.parent / 'Data' / 'Textures').rglob('*.dds'))
            by_name = {t.name.lower(): t for t in tex if 'Sources' not in t.parts}
            matches = []
            for im in imgs:
                if not im.packed_file:
                    continue
                name = Path(im.filepath).name.lower() or im.name.lower().removeprefix('tw | ')
                disk = by_name.get(name)
                same = bool(disk and disk.read_bytes() == bytes(im.packed_file.data))
                matches.append({'image': im.name, 'filepath': im.filepath, 'disk': str(disk) if disk else None,
                                'identical': same, 'mb': round(len(im.packed_file.data) / 2 ** 20, 2)})
            row['packed_images'] = matches
        before = {k: len(getattr(bpy.data, k)) for k in ('materials', 'images', 'node_groups', 'meshes', 'objects')}
        bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
        after = {k: len(getattr(bpy.data, k)) for k in before}
        row['purge_removes'] = {k: before[k] - after[k] for k in before if before[k] != after[k]}
        row['packed_mb_after_purge'] = round(packed_bytes(bpy.data.images) / 2 ** 20, 2)
        row['size_mb'] = round(p.stat().st_size / 2 ** 20, 2)
    except Exception as error:
        row['error'] = repr(error)
    rows.append(row)
    out_path.write_text(json.dumps(rows, indent=1))
print('AUDIT_DONE', len(rows))
