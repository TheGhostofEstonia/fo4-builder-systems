"""Install the private assets and merge the new CK subgraph keys into the existing registry."""
import json
import os
from pathlib import Path
import sys
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from installation import digest,enabled_lists,transact
from creature_metadata import PERSISTENT_INDEX,index_publication
stage=here/'build/Data';live=game/'Data';history=here/'installs'
private={live/p.relative_to(stage):p.read_bytes() for p in stage.rglob('*') if p.is_file() and
    p.suffix.lower() in ('.esp','.nif','.hkx','.bgsm','.dds','.wav','.txt') and 'Sources' not in p.parts
    and p.relative_to(stage).as_posix()!=PERSISTENT_INDEX}
assert any('AnimationFileData' in p.parts for p in private)
prior={}
for p in sorted(history.glob('*/receipt.json')):
    for row in json.loads(p.read_bytes())['files']:prior[Path(row['path'])]=row['after_sha256']
for p,b in private.items():
    if p.exists() and p.read_bytes()!=b and digest(p)!=prior.get(p):
        raise RuntimeError('Conflicting file: '+str(p))
if (stage/PERSISTENT_INDEX).exists():
    index=index_publication(stage,None,here/'build',live)
    private[live/PERSISTENT_INDEX]=Path(index['source']).read_bytes()
mod='UPTW_Meridian64.esp';hall='UPTW_Meridian64_Hall.esp'
for path,raw in enabled_lists(Path(os.environ['LOCALAPPDATA'])/'Fallout4',mod,('000UPT_AssetTest.esp',)).items():
    lines=raw.decode('utf-8-sig').splitlines()
    lines=[x for x in lines if x.lstrip('*').lower()!=hall.lower()]
    lines.append(('*' if path.name.lower()=='plugins.txt' else '')+hall)
    private[path]=('\r\n'.join(lines)+'\r\n').encode()
changes={p:b for p,b in private.items() if not p.exists() or p.read_bytes()!=b}
if changes:print(transact(changes,history=history,label='Meridian 64')['receipt'])
assert all(p.read_bytes()==b for p,b in private.items())
