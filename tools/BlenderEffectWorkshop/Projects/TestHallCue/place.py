"""Place the library forms directly in UPTAssetTest using a dependent plugin."""
from pathlib import Path
import hashlib
import json
import os
import struct
import sys
import tempfile

here = Path(__file__).resolve().parent
game = here.parents[3]
data = game/'Data'
sys.path[:0]=[str(game/'Tools/FalloutAnimationPipeline'),str(here.parents[1]/'fo4_effect_workshop')]
from cue import sequence
from game_test.plugin_records import Record, records, packed, group, sub, zstr
from installation import transact
hall, library = '000UPT_AssetTest.esp', 'UPTFX_VariationLab.esp'
target = data/'UPTFX_TestHallCue.esp'
rs = {r.editor_id:r for r in records(data/hall) if r.editor_id}
cell = rs['UPTAssetTest']
forms = {r.editor_id:(2<<24)|(r.form_id & 0xffffff) for r in records(data/library)}
cue = forms['UPTFX_VariationLab_Cue']
sparks = forms['UPTFX_VariationLab_RibbonSparks']
marker = 0x3000801
def u32(v):
    return struct.pack('<I',v)
def ref(fid,name,base,xyz,persistent=False,link=None,links=(),script=None):
    fields = sub('EDID',zstr(name))
    if script:
        fields += sub('VMAD',script)
    fields+=sub('NAME',u32(base))
    if link:
        fields += sub('XLKR',u32(0)+u32(link))
    for keyword,other in links:
        fields += sub('XLKR',u32(keyword)+u32(other))
    fields += sub('DATA',struct.pack('<6f',*xyz,0,0,0))
    return packed(Record(b'REFR',fid,0x400 if persistent else 0,fields,cell.tail))
feet = (370,-410,32)
origin = (485,-1170,48)
ribbon = (-350,-1320,40)
console=(12,-1500,32)
# From the button the four pads read left-to-right while facing south.
stations=[('Sparks',0x57ae7,(150,-1820,40),4.0),
          ('Fire',rs['UPTFX_TestHall_SplitLogFire'].form_id,(50,-1820,26),2.6),
          ('Smoke',0x21113d,(-50,-1820,18),4.0),
          ('Explosion',forms['UPTFX_VariationLab_IonFlash'],(-150,-1820,44),None)]
ignition_console=(780,-1500,32)
ignition_site=(780,-1820,0)
shutoff_console=(660,-1500,32)
for x,y,z in (feet,origin,ribbon,console,ignition_console,ignition_site,shutoff_console,*(s[2] for s in stations)):
    assert any(struct.unpack('<I',f[b'NAME'])[0]==0x491c5 and abs(p[2])<1 and
               abs(x-p[0])<256 and abs(y-p[1])<256 for r in rs.values() if r.signature==b'REFR'
               for f in [dict(r.subs())] for p in [struct.unpack('<6f',f[b'DATA'])])
key=u32(cell.form_id)
persistent=ref(0x3000800,'UPTTestTimedCueRef',cue,feet,True,marker)+ref(marker,'UPTTestTimedCueTarget',0x3b,origin,True)
temporary=ref(0x3000802,'UPTTestRibbonSparksRef',sparks,ribbon)+ref(0x3000803,'UPTTestCuePlinth',0x105d,(370,-410,16))
base_id=0x3000804
marker_ids=[0x3000807+i for i in range(len(stations))]
persistent+=ref(0x3000805,'UPTTestFourStageCueRef',base_id,console,True,marker_ids[0])
temporary+=ref(0x3000806,'UPTTestFourStagePlinth',0x105d,(12,-1500,16))
for i,(label,_,xyz,_) in enumerate(stations):
    persistent+=ref(marker_ids[i],'UPTTestCue'+label+'Marker',0x3b,xyz,True,marker_ids[i+1] if i+1<len(stations) else None)
    # A low 92 x 54 concrete pad marks each effect origin.
    temporary+=ref(0x300080b+i,'UPTTestCue'+label+'Pad',0x105e,(xyz[0],xyz[1],0))
