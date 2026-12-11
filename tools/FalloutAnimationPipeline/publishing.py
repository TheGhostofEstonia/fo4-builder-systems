"""Publish human animation bindings as independent dependent plugins."""
from pathlib import Path,PureWindowsPath
import json,math,re,struct,subprocess,sys
from installation import digest,transact,enabled_lists
from pipeline import ROOT,load_config,profile_data
from validate_hkx import validate
sys.path.insert(0,str(ROOT/'game_test'))
from plugin_records import Record,records,packed,group,sub,zstr,replace_subs

from pipeline import game_directory
GAME=game_directory()
def string(value):
    raw=value.encode();return struct.pack('<H',len(raw))+raw
def prop(name,kind,value):
    if kind==1:data=struct.pack('<HhI',0,-1,value)
    elif kind==2:data=string(value)
    elif kind==3:data=struct.pack('<i',value)
    elif kind==4:data=struct.pack('<f',value)
    elif kind==5:data=bytes([bool(value)])
    return string(name)+bytes((kind,1))+data

def replace_script(raw,new_script):
    """Retain unrelated scripts and fragment tails; reject unparsed property types."""
    if not raw:return struct.pack('<HHH',6,2,1)+new_script
    version,fmt,count=struct.unpack_from('<HHH',raw)
    if version not in (5,6) or fmt!=2:raise ValueError('Unsupported VMAD version/object format')
    pos=6;scripts=[]
    def read_string():
        nonlocal pos
        length=struct.unpack_from('<H',raw,pos)[0];pos+=2
        value=raw[pos:pos+length];pos+=length
        if pos>len(raw):raise ValueError('VMAD string overrun')
        return value.decode()
    def skip(kind):
        nonlocal pos
        if kind in (1,3,4,5):pos+={1:8,3:4,4:4,5:1}[kind]
        elif kind==2:read_string()
        elif 11<=kind<=15:
            length=struct.unpack_from('<I',raw,pos)[0];pos+=4
            if length>100000:raise ValueError('Invalid VMAD array size')
            for _ in range(length):skip(kind-10)
        else:raise ValueError('Cannot safely preserve VMAD property type '+str(kind))
        if pos>len(raw):raise ValueError('VMAD property overrun')
    for _ in range(count):
        start=pos;name=read_string();pos+=1
        length=struct.unpack_from('<H',raw,pos)[0];pos+=2
        for __ in range(length):
            read_string();kind=raw[pos];pos+=2;skip(kind)
        if name not in ('FAPPublishedAnimation','FAPLabNPC','FAPLabDancer'):scripts.append(raw[start:pos])
    return struct.pack('<HHH',version,fmt,len(scripts)+1)+b''.join(scripts)+new_script+raw[pos:]

def actor_choices(plugin):
    return [{'form_id':f'{r.form_id:08X}','editor_id':r.editor_id} for r in records(plugin,{b'NPC_'})]

