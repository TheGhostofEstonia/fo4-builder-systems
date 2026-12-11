"""Stage a train demonstration in the user's existing FAPtraintest interior.

The open FAPAnimationLab.esp is read only. A dependent plugin adds the demo.
"""
from pathlib import Path
import hashlib,json,math,struct,subprocess,sys

HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'FalloutAnimationPipeline/game_test'))
from plugin_records import Record,records,packed,sub,group,zstr,replace_subs
import route

STAGING=HERE/'staging';STAGING.mkdir(exist_ok=True)
CELL=0x01000FEE
TRAIN_BASE,TRAIN_REF,STATION_BASE,TRACK_BASE,COC,SWITCH_BASE,SWITCH_REF=range(0x02000800,0x02000807)
TAIL=b'\0\0\0\0\x83\0\0\0'
CX,CY=-65.0,5000.0
MARKER_FIRST=0x02000900       # route markers, after the station references
XMARKER,XMARKER_HEADING=0x3B,0x34
def i32(n):return struct.pack('<I',n)
def rec(sig,fid,fields,flags=0):
    return Record(sig.encode(),fid,flags,b''.join(sub(s,d) for s,d in fields),TAIL)
def string(s):
    raw=s.encode();return struct.pack('<H',len(raw))+raw
def vmad(script,property_name=None,reference=None):
    data=struct.pack('<HHH',6,2,1)+string(script)+b'\0'+struct.pack('<H',1 if property_name else 0)
    if property_name:data+=string(property_name)+b'\x01\x01'+struct.pack('<HhI',0,-1,reference)
    return data
def bounds(lo,hi):return struct.pack('<6h',*lo,*hi)