ignition_base=0x300080f
ignition_marker=0x3000811
shutoff_base=0x3000814
shutoff_ref=0x3000815
cooling_ref,aftermath_ref,ember_base=0x3000817,0x3000818,0x3000819
outcome_links=[(0x5d5e6,shutoff_ref),(0x5d5e7,cooling_ref),(0x5d5e8,aftermath_ref)]
persistent+=ref(0x3000810,'UPTTestIgnitionCueRef',ignition_base,ignition_console,True,ignition_marker,outcome_links)
# These persistent XMarkers hold track settings only. Both tracks play at the log bed.
cooling=sequence([(1,0x10cbe0,0,2.4),(2,0x96c67,0,3.8)],starts=[0,1.4])
aftermath=sequence([(1,stations[3][1],0,2.5),(2,ember_base,0,6),(3,0x21113d,0,4.2)],starts=[0,1,1.5])
persistent+=ref(cooling_ref,'UPTTestCoolingTrack',0x3b,ignition_console,True,script=cooling)
persistent+=ref(aftermath_ref,'UPTTestEmberTrack',0x3b,ignition_console,True,script=aftermath)
persistent+=ref(shutoff_ref,'UPTTestIgnitionShutoffRef',shutoff_base,shutoff_console,True)
temporary+=ref(0x3000816,'UPTTestIgnitionShutoffPlinth',0x105d,(660,-1500,16))
persistent+=ref(ignition_marker,'UPTTestIgnitionSource',0x3b,(780,-1820,24),True)
temporary+=ref(0x3000812,'UPTTestIgnitionPlinth',0x105d,(780,-1500,16))
temporary+=ref(0x3000813,'UPTTestIgnitionLogBed',0x60d53,ignition_site)
placed=group(key,8,persistent)+group(key,9,temporary)
template=next(r for r in records(data/library,{b'ACTI'}) if r.editor_id=='UPTFX_VariationLab_Cue')
from game_test.plugin_records import replace_subs
cue_fields=replace_subs(template,{b'EDID':zstr('UPTHallFourStageCue'),b'FULL':zstr('Four-Stage FX Demo'),
                          b'VMAD':sequence([(i+1,form,0 if i==0 else .25,hold) for i,(_,form,_,hold) in enumerate(stations)])})
ignition_steps=[(1,stations[0][1],0,2.4),(2,stations[1][1],0,6.75),
                (3,stations[2][1],0,5)]
ignition_fields=replace_subs(template,{b'EDID':zstr('UPTHallIgnitionCue'),b'FULL':zstr('Ignition and Blowout'),
    b'VMAD':sequence(ignition_steps,starts=[0,1.25,3])})
switch_text={b'EDID':zstr('UPTHallIgnitionShutoff'),b'FULL':zstr('Fire Shutoff'),b'ATTX':zstr('Extinguish')}
switch_fields=b''.join(sub(k,switch_text.get(k,v)) for k,v in template.subs() if k!=b'VMAD')
button_group=group(b'ACTI',0,packed(Record(b'ACTI',base_id,0,cue_fields,template.tail))+
                   packed(Record(b'ACTI',ignition_base,0,ignition_fields,template.tail))+
                   packed(Record(b'ACTI',shutoff_base,0,switch_fields,template.tail)))
children=packed(cell)+group(key,6,placed)
for label,kind in reversed(cell.groups):
    children=group(bytes.fromhex(label),kind,children)
ember_model=r'UPTFX_TestHallCue\SmolderingEmbers.nif'
ember_fields=sub('EDID',zstr('UPTHallSmolderingEmbers'))+sub('OBND',struct.pack('<6h',-60,-60,-20,60,60,100))+sub('MODL',zstr(ember_model))+sub('DATA',b'\x01')
ember_group=group(b'MSTT',0,packed(Record(b'MSTT',ember_base,0,ember_fields,template.tail)))
fields=sub('HEDR',struct.pack('<fII',1,27,0x81a))+sub('CNAM',zstr('UPT Effect Workshop'))
for master in ('Fallout4.esm',hall,library):
    fields+=sub('MAST',zstr(master))+sub('DATA',bytes(8))