def build(animation,source_plugin,npc_form,identifier,repeat=False,gap=1.0,delay=2.0,destination=None):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',identifier):raise ValueError('Use a letter followed by letters, numbers or underscores (48 max)')
    if not all(math.isfinite(float(v)) and float(v)>=0 for v in (gap,delay)):raise ValueError('Delay and gap must be finite and nonnegative')
    animation=Path(animation).resolve();source_plugin=Path(source_plugin).resolve()
    if source_plugin.parent!=GAME/'Data':raise ValueError('Choose a source plugin installed directly in this game Data folder')
    config=load_config();check=validate(animation,profile_data('human_third')['bones'],reader_path=config['pynifly_reader'])
    if not check['valid']:raise ValueError('; '.join(check['errors']))
    all_records=list(records(source_plugin,{b'TES4',b'NPC_',b'REFR',b'ACHR'}))
    header=next(r for r in all_records if r.signature==b'TES4')
    if header.flags & 0x80:
        raise ValueError('Localized source plugins need string-table resolution. Use a nonlocalized custom NPC plugin for this publisher.')
    if header.flags & 0x200:
        raise ValueError('Light source plugins need compact FormID remapping. Use a regular ESP as the source.')
    masters=[v.rstrip(b'\0').decode() for s,v in header.subs() if s==b'MAST']+[source_plugin.name]
    if len(masters)>253:raise ValueError('Too many masters')
    # Preserve the source plugin's original master ordering, so opaque NPC references stay valid.
    npc_form=int(npc_form,16) if isinstance(npc_form,str) else npc_form
    npc=next((r for r in all_records if r.signature==b'NPC_' and r.form_id==npc_form),None)
    if npc is None:raise ValueError('NPC is not defined in the selected source plugin')
    if npc.flags & 0x20:raise ValueError('Cannot publish to a deleted NPC')
    if npc_form>>24>=len(masters):raise ValueError('NPC form index is outside the source master table')
    if destination:
        destination=int(destination,16) if isinstance(destination,str) else destination
        if not any(r.form_id==destination and r.signature==b'REFR' for r in all_records):raise ValueError('Destination must be a REFR in the selected plugin')
    own=len(masters)<<24;idle_id=own|0x800
    duration=check['duration'];interval=duration+max(.1,float(gap))
    script_props=[prop('PublishedIdle',1,idle_id),prop('RepeatSeconds',4,interval),prop('StartDelay',4,float(delay)),
        prop('RepeatPlayback',5,repeat),prop('ClipSeconds',4,duration),prop('ReportTag',2,identifier)]
    if destination:script_props.append(prop('Destination',1,destination))
    script=string('FAPPublishedAnimation')+b'\0'+struct.pack('<H',len(script_props))+b''.join(script_props)
    source=dict(npc.subs());override=Record(b'NPC_',npc.form_id,npc.flags,
        replace_subs(npc,{b'VMAD':replace_script(source.get(b'VMAD'),script)}),npc.tail)
    path=str(PureWindowsPath('Actors/Character/Animations/FAPPublished')/(identifier+'.hkx'))
    idle=Record(b'IDLE',idle_id,0,b''.join(sub(k,v) for k,v in [('EDID',zstr(identifier+'Idle')),
        ('DNAM',zstr(r'Actors\Character\Behaviors\RaiderRootBehavior.hkx')),('ENAM',zstr('dyn_ActivationLoop')),
        ('ANAM',b'\0'*8),('DATA',bytes.fromhex('ffff01000000')),('GNAM',zstr(path))]),npc.tail)
    fields=[('HEDR',struct.pack('<fII',1.0,2,0x801)),('CNAM',zstr('Fallout Animation Pipeline'))]
    for master in masters:fields.extend((('MAST',zstr(master)),('DATA',b'\0'*8)))
    out_header=Record(b'TES4',0,0,b''.join(sub(k,v) for k,v in fields),npc.tail)
    plugin_bytes=packed(out_header)+group(b'NPC_',0,packed(override))+group(b'IDLE',0,packed(idle))
    output=ROOT/'published'/identifier;output.mkdir(parents=True,exist_ok=True)
    plugin=output/('FAP_'+identifier+'.esp');plugin.write_bytes(plugin_bytes)
    compiler=GAME/'Papyrus Compiler/PapyrusCompiler.exe';base=GAME/'Data/Scripts/Source/Base'
    result=subprocess.run([str(compiler),str(ROOT/'FAPPublishedAnimation.psc'),'-f=Institute_Papyrus_Flags.flg','-i='+str(base),'-o='+str(output)],
        cwd=base,capture_output=True,text=True,timeout=120)
    (output/'papyrus.log').write_text(result.stdout+'\n'+result.stderr)
    if result.returncode or not (output/'FAPPublishedAnimation.pex').is_file():raise RuntimeError('Papyrus compilation failed: '+str(output/'papyrus.log'))
    assert len(list(records(plugin)))==3
    plan={'identifier':identifier,'plugin':str(plugin),'plugin_sha256':digest(plugin),
        'script_sha256':digest(output/'FAPPublishedAnimation.pex'),'source_script_sha256':digest(ROOT/'FAPPublishedAnimation.psc'),
        'masters':masters,'source_plugin':str(source_plugin),
        'source_sha256':digest(source_plugin),'npc':f'{npc_form:08X}','npc_editor_id':npc.editor_id,'idle':identifier+'Idle',
        'idle_form':f'{idle_id:08X}','animation':str(animation),'animation_sha256':digest(animation),'animation_path':path,
        'duration':duration,'repeat_seconds':interval,'repeat':repeat,'destination':destination,
        'scope':'NPC base override affects every instance of this base; unrelated scripts and AI packages are retained',
        'root_motion_behavior':'Extracted data can be published and probed; behavior graph support is not generated',
        'runtime_verified':False}
    (output/'plan.json').write_text(json.dumps(plan,indent=2));return plan

def install(plan):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before publishing animation files')
    if isinstance(plan,(str,Path)):plan=json.loads(Path(plan).read_text())
    if digest(plan['source_plugin'])!=plan['source_sha256'] or digest(plan['animation'])!=plan['animation_sha256']:
        raise ValueError('Source plugin or animation changed; build a new plan')
    if digest(plan['plugin'])!=plan['plugin_sha256']:raise ValueError('Staged plugin changed; build a new plan')
    output=Path(plan['plugin']).parent;target=GAME/'Data'/Path(plan['plugin']).name
    if digest(output/'FAPPublishedAnimation.pex')!=plan['script_sha256'] or digest(ROOT/'FAPPublishedAnimation.psc')!=plan['source_script_sha256']:
        raise ValueError('Publisher script changed; rebuild the plan')
    for other in (ROOT/'published').glob('*/installed.json'):
        previous=json.loads(other.read_text());binding=previous['plan']
        if (other.parent!=output and (GAME/'Data'/Path(binding['plugin']).name).exists()
                and binding['source_plugin'].lower()==plan['source_plugin'].lower() and binding['npc']==plan['npc']):
            raise ValueError('This NPC already has a publisher binding: '+binding['identifier']+'. Update that identifier or roll it back first.')
    registry=output/'installed.json'
    if target.exists():
        if not registry.exists() or digest(target)!=json.loads(registry.read_text())['plugin_sha256']:
            raise ValueError('Published plugin was changed outside this publisher; preserve/review it before updating')
    changes={target:Path(plan['plugin']).read_bytes(),GAME/'Data/Meshes'/plan['animation_path'].replace('\\','/'):Path(plan['animation']).read_bytes(),
        GAME/'Data/Scripts/FAPPublishedAnimation.pex':(output/'FAPPublishedAnimation.pex').read_bytes(),
        GAME/'Data/Scripts/Source/User/FAPPublishedAnimation.psc':(ROOT/'FAPPublishedAnimation.psc').read_bytes()}
    changes.update(enabled_lists(Path.home()/'AppData/Local/Fallout4',target.name,plan['masters']))
    result=transact(changes,label='Publish '+plan['identifier'])
    data={'plugin_sha256':digest(target),'plan':plan,'receipt':result['receipt']}
    registry.write_text(json.dumps(data,indent=2));return data
