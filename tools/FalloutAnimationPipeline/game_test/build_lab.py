"""Build an isolated, vanilla-mastered animation test cell and compile its script.

Only writes inside game_test/staging. Installation is a separate explicit step.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import shutil
from pathlib import Path
import struct
import subprocess
from plugin_records import Record, records, sub, packed, group, zstr, replace_subs

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[2]
TAIL = b'\0\0\0\0\x83\0\0\0'
CELL, NPC, IDLE = 0x01000800, 0x01000801, 0x01000802
ACTOR, MARKER = 0x01000803, 0x01000804
DANCER, DANCE_IDLE, DANCER_REF = 0x01000805, 0x01000806, 0x01000807
ANIMATION = r'Actors\Character\Animations\FAPLab\FAPDemo.hkx'
DANCE_ANIMATION = r'Actors\Character\Animations\FAPLab\FAPDance.hkx'


def i32(value):
    return struct.pack('<I', value)


def rec(sig, form_id, subs, flags=0):
    return Record(sig.encode(), form_id, flags,
                  b''.join(sub(k, v) for k, v in subs), TAIL)


def vmad(script='FAPLabNPC', property_name='DemoIdle', idle_id=IDLE):
    def string(value):
        value = value.encode()
        return struct.pack('<H', len(value)) + value
    # VMAD v6, object format 2; object value: unused, alias (-1), FormID.
    return (struct.pack('<HHH', 6, 2, 1) + string(script) + b'\0' +
            struct.pack('<H', 1) + string(property_name) + b'\x01\x01' +
            struct.pack('<HhI', 0, -1, idle_id))


def build(game, output):
    needed_ids = {0x1F7A9, 0x1BF0AE, 0x1BF0AB, 0x491C5, 0x4A5C1, 0x517B0, 0x32}
    found = {r.form_id: r for r in records(game/'Data/Fallout4.esm',
             {b'CELL', b'NPC_', b'STAT', b'LIGH'}) if r.form_id in needed_ids}
    if set(found) != needed_ids:
        raise ValueError('Installed vanilla record templates are incomplete')
    inspection = []
    for r in found.values():
        inspection.append({'signature': r.signature.decode(), 'form_id': f'{r.form_id:08X}',
                           'editor_id': r.editor_id,
                           'subrecords': [{'signature': s.decode(), 'hex': d.hex()} for s,d in r.subs()]})
    # Generate the loose-file IDLE schema observed in the installed pose plugin.
    # No pose, animation, or third-party record content is copied into this mod.
    idle = rec('IDLE', IDLE, [('EDID', zstr('FAPDemoIdle')),
        ('DNAM', zstr(r'Actors\Character\Behaviors\RaiderRootBehavior.hkx')),
        ('ENAM', zstr('dyn_ActivationLoop')), ('ANAM', b'\0'*8),
        ('DATA', bytes.fromhex('ffff01000000')), ('GNAM', zstr(ANIMATION))])
    dance_idle = rec('IDLE', DANCE_IDLE, [('EDID', zstr('FAPDanceIdle')),
        ('DNAM', zstr(r'Actors\Character\Behaviors\RaiderRootBehavior.hkx')),
        ('ENAM', zstr('dyn_ActivationLoop')), ('ANAM', b'\0'*8),
        ('DATA', bytes.fromhex('ffff01000000')), ('GNAM', zstr(DANCE_ANIMATION))])
    npc_source = found[0x1BF0AE]
    acbs = bytearray(dict(npc_source.subs())[b'ACBS'])
    struct.pack_into('<I', acbs, 0, 0x12)  # Auto-calc stats, essential; nonunique male.
    struct.pack_into('<H', acbs, 6, 1)     # Fixed level 1.
    struct.pack_into('<H', acbs, 14, 0)    # No inherited template categories.
    npc = Record(b'NPC_', NPC, 0, replace_subs(npc_source, {
        b'EDID': zstr('FAPLabActor'), b'FULL': zstr('Animation Test Actor'),
        b'VMAD': vmad(), b'ACBS': bytes(acbs),
        b'AIDT': b'\0' + dict(npc_source.subs())[b'AIDT'][1:]},
        remove=(b'PKID', b'SNAM', b'COCT', b'CNTO')), TAIL)
    female_source = found[0x1BF0AB]  # Vanilla EncMinutemenFaceF01, including outfit and head parts.
    female_acbs = bytearray(dict(female_source.subs())[b'ACBS'])
    struct.pack_into('<I', female_acbs, 0, 0x13)  # Female, essential, auto-calc.
    struct.pack_into('<H', female_acbs, 6, 1)
    struct.pack_into('<H', female_acbs, 14, 0)
    dancer = Record(b'NPC_', DANCER, 0, replace_subs(female_source, {
        b'EDID': zstr('FAPLabDancer'), b'FULL': zstr('Dance Test Actor'),
        b'VMAD': vmad('FAPLabDancer','DanceIdle',DANCE_IDLE), b'ACBS': bytes(female_acbs),
        b'AIDT': b'\0' + dict(female_source.subs())[b'AIDT'][1:]},
        remove=(b'PKID', b'SNAM', b'COCT', b'CNTO')), TAIL)
    # Preserve vanilla lighting structure, replacing localization with a plain name.
    cell_source = found[0x1F7A9]
    cell = Record(b'CELL', CELL, 0, replace_subs(cell_source, {
        b'EDID': zstr('FAPAnimationLab'), b'FULL': zstr('Fallout Animation Lab')},
        remove=(b'XPRI',)), TAIL)
    actor = rec('ACHR', ACTOR, [('EDID', zstr('FAPLabActorRef')), ('NAME', i32(NPC)),
        ('DATA', struct.pack('<6f', 0, 100, 4, 0, 0, math.pi))], flags=0x400)
    dancer_ref = rec('ACHR', DANCER_REF, [('EDID', zstr('FAPLabDancerRef')), ('NAME', i32(DANCER)),
        ('DATA', struct.pack('<6f', 170, 100, 4, 0, 0, math.pi))], flags=0x400)
    marker = rec('REFR', MARKER, [('EDID', zstr('FAPLabCOCMarker')), ('NAME', i32(0x32)),
        ('DATA', struct.pack('<6f', 0, -350, 16, 0, 0, 0))], flags=0x400)
    references = []
    placements = []
    next_id = 0x01000810
    def place(base, xyz, rot=(0,0,0), tag=''):
        nonlocal next_id
        reference = rec('REFR', next_id, [('EDID', zstr(f'FAPLab{tag}{next_id&0xffffff:X}')),
            ('NAME', i32(base)), ('DATA', struct.pack('<6f', *xyz, *rot))])
        references.append(reference)
        placements.append({'form_id': f'{next_id:08X}', 'base': f'{base:08X}', 'position':xyz,'rotation':rot})
        next_id += 1
    for x in (-768,-256,256,768):
        for y in (-768,-256,256,768):
            place(0x491C5, (x,y,0), tag='Floor')
            place(0x491C5, (x,y,224), (math.pi,0,0), tag='Ceiling')
    for coordinate in range(-896, 897, 256):
        place(0x4A5C1, (coordinate, 928,0), tag='NorthWall')
        place(0x4A5C1, (coordinate,-928,0), (0,0,math.pi), 'SouthWall')
        place(0x4A5C1, (928,coordinate,0), (0,0,-math.pi/2), 'EastWall')
        place(0x4A5C1, (-928,coordinate,0), (0,0,math.pi/2), 'WestWall')
    for x,y in ((-512,-512),(512,-512),(-512,512),(512,512),(0,0)):
        place(0x517B0, (x,y,170), tag='Light')
    # Reuse CK visibility only when all static placements and CELL settings are identical.
    # Dynamic NPC additions do not change the room's occlusion geometry.
    visibility_source = None
    installed = game/'Data/FAPAnimationLab.esp'
    if installed.is_file():
        previous = list(records(installed))
        previous_cell = next((r for r in previous if r.form_id==CELL and r.signature==b'CELL'),None)
        previous_static = {r.form_id:packed(r) for r in previous if r.form_id>=0x01000810}
        current_static = {r.form_id:packed(r) for r in references}
        if (previous_cell and previous_static==current_static and
                replace_subs(previous_cell,{},remove=(b'VISI',b'XPRI'))==cell.payload):
            fields={s:d for s,d in previous_cell.subs() if s in (b'VISI',b'XPRI')}
            vis=game/'Data/Vis/FAPAnimationLab.esp/00000800.uvd'
            if set(fields)=={b'VISI',b'XPRI'} and vis.is_file():
                cell.payload=replace_subs(cell,fields)
                target=output/'Vis/FAPAnimationLab.esp/00000800.uvd'
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(vis,target)
                visibility_source={'plugin_sha256':hashlib.sha256(installed.read_bytes()).hexdigest(),
                    'uvd_sha256':hashlib.sha256(vis.read_bytes()).hexdigest(),
                    'reason':'Identical static geometry and CELL settings; only a dynamic NPC was added'}
    persistent = group(i32(CELL), 8, packed(actor)+packed(marker)+packed(dancer_ref))
    temporary = group(i32(CELL), 9, b''.join(packed(r) for r in references))
    children = group(i32(CELL), 6, persistent+temporary)
    cell_subblock = group(i32((CELL & 0xffffff)//10 % 10), 3, packed(cell)+children)
    cell_block = group(i32((CELL & 0xffffff)%10), 2, cell_subblock)
    body = group(b'NPC_',0,packed(npc)+packed(dancer))+group(b'IDLE',0,packed(idle)+packed(dance_idle))+group(b'CELL',0,cell_block)
    record_count = 8+len(references)
    header = rec('TES4', 0, [('HEDR', struct.pack('<fII',1.0,record_count,next_id&0xffffff)),
        ('CNAM',zstr('Fallout Animation Pipeline')), ('SNAM',zstr('Isolated animation playback test lab')),
        ('MAST',zstr('Fallout4.esm')),('DATA',b'\0'*8),('INTV',i32(1))])
    output.mkdir(parents=True, exist_ok=True)
    plugin = output/'FAPAnimationLab.esp'
    plugin.write_bytes(packed(header)+body)
    readback = list(records(plugin))
    if len(readback)-1 != record_count:
        raise ValueError('Record count mismatch')
    if any(r.form_id>>24 != 1 for r in readback[1:]):
        raise ValueError('Output contains unexpected master override')
    for r in readback:
        r.subs()
    manifest = {'plugin':str(plugin),'sha256':hashlib.sha256(plugin.read_bytes()).hexdigest(),
        'masters':['Fallout4.esm'], 'coc':'coc FAPAnimationLab', 'animation_path':ANIMATION,
        'records':record_count, 'cell':'01000800','npc_base':'01000801','idle':'01000802',
        'npc_reference':'01000803','coc_marker':'01000804', 'placements':placements,
        'dancer':{'npc_base':'01000805','idle':'01000806','npc_reference':'01000807',
                  'animation_path':DANCE_ANIMATION,'script':'FAPLabDancer.pex','female':True,
                  'position':[170,100,4],'replay_seconds':8.0},
        'preserved_ck_visibility':visibility_source,
        'script':'FAPLabNPC.pex',
        'validation':'structural record and subrecord round trip passed; CK and runtime pending',
        'limitations':['No navmesh; actor remains on its test stage.','No runtime playback observation yet.',
          'The dynamic idle request uses the existing human RaiderRootBehavior event dyn_ActivationLoop.',
          'PlayIdle success means graph accepted the request; visual correctness requires observing the NPC.']}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (output/'source-record-inspection.json').write_text(json.dumps(inspection,indent=2)+'\n')
    pose_plugin = game/'Data/KziitdAnimationPoses.esp'
    if pose_plugin.exists():
        observed_idle = next(records(pose_plugin, {b'IDLE'}))
        (output/'loose-idle-evidence.json').write_text(json.dumps({
            'source':str(pose_plugin),'sha256':hashlib.sha256(pose_plugin.read_bytes()).hexdigest(),
            'record':f'{observed_idle.form_id:08X}',
            'observed_subrecords':[{ 'signature':s.decode(),'hex':d.hex()} for s,d in observed_idle.subs()],
            'use':'Only the record field schema and dynamic event name informed this builder. No animation content copied.'
        },indent=2)+'\n')
    return manifest


def compile_script(game, output):
    logs=[]
    for script in ('FAPLabNPC','FAPLabDancer'):
        command = [str(game/'Papyrus Compiler/PapyrusCompiler.exe'),str(HERE/(script+'.psc')),
            '-f=Institute_Papyrus_Flags.flg', '-i='+str(game/'Data/Scripts/Source/Base'),
            '-o='+str(output)]
        result = subprocess.run(command, cwd=game/'Data/Scripts/Source/Base',
                                capture_output=True,text=True,timeout=120)
        logs.append(result.stdout+'\n'+result.stderr)
        (output/'papyrus-compile.log').write_text('\n'.join(logs))
        if result.returncode or not (output/(script+'.pex')).exists():
            raise RuntimeError('Papyrus compilation failed. See staging/papyrus-compile.log')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--game',type=Path,default=GAME)
    parser.add_argument('--output',type=Path,default=HERE/'staging')
    parser.add_argument('--skip-compile',action='store_true')
    args=parser.parse_args()
    manifest=build(args.game,args.output)
    if not args.skip_compile:
        compile_script(args.game,args.output)
    print(json.dumps({k:v for k,v in manifest.items() if k!='placements'},indent=2))
