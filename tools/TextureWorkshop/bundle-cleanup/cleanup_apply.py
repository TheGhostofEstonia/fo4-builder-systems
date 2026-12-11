"""Clean and resave .blend files safely.

  bundles: packed images byte-identical to the bundle's own DDS become relative external references
           (//Data/Textures/...); other packed images are kept. Orphans purged.
  scenes:  recursive orphan purge only.
Both modes also drop Texture Workshop optimiser backups whose mask was deleted (2.13.2 mask_memory).
Each file: copy to <file>.cleanup-bak, save (no .blend1), reopen and verify, then delete the backup;
any failed check restores the original. Run:
  blender -b --factory-startup --python cleanup_apply.py -- <bundles|scenes> targets.json report.json
"""
import bpy, json, sys, shutil, traceback
from pathlib import Path

sys.path.insert(0, str(Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import mask_memory      # data helpers only; the add-on is not registered here

mode, targets, report_path = sys.argv[sys.argv.index('--') + 1:][:3]
targets = json.loads(Path(targets).read_text())
report_path = Path(report_path)
bpy.context.preferences.filepaths.save_version = 0
rows = []


def snapshot():
    # Render Result / Viewer Node are runtime buffers that a reopened file does not bring back.
    used = [im for im in bpy.data.images if im.users and im.type not in {'RENDER_RESULT', 'COMPOSITING'}]
    return {'objects': sorted(o.name for o in bpy.data.objects),
            'verts': sum(len(m.vertices) for m in bpy.data.meshes if m.users),
            'materials': sorted(m.name for m in bpy.data.materials if m.users),
            'images': {im.name: list(im.size) for im in used}}


def bundle_textures(blend):
    tex = [t for t in (blend.parent / 'Data' / 'Textures').rglob('*') if t.suffix.lower() == '.dds' and 'Sources' not in t.parts]
    return {t.name.lower(): t for t in tex}


for path in targets:
    p = Path(path)
    row = {'file': path, 'before_mb': round(p.stat().st_size / 2 ** 20, 2)}
    bak = p.with_name(p.name + '.cleanup-bak')
    try:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        expected = snapshot()
        externalised = []
        if mode == 'bundles':
            disk = bundle_textures(p)
            for im in bpy.data.images:
                if not im.packed_file:
                    continue
                target = disk.get(Path(im.filepath).name.lower())
                if target is None or target.read_bytes() != bytes(im.packed_file.data):
                    continue
                im.filepath = bpy.path.relpath(str(target))
                im.unpack(method='REMOVE')
                externalised.append(im.name)
        removed = bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
        backups = mask_memory.purge_orphan_backups()   # after the purge, so masks of deleted objects are gone
        mid = snapshot()                    # purge only drops unused data: scene content must be unchanged
        if any(mid[k] != expected[k] for k in ('objects', 'verts', 'materials')):
            raise RuntimeError('purge changed scene content')
        expected['images'] = {n: v for n, v in mid['images'].items()}
        if not externalised and not removed and not backups:
            row['status'] = 'unchanged'
            rows.append(row); report_path.write_text(json.dumps(rows, indent=1)); continue
        shutil.copy2(p, bak)
        bpy.ops.wm.save_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        got = snapshot()
        problems = [k for k in ('objects', 'verts', 'materials') if got[k] != expected[k]]
        missing = [n for n in expected['images'] if n not in got['images']]
        for name in externalised:
            im = bpy.data.images.get(name)
            if im is None or im.packed_file is not None or tuple(im.size) == (0, 0) or not im.has_data \
                    or list(im.size) != expected['images'].get(name):
                problems.append('image ' + name)
        if problems or missing:
            shutil.copy2(bak, p)
            row.update(status='restored', problems=problems, missing_images=missing, orphan_backups=backups)
        else:
            row.update(status='cleaned', externalised=len(externalised), purged=removed, orphan_backups=backups,
                       after_mb=round(p.stat().st_size / 2 ** 20, 2))
        bak.unlink()
    except Exception:
        if bak.exists():
            shutil.copy2(bak, p); bak.unlink()
        row.update(status='error', error=traceback.format_exc()[-1500:])
    rows.append(row)
    report_path.write_text(json.dumps(rows, indent=1))
print('CLEANUP_DONE', mode, len(rows))
