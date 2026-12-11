"""Install the private test fixture and cutter, backing up every affected file."""
import json
import os
from pathlib import Path
import struct
import sys
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from installation import digest, enabled_lists, transact
from game_test.plugin_records import records
build=here/'build/Data'
data=game/'Data'
plugin='UPTW_M7SeamCutter.esp'
hall='UPTW_M7SeamCutter_Hall.esp'
names={'.esp','.seq','.pex','.dll','.bgsm','.dds','.nif'}
files={data/p.relative_to(build):p.read_bytes() for p in build.rglob('*') if p.is_file() and p.suffix.lower() in names}
assert len(files)==54 and all(data/'Scripts'/name in files for name in
    ('M7ThermalController.pex','M7SmelterCue.pex','UPTFXTimedCue.pex'))
for p,raw in files.items():
    if p.suffix.lower()=='.dds':
        assert raw[:4]==b'DDS ' and struct.unpack_from('<I',raw,28)[0]==max(struct.unpack_from('<II',raw,12)).bit_length()
    if p.suffix.lower()=='.bgsm':
        assert raw[:4]==b'BGSM'
assert next(records(build/plugin,{b'WEAP'})).editor_id=='UPTW_M7SeamCutter'
history=here/'installs'
prior={}
for p in sorted(history.glob('*/receipt.json')):
    for f in json.loads(p.read_bytes())['files']:prior[Path(f['path'])]=f['after_sha256']
for p,raw in files.items():
    if p.exists() and p.read_bytes()!=raw and digest(p)!=prior.get(p):
        raise ValueError('Edited outside this installer: '+str(p))
local=Path(os.environ['LOCALAPPDATA'])/'Fallout4'
for p,raw in enabled_lists(local,plugin).items():
    current=p.read_text(encoding='utf-8-sig').splitlines() if p.exists() else []
    lines=raw.decode('utf-8-sig').splitlines()
    prefix='*' if p.name.lower()=='plugins.txt' else ''
    if (prefix+'000UPT_AssetTest.esp').lower() not in [s.lower() for s in lines]:
        raise ValueError('UPTAssetTest is disabled')
    ordered=[s.lower() for s in current]
    required=[(prefix+n).lower() for n in ('000UPT_AssetTest.esp',plugin,hall)]
    if all(s in ordered for s in required) and max(ordered.index(s) for s in required[:2])<ordered.index(required[2]):
        continue
    lines=[line for line in lines if line.lstrip('*').lower()!=hall.lower()]
    files[p]=('\r\n'.join(lines+[prefix+hall])+'\r\n').encode()
changes={p:raw for p,raw in files.items() if not p.exists() or p.read_bytes()!=raw}
if changes:print(transact(changes,history=history,label='M-7 Seam Cutter')['receipt'])
assert all(p.read_bytes()==raw for p,raw in files.items())