def build():
    source=GAME/'Data/FAPAnimationLab.esp'
    existing=list(records(source))
    cell=next(r for r in existing if r.signature==b'CELL' and r.editor_id=='FAPtraintest')
    assert cell.form_id==CELL
    lab_light=next(r for r in existing if r.signature==b'CELL' and r.editor_id=='FAPAnimationLab')
    lighting=bytearray(dict(lab_light.subs())[b'XCLL'])
    lighting[:12]=bytes((70,76,84,0,135,140,145,0,24,28,35,0))
    struct.pack_into('<ff',lighting,12,25000,50000)
    # Override lighting for an untextured mechanism test; all existing floor references remain in the master.
    new_cell=Record(b'CELL',CELL,cell.flags,replace_subs(cell,{b'XCLL':bytes(lighting)},remove=(b'LTMP',)),cell.tail)
    train=rec('ACTI',TRAIN_BASE,[('EDID',zstr('FAPTrainDemoActor')),('VMAD',vmad('FAPTrainController')),
        ('OBND',bounds((-95,-425,0),(95,425,230))),('FULL',zstr('Circular Train Demo')),
        ('MODL',zstr(r'FAPTrainDemo\TrainCar.nif')),('PNAM',bytes.fromhex('cc4c3300')),('FNAM',b'\0\0')])
    station=rec('STAT',STATION_BASE,[('EDID',zstr('FAPTrainStationPlatform')),
        ('OBND',bounds((98,-420,0),(630,420,240))),('MODL',zstr(r'FAPTrainDemo\Station.nif')),
        ('DNAM',struct.pack('<fIff',90.0,0,1.0,1.0))])
    track=rec('STAT',TRACK_BASE,[('EDID',zstr('FAPTrainCircularTrack')),
        ('OBND',bounds((-7080,-7080,0),(7080,7080,12))),('MODL',zstr(r'FAPTrainDemo\CircularTrack.nif')),
        ('DNAM',struct.pack('<fIff',90.0,0,1.0,1.0))])
    switch=rec('ACTI',SWITCH_BASE,[('EDID',zstr('FAPTrainRestartControl')),
        ('VMAD',vmad('FAPTrainSwitch','TrainRef',TRAIN_REF)),('OBND',bounds((-25,-25,0),(25,25,70))),
        ('FULL',zstr('Restart Train Demo')),('MODL',zstr(r'FAPTrainDemo\RestartControl.nif')),
        ('PNAM',bytes.fromhex('cc4c3300')),('FNAM',b'\0\0')])
    def reference(fid,name,base,xyz,rz=0,persistent=False,link=None):
        fields=[('EDID',zstr(name)),('NAME',i32(base))]
        if link:fields.append(('XLKR',struct.pack('<II',0,link)))
        fields.append(('DATA',struct.pack('<6f',*xyz,0,0,rz)))
        return rec('REFR',fid,fields,0x400 if persistent else 0)
    # Route markers: a closed chain of linked refs starting at station 1.
    # Station markers use XMarkerHeading, travel markers XMarker; the script tells them apart by base.
    points=route.waypoints();u=route.UNITS_PER_METER
    marker_ids=[MARKER_FIRST+i for i in range(len(points))]
    markers=[]
    for i,point in enumerate(points):
        name=(f'FAPTrainStop{point["station_index"]+1:02d}' if point['station'] else f'FAPTrainPath{i:03d}')
        markers.append(reference(marker_ids[i],name,XMARKER_HEADING if point['station'] else XMARKER,
            (CX+point['x']*u,CY+point['y']*u,0),point['heading'],True,marker_ids[(i+1)%len(points)]))
    persistent=[reference(TRAIN_REF,'FAPTrainDemoRef',TRAIN_BASE,(CX+route.RADIUS*u,CY,0),0,True,marker_ids[0])]
    persistent.extend(markers)
    asset=json.loads((HERE/'asset-manifest.json').read_text());top=asset['platform_top_units']
    persistent.append(reference(COC,'FAPTrainArrival',0x32,(CX+7000+238,CY-280,top+8),-.7,True))
    persistent.append(reference(SWITCH_REF,'FAPTrainRestartRef',SWITCH_BASE,(CX+7000+280,CY-210,top),persistent=True))
    temporary=[reference(0x02000807,'FAPTrainTrackRef',TRACK_BASE,(CX,CY,0))]
    placements=[];fid=0x02000810
    for i,distance in enumerate(route.STATIONS):
        angle=distance/route.RADIUS;u=route.UNITS_PER_METER
        xyz=(CX+route.RADIUS*u*math.cos(angle),CY+route.RADIUS*u*math.sin(angle),0)
        temporary.append(reference(fid,f'FAPTrainStation{i+1:02d}',STATION_BASE,xyz,-angle))
        placements.append({'station':i+1,'arc_m':distance,'form_id':f'{fid:08X}','position':xyz,'rotation_z':-angle})
        fid+=1
        light=(CX+(route.RADIUS+2.9)*u*math.cos(angle),CY+(route.RADIUS+2.9)*u*math.sin(angle),top+230)
        temporary.append(reference(fid,f'FAPTrainStationLight{i+1:02d}',0x517B0,light));fid+=1
    children=group(i32(CELL),6,group(i32(CELL),8,b''.join(packed(r) for r in persistent))+
                   group(i32(CELL),9,b''.join(packed(r) for r in temporary)))
    cell_tree=group(b'CELL',0,group(i32((CELL&0xffffff)%10),2,
        group(i32((CELL&0xffffff)//10%10),3,packed(new_cell)+children)))
    body=group(b'ACTI',0,packed(train)+packed(switch))+group(b'STAT',0,packed(station)+packed(track))+cell_tree
    count=5+len(persistent)+len(temporary)
    header=rec('TES4',0,[('HEDR',struct.pack('<fII',1.0,count,(marker_ids[-1]+1)&0xffffff)),
        ('CNAM',zstr('FAP Train Demo')),('SNAM',zstr('Circular train, 13 stations, moving train car with keyframed collision')),
        ('MAST',zstr('Fallout4.esm')),('DATA',b'\0'*8),('MAST',zstr('FAPAnimationLab.esp')),('DATA',b'\0'*8),('INTV',i32(1))])
    path=STAGING/'FAPTrainDemo.esp';path.write_bytes(packed(header)+body)
    output=list(records(path));assert len(output)-1==count
    assert [r.form_id for r in output if r.form_id>>24==1]==[CELL]
    log=[]
    for script in ('FAPTrainController','FAPTrainSwitch'):
        result=subprocess.run([str(GAME/'Papyrus Compiler/PapyrusCompiler.exe'),str(HERE/(script+'.psc')),
            '-f=Institute_Papyrus_Flags.flg','-i='+str(HERE)+';'+str(GAME/'Data/Scripts/Source/Base'),'-o='+str(STAGING)],
            cwd=GAME/'Data/Scripts/Source/Base',capture_output=True,text=True,timeout=120)
        log.append(result.stdout+'\n'+result.stderr)
        (STAGING/'papyrus-compile.log').write_text('\n'.join(log))
        assert result.returncode==0 and (STAGING/(script+'.pex')).is_file(),script+' failed to compile'
    manifest={'plugin':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'master_plugin_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'masters':['Fallout4.esm','FAPAnimationLab.esp'],'cell':'01000FEE','coc':'coc FAPtraintest',
        'train_reference':'02000801','center_units':[CX,CY,0],'records':count,'station_placements':placements,
        'original_floor_references_preserved':True,'existing_master_plugin_modified':False,
        'route_markers':len(markers),
        'method':'Train car reference moved by Papyrus TranslateToRef along linked route markers; NIF sequences for door and wheels',
        'runtime_playback_verified':False}
    (STAGING/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(json.dumps({k:v for k,v in manifest.items() if k!='station_placements'},indent=2))

if __name__=='__main__':build()
