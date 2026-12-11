"""Publish only the MoonGarden package and preserve previous files in the install receipt."""
import os
import json
import sys
from pathlib import Path
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from installation import digest, enabled_lists, transact
from game_test.plugin_records import records
staged=here/'stage/Data'
plugin=staged/'MoonGarden.esp'
assert plugin.is_file()
for r in records(plugin,{b'STAT',b'ACTI',b'MSTT'}):
    for k,v in r.subs():
        if k==b'MODL':
            mesh=v.rstrip(b'\0').decode().replace('\\','/')
            if mesh.lower().startswith('moongarden/'):
                assert (staged/'Meshes'/mesh).is_file(),mesh
history=here/'installs'
prior={}
for receipt in sorted(history.glob('*/receipt.json')):
    for row in json.loads(receipt.read_bytes())['files']:
        prior[Path(row['path'])]=row['after_sha256']
files={}
for f in staged.rglob('*'):
    if not f.is_file() or f.suffix.lower() not in {'.esp','.nif','.dds','.bgsm','.bgem','.dll'}:continue
    dest=game/'Data'/f.relative_to(staged)
    data=f.read_bytes()
    if dest.exists() and dest.read_bytes()!=data and digest(dest)!=prior.get(dest):
        raise RuntimeError(f'Another package owns {dest}')
    files[dest]=data
files.update(enabled_lists(Path(os.environ['LOCALAPPDATA'])/'Fallout4',plugin.name,('Fallout4.esm',)))
changes={p:b for p,b in files.items() if not p.exists() or p.read_bytes()!=b}
if changes:print(transact(changes,history=history,label='Moon Garden')['receipt'])
assert all(p.read_bytes()==b for p,b in files.items())
print(len(files)-2,'published game files')

