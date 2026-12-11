"""Read back the train car NIF and the plugin; check the route, sequences and collision.

Version 2: the train car is its own reference moved along linked route markers.
This checks files only. Runtime movement is checked by test_runtime.py from the Papyrus log.
"""
from pathlib import Path
import hashlib,json,math,struct,sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
sys.path.insert(0,str(HERE.parent/'FalloutAnimationPipeline/game_test'))
from pyn.pynifly import NifFile
from pyn import bhk_autounpack as unpack
from plugin_records import records
import route

U=route.UNITS_PER_METER
SEQUENCES={'DoorOpen':False,'DoorClose':False,'WheelsSlow':True,'WheelsMedium':True,'WheelsFast':True,'WheelsStop':False}
WHEELS={f'wheel{i}' for i in range(1,9)}


def check_car(path):
    """Sequences, door travel, wheel periods, moving collision and body length."""
    with NifFile(str(path)) as nif:
        assert nif.game=='FO4'
        assert int(nif.rootNode.get_extra_data('BSXFlags').flags)==3, 'expected animated + Havok BSX flags'
        sequences=nif.rootNode.controller.sequences
        assert set(sequences)==set(SEQUENCES),sorted(sequences)
        for name,cyclic in SEQUENCES.items():
            assert sequences[name].is_cyclic==cyclic,name
            targets={b.node_name for b in sequences[name].controlled_blocks}
            assert targets==({'door'} if name.startswith('Door') else WHEELS),(name,targets)
        # Door: closed to open over the door time, and back.
        opening=sequences['DoorOpen'].controlled_blocks[0].interpolator.data.translations
        closing=sequences['DoorClose'].controlled_blocks[0].interpolator.data.translations
        travel=opening[0].value[1]-opening[-1].value[1]
        assert abs(travel-route.DOOR_SLIDE*U)<.01 and math.dist(opening[0].value,closing[-1].value)<.01
        assert abs(sequences['DoorOpen'].properties.stopTime-route.DOOR_OPEN_SECONDS)<.001
        # Wheels: one revolution per cycle, period matching ground speed.
        periods={}
        for name,fraction in (('WheelsSlow',route.RAMP[0]),('WheelsMedium',route.RAMP[1]),('WheelsFast',1.0)):
            expected=route.wheel_period(route.PEAK_SPEED*fraction)
            assert abs(sequences[name].properties.stopTime-expected)<.002,(name,sequences[name].properties.stopTime,expected)
            for block in sequences[name].controlled_blocks:
                keys=block.interpolator.data.xrotations
                assert abs(abs(keys[-1].value-keys[0].value)-math.tau)<1e-4
            periods[name]=expected
        # Moving collision: one convex body on the ANIMSTATIC layer, covering the car body.
        collision=nif.rootNode.collision_object
        assert collision and collision.blockname=='bhkNPCollisionObject' and collision.body_id==0
        shapes=unpack.parse_bytes(collision.physics_system.data)
        assert len(shapes)==1 and shapes[0].shape_type=='compressed_mesh'
        assert shapes[0].physics.collision_filter_info==2 and not shapes[0].physics.is_dynamic
        shell=[[c*U for c in v] for v in shapes[0].verts]
        length=max(v[1] for v in shell)-min(v[1] for v in shell)
        body=next(s for s in nif.shapes if s.name.startswith('trainbody'))
        body_length=max(v[1] for v in body.verts)-min(v[1] for v in body.verts)
        assert abs(body_length-840)<.01 and abs(length-840)<1,(body_length,length)
        assert len(shapes[0].faces)>=len(body.tris),'collision keeps every body triangle'
        return {'sequences':sorted(sequences),'door_travel_m':travel/U,'wheel_periods_s':periods,
                'collision':'compressed mesh of the body shell, layer 2 (ANIMSTATIC), static body switched to keyframed by script',
                'collision_triangles':len(shapes[0].faces),'body_length_game_units':body_length}


def check_plugin(path):
    """Linked-ref route chain, marker geometry and the train reference."""
    esp=list(records(path));by_id={r.form_id:r for r in esp}
    fields=lambda r:dict(r.subs())
    assert [d.rstrip(b'\0') for s,d in esp[0].subs() if s==b'MAST']==[b'Fallout4.esm',b'FAPAnimationLab.esp']
    train=by_id[0x02000801];link=struct.unpack('<II',fields(train)[b'XLKR'])[1]
    assert fields(by_id[0x02000800])[b'MODL'].rstrip(b'\0')==rb'FAPTrainDemo\TrainCar.nif'
    chain=[]
    while link not in chain:
        chain.append(link);link=struct.unpack('<II',fields(by_id[link])[b'XLKR'])[1]
    assert link==chain[0],'route chain must close on station 1'
    points=route.waypoints();assert len(chain)==len(points)
    center=(-65.0,5000.0);radius_error=0
    for form,point in zip(chain,points):
        record=by_id[form];assert record.flags&0x400,'route markers are persistent'
        base=struct.unpack('<I',fields(record)[b'NAME'])[0]
        assert base==(0x34 if point['station'] else 0x3B)
        x,y,z,rx,ry,rz=struct.unpack('<6f',fields(record)[b'DATA'])
        radius_error=max(radius_error,abs(math.hypot(x-center[0],y-center[1])-route.RADIUS*U))
        assert abs(rz-point['heading'])<1e-5
    assert radius_error<.01
    tx,ty=struct.unpack('<6f',fields(train)[b'DATA'])[:2]
    first=struct.unpack('<6f',fields(by_id[chain[0]])[b'DATA'])[:2]
    assert math.dist((tx,ty),first)<.01,'train starts on station 1'
    stations=[r for r in esp if r.signature==b'REFR' and r.editor_id.startswith('FAPTrainStation') and 'Light' not in r.editor_id]
    assert len(stations)==13
    vmad=fields(by_id[0x02000805])[b'VMAD'];assert struct.unpack_from('<I',vmad,len(vmad)-4)[0]==0x02000801
    return {'records':len(esp)-1,'route_markers':len(chain),'stations':13,'marker_radius_error_units':radius_error}


def check_route():
    """Segment speeds and lap time from the shared route model."""
    points=route.waypoints();lap=0.0
    for a,b in zip(points,points[1:]+points[:1]):
        length=(b['distance']-a['distance'])%route.CIRCUMFERENCE
        lap+=length/b['arrive_speed']
    dwell=route.DOOR_OPEN_SECONDS*2+route.DOOR_HOLD_SECONDS+route.DEPART_PAUSE_SECONDS
    return {'markers':len(points),'travel_seconds':lap,'lap_seconds_estimate':lap+dwell*len(route.STATIONS),
            'note':'Estimate; TranslateTo chaining and turning limits change the real time'}


def validate():
    assets=HERE/'assets'
    report={'car':check_car(assets/'TrainCar.nif'),'plugin':check_plugin(HERE/'staging/FAPTrainDemo.esp'),'route':check_route()}
    for name in ('Station.nif','RestartControl.nif'):
        with NifFile(str(assets/name)) as nif:assert nif.rootNode.collision_object is not None,name
    for name in ('FAPTrainController','FAPTrainSwitch'):
        assert (HERE/'staging'/(name+'.pex')).read_bytes()[:4]==bytes.fromhex('dec057fa')
    report['files']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in assets.glob('*.nif')}
    report['runtime_playback_verified']=False
    (HERE/'validation.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2));return report

if __name__=='__main__':validate()
