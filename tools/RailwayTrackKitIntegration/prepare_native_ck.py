"""Prepare a native, isolated CK comparison without local injection DLLs."""
from pathlib import Path
import sys,shutil,os,configparser,struct,json
H=Path(__file__).resolve().parent;G=H.parents[1];W=G/'Tools/RTKCKTest';D=W/'Data'
sys.path.insert(0,str(G/'Tools/FalloutAnimationPipeline'))
sys.path.insert(0,str(G/'Tools/FalloutAnimationPipeline/game_test'))
sys.path.insert(0,str(G/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from behavior_ck import RUNTIME_DLLS
from plugin_records import Record,records,packed,group,sub,zstr
from pyn.pynifly import NifFile
W.mkdir(exist_ok=False);D.mkdir()
for p in [G/'CreationKit.exe',*[G/f for f in RUNTIME_DLLS if (G/f).exists()]]:shutil.copy2(p,W/p.name)
if (G/'steam_appid.txt').exists():shutil.copy2(G/'steam_appid.txt',W/'steam_appid.txt')
shutil.copy2(G/'Data/Fallout4.esm',D/'Fallout4.esm')
for p in (G/'Data').glob('Fallout4 - *.ba2'):os.link(p,D/p.name)
for folder in ['Meshes/Static/RailwayTrackKit','Materials/RailwayTrackKit','Textures/RailwayTrackKit']:
 shutil.copytree(G/'Data'/folder,D/folder)
for mode in ['Vanilla','Inline']:
 dest=D/f'Meshes/Static/RailwayTrackKit/RTK_{mode}.nif';shutil.copy2(D/'Meshes/Static/RailwayTrackKit/SM_Track_01_StandardStraight_12m.nif',dest)
 with NifFile(str(dest)) as n:
  for s in n.shapes:
   s.shader._checked_for_materials=True;s.shader._materials=None
   s.shader.name=r'materials\Interiors\Subway\SubTracks02.BGSM' if mode=='Vanilla' else ''
   s.save_shader_attributes()
  n.save()
rr=list(records(G/'Data/RTK_RailwayTrackTest.esp'));head=rr[0];stats=[r for r in rr if r.signature==b'STAT'];cell=next(r for r in rr if r.signature==b'CELL');refs=[r for r in rr if r.signature==b'REFR'];tail=cell.tail
def make(sig,fid,fields):return Record(sig,fid,0,b''.join(sub(s,d) for s,d in fields),tail)
for i,mode in enumerate(['Vanilla','Inline']):
 fid=0x01000810+i
 stats.append(make(b'STAT',fid,[(b'EDID',zstr('RTK_Compare'+mode)),(b'OBND',struct.pack('<6h',0,-156,-44,840,156,7)),(b'MODL',zstr(f'Static\\RailwayTrackKit\\RTK_{mode}.nif')),(b'DNAM',struct.pack('<fIff',90,0,1,1))]))
 refs.append(make(b'REFR',0x01000812+i,[(b'EDID',zstr('RTK_Placed'+mode)),(b'NAME',struct.pack('<I',fid)),(b'DATA',struct.pack('<6f',-420,350*(i+1),44,0,0,0))]))
head.payload=b''.join(sub(s,struct.pack('<fII',1.,len(stats)+1+len(refs),0x814) if s==b'HEDR' else d) for s,d in head.subs())
u=lambda n:struct.pack('<I',n)
child=group(u(cell.form_id),6,group(u(cell.form_id),8,b''.join(packed(r) for r in refs if r.flags&0x400))+group(u(cell.form_id),9,b''.join(packed(r) for r in refs if not r.flags&0x400)))
tree=group(b'CELL',0,group(u((cell.form_id&0xffffff)%10),2,group(u((cell.form_id&0xffffff)//10%10),3,packed(cell)+child)))
(D/'RTK_RailwayTrackTest.esp').write_bytes(packed(head)+group(b'STAT',0,b''.join(packed(r) for r in stats))+tree)
ini=configparser.ConfigParser(strict=False,interpolation=None);ini.optionxform=str;ini.read(H/'editor-diagnosis/CreationKit.ini.before-autoload')
ini['General']['SLocalMasterPath']=str(D)+'\\';ini['General']['SFile Path']=str(W)+'\\';ini['General']['bLoadTheUserPlugin']='1';ini['General']['bUseMyGamesDirectory']='0';ini['General']['bAllowMultipleEditors']='1'
ini['Archive']={'bInvalidateOlderFiles':'1','sResourceDataDirsFinal':''}
with (W/'CreationKit.ini').open('w') as f:ini.write(f)
prefs=configparser.ConfigParser(strict=False,interpolation=None);prefs.optionxform=str;prefs.read(H/'editor-diagnosis/CreationKitPrefs.ini.before-autoload')
prefs['General']['sUserPlugin']='RTK_RailwayTrackTest.esp';prefs['General']['bLoadTheUserPlugin']='1';prefs['General']['uEditorStartInteriorID']='16779266'
with (W/'CreationKitPrefs.ini').open('w') as f:prefs.write(f)
(H/'editor-diagnosis/native-session.json').write_text(json.dumps({'workspace':str(W),'original_files_modified':False,'variants':['custom BGSM','vanilla BGSM','inline textures'],'status':'prepared'},indent=2))
print(W)
