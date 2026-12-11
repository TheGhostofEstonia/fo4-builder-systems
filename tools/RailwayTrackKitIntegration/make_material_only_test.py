"""Small standalone editor test that avoids loading the large game master."""
from pathlib import Path
import sys,struct,configparser,shutil
H=Path(__file__).resolve().parent;G=H.parents[1];W=G/'Tools/RTKCKTest';D=W/'Data'
sys.path.insert(0,str(G/'Tools/FalloutAnimationPipeline/game_test'))
from plugin_records import Record,records,sub,packed,group,zstr
rr=list(records(D/'RTK_RailwayTrackTest.esp'));head=rr[0]
items=[r for r in rr if r.signature in (b'STAT',b'CELL') or r.signature==b'REFR' and int.from_bytes(dict(r.subs())[b'NAME'],'little')>>24==1]
for r in items:
 r.form_id&=0xffffff
 if r.signature==b'REFR':r.payload=b''.join(sub(s,struct.pack('<I',int.from_bytes(d,'little')&0xffffff) if s==b'NAME' else d) for s,d in r.subs())
cell=next(r for r in items if r.signature==b'CELL');stats=[r for r in items if r.signature==b'STAT'];refs=[r for r in items if r.signature==b'REFR']
head.payload=b''.join(sub(s,struct.pack('<fII',1.,len(items),0x814) if s==b'HEDR' else d) for s,d in head.subs() if s not in (b'MAST',b'DATA'))
u=lambda n:struct.pack('<I',n)
tree=group(b'CELL',0,group(u(cell.form_id%10),2,group(u(cell.form_id//10%10),3,packed(cell)+group(u(cell.form_id),6,group(u(cell.form_id),9,b''.join(packed(r) for r in refs))))))
(D/'RTK_MaterialOnly.esp').write_bytes(packed(head)+group(b'STAT',0,b''.join(packed(r) for r in stats))+tree)
ini=configparser.ConfigParser(strict=False,interpolation=None);ini.optionxform=str;ini.read(W/'CreationKit.ini');ini['General']['sUserPlugin']='RTK_MaterialOnly.esp';ini['General']['bLoadTheUserPlugin']='1'
with (W/'CreationKit.ini').open('w') as f:ini.write(f)
prefs=configparser.ConfigParser(strict=False,interpolation=None);prefs.optionxform=str
prefs['General']={'sUserPlugin':'RTK_MaterialOnly.esp','bLoadTheUserPlugin':'1','Creation Kit X':'0','Creation Kit Y':'0','Creation Kit W':'1600','Creation Kit H':'1000','Cell View X':'0','Cell View Y':'95','Cell View W':'420','Cell View H':'380','Render Window X':'430','Render Window Y':'95','Render Window W':'1150','Render Window H':'850','Object Window X':'0','Object Window Y':'480','Object Window W':'420','Object Window H':'500'}
with (W/'CreationKitPrefs.ini').open('w') as f:prefs.write(f)
shutil.copy2(G/'Fallout4_Default.ini',W/'Fallout4_Default.ini')
print('Material-only plugin records:',len(items),'No game master dependency')
