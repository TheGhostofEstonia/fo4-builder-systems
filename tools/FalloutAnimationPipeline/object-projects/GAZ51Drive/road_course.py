"""An isolated, level 144 m course for speed, parked player collision and wall impacts."""
import json
import math
import statistics
import struct
import time

from quest_native_records import Record, TAIL, sub, zstr, packed, group, records

NAME = 'UPTGAZ51Drive.esp'
U = 69.99125
WALL_M = 145
u32 = lambda value: struct.pack('<I', value)


def fixture(project):
    release = project / 'Data/UPTGAZ51Drive.esp'
    source = list(records(release, {b'WRLD', b'CELL', b'REFR', b'MSTT', b'FURN', b'IDLE'}))
    world = next(r for r in source if r.signature == b'WRLD')
    cell = next(r for r in source if r.signature == b'CELL')
    refs = []
    for r in source:
        if r.signature != b'REFR':
            continue
        fields = dict(r.subs())
        pose = list(struct.unpack('<6f', fields[b'DATA']))
        pose[2] += 1400
        if r.form_id == 0x01000801:
            x,y,z = pose[:3]
        refs.append(Record(b'REFR',r.form_id,r.flags,b''.join(sub(k,struct.pack('<6f',*pose) if k==b'DATA' else v) for k,v in r.subs()),TAIL))
    bases = []
    for i, name in enumerate(('Track','Wall')):
        bounds=(-490,-840,-35,490,840,0) if name=='Track' else (-490,-28,0,490,28,280)
        base=Record(b'STAT',0x01000820+i,0,sub('EDID',zstr('UPTDriveQA'+name))+sub('OBND',struct.pack('<6h',*bounds))+sub('MODL',zstr('000UPT\\GAZ51RoadQA\\'+name+'.nif')),TAIL)
        bases.append(base)
    tiles=[(0,-24*i) for i in range(7)]+[(1,-WALL_M)]
    for i,(base,dy) in enumerate(tiles):
        ref=Record(b'REFR',0x01000810+i,0x400,sub('NAME',u32(bases[base].form_id))+sub('DATA',struct.pack('<6f',x,y+dy*U,z,0,0,0)),TAIL)
        refs.append(ref)
    children=group(u32(cell.form_id),8,b''.join(packed(r) for r in refs))
    worlds=group(b'WRLD',0,packed(world)+group(u32(world.form_id),1,packed(cell)+group(u32(cell.form_id),6,children)))
    masters=b''.join(sub('MAST',zstr(m))+sub('DATA',bytes(8)) for m in ('Fallout4.esm',))
    header=Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1.0,5+len(bases)+len(refs),0x830))+masters,TAIL)
    qa=project/'qa-assets'
    path=qa/NAME
    production_bases = b''.join(group(r.signature,0,packed(r)) for r in source if r.signature in (b'MSTT',b'FURN',b'IDLE'))
    path.write_bytes(packed(header)+production_bases+group(b'STAT',0,b''.join(packed(b) for b in bases))+worlds)
    return {NAME:path,**{'Meshes/000UPT/GAZ51RoadQA/'+name+'.nif':qa/(name+'.nif') for name in ('Track','Wall')}}


def exercise(client,inspect,hold,rows,snapshot,run,origin):
    x,y,z=origin
    def stand(dx,dy,heading,pitch=0):
        for axis,value in zip('xyz',(x+dx*U,y+dy*U,z+35)):
            client.console(f'player.setpos {axis} {value}')
        client.console(f'player.setangle z {heading}')
        client.console(f'player.setangle x {pitch}')
        time.sleep(.8)
    def player_y():
        return inspect(kind='ckw.physics',formId='00000014')['position'][1]
    client.console('cgf "Game.ForceFirstPerson"')
    stand(0,-5.5,0)
    y0=player_y()
    hold([ord('W')],1.7)
    y1=player_y()
    stand(1.95,-.30,270,-8)
    hold([ord('E')],.18)
    for _ in range(60):
        if rows() and rows()[-1]['drive']=='1':break
        time.sleep(.2)
    else:raise RuntimeError('Course driver failed to seat')
    hold([ord('W')],17)
    hold([0x65],1)
    snapshot('after-impact')
    client.call('capture',kind='native',checkpointId='wall-contact',allowNative=True,excludeUi=False,outDir=str(run),timeoutMs=6000)
    trace=[r for r in rows() if r['drive']=='1' and r['throttle']=='1']
    start=float(trace[0]['y'])
    progress=[(start-float(r['y']))/U for r in trace]
    cap=[(r,p) for r,p in zip(trace,progress) if float(r['motor'])>19.38 and 72<p<133]
    def gate(a,b):
        return 3.6*(b[1]-a[1])/((int(b[0]['ms'])-int(a[0]['ms']))/1000)
    kph=gate(cap[0],cap[-1]) if len(cap)>1 else 0
    last=trace[-1]
    resting=[r for r in trace if int(r['ms'])>int(last['ms'])-1600]
    travel=max(progress)
    wall_gap=WALL_M-.40-travel
    wall_drift=(max(float(r['y']) for r in resting)-min(float(r['y']) for r in resting))/U
    flat=[float(r['z'])/U for r,p in zip(trace,progress) if 25<p<125]
    heave=max(flat)-min(flat) if len(flat)>1 else 999
    dt=[int(b['ms'])-int(a['ms']) for a,b in zip(trace,trace[1:])]
    proof=dict(parked_walk_m=(y1-y0)/U,parked_distance_to_origin_m=(y-y1)/U,
               speed_gate_kmh=kph,gate_distance_m=cap[-1][1]-cap[0][1] if cap else 0,
               maximum_motor_kmh=max(float(r['motor']) for r in trace)*3.6,
               forward_travel_m=travel,wall_to_body_origin_m=wall_gap,
               wall_drift_m=wall_drift,flat_vertical_range_m=heave,
               median_sample_ms=statistics.median(dt) if dt else None)
    proof['passed']=(proof['parked_walk_m']>.5 and 2.7<proof['parked_distance_to_origin_m']<4.1
        and 68.5<kph<71.5 and proof['gate_distance_m']>30
        and abs(proof['maximum_motor_kmh']-70)<.01 and 2.0<wall_gap<3.6
        and wall_drift<.15 and heave<.15)
    (run/'road-result.json').write_text(json.dumps(proof,indent=2))
    print(proof,flush=True)
    if not proof['passed']:raise ValueError('Road course assertions failed')
