"""2.13.2: guide notes, package zip, delivery report (version already bumped before the tests ran)."""
import ast, json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
ADDON = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'


def edit(path, old, new, marker):
    text = path.read_bytes().decode('utf-8')
    if marker in text:
        return
    nl = '\r\n' if '\r\n' in text else '\n'
    old, new = old.replace('\n', nl), new.replace('\n', nl)
    assert old in text, (path.name, old[:60])
    path.write_bytes(text.replace(old, new, 1).encode('utf-8'))


assert b"(2, 13, 2)" in (ADDON / '__init__.py').read_bytes()
edit(ADDON / 'USER_GUIDE.txt', 'TEXTURE WORKSHOP 2.13.1 | Blender 5.x\n\n',
     'TEXTURE WORKSHOP 2.13.2 | Blender 5.x\n\n'
     '2.13.2: Mask backups no longer outlive their masks. Deleting a painted object used to leave\n'
     'its optimizer backups in the file for good (one troop-truck scene carried 28 of them); saving\n'
     'now drops every backup that no remaining mask points to.\n\n', '2.13.2:')
edit(ADDON / 'MASK_MEMORY_GUIDE.txt', 'Delete mask backups frees that file space; later restores are then resampled.\n',
     'Delete mask backups frees that file space; later restores are then resampled.\n'
     'Backups of masks that no longer exist (object or material deleted) are dropped when the file\n'
     'is saved; backups still named by a mask are always kept.\n', 'are dropped when the file')

files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
archive = ROOT / 'texture_workshop-2.13.2.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as z:
    for path in files:
        z.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as z:
    assert z.testzip() is None
    for path in files:
        assert z.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()
orig = ROOT / 'original-2.13.1'
changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (orig / p.relative_to(ADDON)).is_file() or (orig / p.relative_to(ADDON)).read_bytes() != p.read_bytes())
tests = json.loads((ROOT / 'test_orphan_backups.json').read_text())
regress = json.loads((ROOT.parent / 'texture-performance' / 'test_mask_memory.json').read_text())
cleanup = json.loads((ROOT / 'report_scenes.json').read_text()) + json.loads((ROOT / 'report_scenes_redo.json').read_text())
cleaned = [r for r in cleanup if r['status'] == 'cleaned']
(ROOT / 'delivery-verification.json').write_text(json.dumps({
    'version': '2.13.2', 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
    'orphan_backup_tests': f"{sum(t['pass'] for t in tests)}/{len(tests)}",
    'mask_memory_regression': f"{sum(t['pass'] for t in regress)}/{len(regress)}",
    'scene_cleanup': {'files_scanned': len({r['file'] for r in cleanup}),
                      'cleaned': [{'file': r['file'], 'orphan_backups': r['orphan_backups'], 'mb': [r['before_mb'], r['after_mb']]}
                                  for r in cleaned],
                      'left_untouched_with_error': [r['file'] for r in cleanup if r['status'] == 'error']},
    'backup': str(orig)}, indent=2))
print(json.dumps({'archive': str(archive), 'changed': changed, 'cleaned': len(cleaned)}, indent=1))