raw=packed(Record(b'TES4',0,0,fields,cell.tail))+button_group+ember_group+children
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/target.name
    path.write_bytes(raw)
    tested={r.editor_id:r for r in records(path)}
    assert tested['UPTTestTimedCueRef'].groups[-1]==(key.hex(),8)
    assert dict(tested['UPTTestTimedCueRef'].subs())[b'XLKR']==u32(0)+u32(marker)
    assert len(tested)==28 and len({r.form_id for r in tested.values()})==28
    sys.path.insert(0,str(game/'Tools/CKWorldTools'))
    from quest_native_records import decode_vmad
    def props(edid):
        return {p['name']:p['value'] for p in decode_vmad(dict(tested[edid].subs())[b'VMAD'])['scripts'][0]['properties']}
    ignition=props('UPTHallIgnitionCue')
    assert ignition['Starts']==[0,1.25,3] and ignition['Durations'][1:]==[6.75,5]
    assert [s['form'] for s in props('UPTTestCoolingTrack')['Effects']]==[0x10cbe0,0x96c67]
    assert [s['form'] for s in props('UPTTestEmberTrack')['Effects']]==[stations[3][1],ember_base,0x21113d]
    assert [v for k,v in tested['UPTTestIgnitionCueRef'].subs() if k==b'XLKR']==[
        u32(k)+u32(v) for k,v in [(0,ignition_marker),*outcome_links]]
    assert [v['form'] for v in props('UPTHallFourStageCue')['Effects']]==[s[1] for s in stations]
    for name,next_id in zip(['UPTTestFourStageCueRef']+['UPTTestCue'+s[0]+'Marker' for s in stations[:-1]],marker_ids,strict=True):
        assert dict(tested[name].subs())[b'XLKR']==u32(0)+u32(next_id)
    assert tested['UPTTestRibbonSparksRef'].groups[-1]==(key.hex(),9)
receipts=sorted((here/'install-history').glob('*/receipt.json'))
changes={target:raw,data/'Meshes'/ember_model:(here/'Build/SmolderingEmbers.nif').read_bytes()}
for dest,content in changes.items():
    owned={f['after_sha256'] for receipt in receipts for f in json.loads(receipt.read_text())['files']
           if Path(f['path'])==dest}
    if dest.exists() and dest.read_bytes()!=content and hashlib.sha256(dest.read_bytes()).hexdigest() not in owned:
        raise ValueError(f'Existing demo file differs: {dest}')
for filename in ('Plugins.txt','loadorder.txt'):
    path=Path(os.environ['LOCALAPPDATA'])/'Fallout4'/filename
    names=(hall,library,target.name)
    before=path.read_bytes()
    if receipts:
        # Preserve the user's original position of each master when upgrading
        # the initial deployment that appended both masters at the end.
        original=next((f for f in json.loads(receipts[0].read_text())['files'] if Path(f['path'])==path),None)
        if original and original['before'] and hashlib.sha256(before).hexdigest()==original['after_sha256']:
            before=Path(original['before']).read_bytes()
    lines=before.splitlines(keepends=True)
    prefix='*' if filename=='Plugins.txt' else ''
    for name in names[:-1]:
        for i,line in enumerate(lines):
            if line.strip().lstrip(b'*').lower()==name.lower().encode():
                lines[i]=prefix.encode()+line.lstrip(b'*')
                break
        else:
            lines.append((prefix+name+'\r\n').encode())
    keep=[line for line in lines if line.strip().lstrip(b'*').lower()!=target.name.lower().encode()]
    changes[path]=b''.join(keep).rstrip(b'\r\n')+b'\r\n'+(prefix+target.name+'\r\n').encode()
changes={p:b for p,b in changes.items() if not p.exists() or p.read_bytes()!=b}
if changes: print(transact(changes,history=here/'install-history',label='Place FX cue and ribbon in the hall')['receipt'])
