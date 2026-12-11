"""Evidence tools for a train Actor experiment. Does not pretend a donor dump is a working train creature."""
import argparse,json,math,re,struct
from pathlib import Path
from installation import write,digest
from pipeline import game_directory
from train_runtime import top_records
from production_authoring import compile_script
from root_motion import validate_root_motion

def donor_evidence(output,game=None):
    game=Path(game or game_directory()).resolve();esm=game/'Data/Fallout4.esm';out=Path(output).resolve()
    if out.is_relative_to((game/'Data').resolve()):raise ValueError('Write research outside Data')
    out.mkdir(parents=True,exist_ok=True);race=next(r for r in top_records(esm,b'RACE') if r.editor_id=='VertibirdRace');rid=struct.pack('<I',race.form_id)
    def describe(record):
        fields=dict(record.subs())
        return {'editor_id':record.editor_id,'signature':record.signature.decode(),'form_id':f'{record.form_id:08X}','record_flags':f'{record.flags:08X}',
            'models':[(k.decode(),v.rstrip(b'\0').decode(errors='replace')) for k,v in record.subs() if k in (b'MODL',b'MOD2',b'MOD3',b'ANAM')],
            'subrecord_sizes':[(k.decode(),len(v)) for k,v in record.subs()],
            'race_form_id':fields.get(b'RNAM',b'').hex(),'actor_configuration_hex':fields.get(b'ACBS',b'').hex(),'race_data_hex':fields.get(b'DATA',b'').hex(),
            'vmad_hex':fields.get(b'VMAD',b'').hex()}
    npcs=[describe(r) for r in top_records(esm,b'NPC_') if dict(r.subs()).get(b'RNAM')==rid]
    scripts={}
    for file,terms in [('Actor.psc',['SetVehicle(','SnapIntoInteraction(','PathToReference(']),('ObjectReference.psc',['AttachTo(','SplineTranslateTo(','Motion_Keyframed'])]:
        p=game/'Data/Scripts/Source/Base'/file;lines=p.read_text(errors='replace').splitlines();hits=[]
        for i,line in enumerate(lines):
            if any(t in line for t in terms):hits.append({'line':i+1,'context':lines[max(0,i-2):i+2]})
        scripts[str(p)]={'sha256':digest(p),'hits':hits}
    result={'version':1,'esm':str(esm),'esm_sha256':digest(esm),'race':describe(race),'npcs':npcs,'script_contracts':scripts,
        'runtime_verified':False,'decision':'SetVehicle requires an Actor, while current trains are ACTI references. No working custom train Actor is established by these records.',
        'required_before_custom_actor':['A matching custom skinned NIF and skeleton, Actor collision capsule and race movement/AI settings.',
            'A behavior project with leg/dwell events matching that skeleton, plus a mount/interactor setup equivalent to the donor.',
            'A full-leg HKX root-motion readback, then an isolated player mount ride and endpoint drift measurement.'],
        'known_limit':'The root-motion reader rejects nonfinite curves and over one million samples, but contains no distance cap. This is a parser bound, not a game travel limit.'}
    path=out/'vertibird-donor.json';write(path,json.dumps(result,indent=2).encode());return {'report':str(path),'npcs':len(npcs),'runtime_verified':False}

def check_leg(animation,expected_distance_units,tolerance_units=2):
    expected=float(expected_distance_units);tolerance=float(tolerance_units)
    if not math.isfinite(expected) or expected<=0 or not math.isfinite(tolerance) or tolerance<0:raise ValueError('Positive distance and nonnegative tolerance required')
    result=validate_root_motion(animation,'planar',require_motion=True)
    result['expected_distance_units']=expected;result['leg_distance_matches']=result['valid'] and abs(result.get('distance',0)-expected)<=tolerance
    result['scope']='HKX readback only; no Actor endpoint, mount, or collision validation'
    return result

def mount_probe(output,identifier='ActorTrain'):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',identifier):raise ValueError('Use a short identifier')
    output=Path(output).resolve()
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Write probe outside Data')
    output.mkdir(parents=True,exist_ok=True);name='FAPActorProbe_'+identifier
    source=ACTOR_SCRIPT.replace('{name}',name);path=output/(name+'.psc')
    if path.exists():raise ValueError('Choose a new probe output folder')
    write(path,source.encode());pex=compile_script(path,output)
    return {'script':str(path),'compiled':str(pex),'scope':'Mount/paired-position probe for an explicitly supplied Actor and Idle. Does not create a train race, mesh, skeleton, or behavior graph.','runtime_verified':False}

ACTOR_SCRIPT="""Scriptname {name} extends ObjectReference
Actor Property Vehicle Auto Const
Idle Property TravelIdle Auto Const
Bool mounted = false
Float epoch
Event OnActivate(ObjectReference actionRef)
    If actionRef != Game.GetPlayer() || Vehicle == None || Vehicle == Game.GetPlayer()
        Return
    EndIf
    If mounted
        StopProbe()
        Return
    EndIf
    Game.GetPlayer().SetVehicle(Vehicle)
    mounted = true
    epoch = Utility.GetCurrentRealTime()
    If TravelIdle
        Bool accepted = Vehicle.PlayIdle(TravelIdle)
        Debug.Trace("FAP_ACTORTRAIN|idle accepted|" + accepted)
    EndIf
    StartTimer(0.1, 1)
EndEvent
Event OnTimer(Int timerID)
    If timerID != 1 || !mounted || Vehicle == None
        Return
    EndIf
    Actor rider = Game.GetPlayer()
    Float elapsed = Utility.GetCurrentRealTime() - epoch
    Debug.Trace("FAP_ACTORTRAIN|" + elapsed + "|" + Vehicle.GetPositionX() + "|" + Vehicle.GetPositionY() + "|" + Vehicle.GetPositionZ() + "|" + rider.GetPositionX() + "|" + rider.GetPositionY() + "|" + rider.GetPositionZ())
    If elapsed >= 60.0
        StopProbe()
    Else
        StartTimer(0.1, 1)
    EndIf
EndEvent
Function StopProbe()
    CancelTimer(1)
    If mounted
        mounted = false
        Game.GetPlayer().SetVehicle(None)
    EndIf
EndFunction
Event OnCellDetach()
    StopProbe()
EndEvent
"""

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('donor');a.add_argument('output')
    a=s.add_parser('probe');a.add_argument('output')
    a=s.add_parser('leg');a.add_argument('animation');a.add_argument('distance',type=float)
    a=p.parse_args()
    print(json.dumps(donor_evidence(a.output) if a.command=='donor' else mount_probe(a.output) if a.command=='probe' else check_leg(a.animation,a.distance),indent=2))
