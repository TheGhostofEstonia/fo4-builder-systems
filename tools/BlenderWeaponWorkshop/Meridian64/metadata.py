"""Run CK's animation compiler in a private Data tree and stage its namespaced output."""
import configparser
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from behavior_ck import RUNTIME_DLLS
build=here/'build/Data';esp='UPTW_Meridian64.esp'
work=Path(tempfile.mkdtemp(prefix='M64-',dir=game/'Tools/FAPBehaviorSandboxes'))
data=work/'Data';data.mkdir()
for name in ('CreationKit.exe','steam_appid.txt',*RUNTIME_DLLS):
    if (game/name).exists():shutil.copyfile(game/name,work/name)
ini=configparser.ConfigParser(interpolation=None,strict=False);ini.optionxform=str
ini.read(game/'CreationKit.ini')
for k,v in [('bUseMyGamesDirectory','0'),('SLocalMasterPath',str(data)+'\\'),('bAllowMultipleEditors','1')]:ini.set('General',k,v)
with (work/'CreationKit.ini').open('w') as stream:ini.write(stream)
shutil.copyfile(game/'Data/Fallout4.esm',data/'Fallout4.esm')
for arc in (game/'Data').glob('Fallout4 - *.ba2'):
    stock=game/'CERemake/backup'/arc.name
    os.link(stock if stock.is_file() else arc,data/arc.name)
for f in [build/esp,*build.rglob('*.hkx')]:
    target=data/f.relative_to(build);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,target)
print(work,flush=True)
si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW
with (work/'compile.log').open('wb') as log:
    p=subprocess.run([work/'CreationKit.exe','-GenerateAnimInfo:'+esp,'Data','Data','--speed','--stance'],cwd=work,
        stdout=log,stderr=subprocess.STDOUT,startupinfo=si,timeout=240)
base=data/'Meshes/AnimTextData'
files=list(base.rglob('*.txt'))
keys={p.name for p in files if b'meridian64' in p.read_bytes().lower() and p.name[0].isdigit()}
outputs=[p for p in files if p.name in keys or 'meridian64' in p.name.lower() or p.name=='PersistantSubgraphInfoAndOffsetData.txt']
if not outputs:raise RuntimeError('No private CK animation metadata in '+str(work))
for f in outputs:
    target=build/f.relative_to(data);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,target)
inventory=b'\n'.join(f.read_bytes().lower() for f in outputs if f.parent.name=='AnimationFileData')
for clip in build.rglob('*.hkx'):
    assert str(clip.relative_to(build/'Meshes')).lower().encode() in inventory,clip
if p.returncode:raise RuntimeError('CK exited with '+str(p.returncode))
print('Checked',len(outputs),'private metadata files')
