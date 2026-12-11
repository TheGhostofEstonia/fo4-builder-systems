"""Produce a CK library with stable local FormIDs and publish its loose assets as a transaction."""
import hashlib
import json
import math
import msvcrt
import re
import struct
from pathlib import Path

import bpy
from . import native


def identifier(value):
    if Path(value+'.nif').is_reserved():
        raise ValueError('Reserved Windows filename: '+value)
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,48}',value):
        raise ValueError('Use 1–49 letters, digits or underscores, starting with a letter.')
    return value


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atlas_dimensions(data):
    """Allow one 2D BC-compressed image with a complete declared mip payload."""
    if len(data)<128 or data[:4]!=b'DDS ' or struct.unpack_from('<I',data,4)[0]!=124:
        raise ValueError('Invalid DDS header.')
    h,w,_,depth,mips=struct.unpack_from('<5I',data,12)
    if not w or not h or max(w,h)>16384 or depth>1 or struct.unpack_from('<I',data,112)[0]:
        raise ValueError('Use a single 2D DDS atlas, up to 16384 pixels.')
    fourcc=data[84:88]
    start=128
    if fourcc==b'DX10' and len(data)>=148:
        fmt,dimension,misc,count,_=struct.unpack_from('<5I',data,128)
        if dimension!=3 or misc&4 or count!=1 or fmt not in (71,72,74,75,77,78,98,99):
            raise ValueError('Expected a 2D BC1/2/3/7 color atlas.')
        stride=8 if fmt in (71,72) else 16
        start=148
    elif fourcc in (b'DXT1',b'DXT3',b'DXT5'):
        stride=8 if fourcc==b'DXT1' else 16
    else: raise ValueError('Use BC1, BC2, BC3 or BC7 DDS.')
    if mips>max(w,h).bit_length(): raise ValueError('Invalid DDS mip count.')
    size=sum(max(1,((w>>i)+3)//4)*max(1,((h>>i)+3)//4)*stride for i in range(max(1,mips)))
    if len(data)!=start+size: raise ValueError('DDS pixel payload differs from its declared dimensions.')
    return w,h


def cue_record(game, bundle, steps, tail, starts=None):
    from game_test.plugin_records import Record, records, sub, zstr
    from .cue import sequence
    bindings=sequence(steps,starts=starts)
    donor=next(r for r in records(game/'Data/Fallout4.esm',{b'ACTI'}) if r.form_id==0x65f71)
    fields=dict(donor.subs())
    payload=(sub('EDID',zstr(bundle+'_Cue'))+sub('VMAD',bindings)+sub('OBND',fields[b'OBND'])+
             sub('FULL',zstr('Effect Cue'))+sub('MODL',fields[b'MODL'])+sub('MODT',fields[b'MODT'])+
             sub('PNAM',fields[b'PNAM'])+sub('ATTX',zstr('Play'))+sub('FNAM',bytes(2)))
    return Record(b'ACTI',0x01000fff,0,payload,tail)


def export(game,data,bundle,scenes):
    game,data=Path(game).resolve(),Path(data).resolve()
    native.dependencies(game)
    from game_test.plugin_records import Record,group,packed,sub,zstr
    from installation import transact
    bundle='UPTFX_'+identifier(bundle)
    changes,report,groups,ids,names={},{},{},set(),set()
    steps=[]
    timeline={}
    tail=bytes.fromhex('0000000083000000')
    for scene in scenes:
        cfg=scene.fo4fx
        name=bundle+'_'+identifier(cfg.effect_name)
        if cfg.form_id in ids or name.lower() in names:
            raise ValueError('Each included scene needs a unique Effect ID and local FormID.')
        ids.add(cfg.form_id)
        names.add(name.lower())
        settings={}
        for layer in cfg.layers:
            opts={key:getattr(layer,key) for key in ('speed','size','rate','life','brightness','tint')}
            opts['gravity']=layer.gravity
            if layer.custom_box:
                opts['box']=tuple(layer.box)
            if layer.custom_colors:
                opts['age_colors']=[tuple(getattr(layer,k)) for k in ('birth','middle','death')]
            if layer.dds:
                source=Path(bpy.path.abspath(layer.dds))
                if source.stat().st_size>128*1024*1024: raise ValueError('Atlas exceeds 128 MiB.')
                image=source.read_bytes()
                width,height=atlas_dimensions(image)
                if width<1 or height<1 or width*layer.rows!=height*layer.columns:
                    raise ValueError('DDS aspect ratio differs from the native tile layout: '+layer.name)
                path='Textures/UPTFX/'+sha(image)+'.dds'
                changes[data/path]=image
                opts['texture']=path.replace('/','\\')
            settings[layer.name]=opts
        model,stats=native.compile_effect(game,cfg.preset,settings,cfg.scale,cfg.optimize)
        path=bundle+'\\'+identifier(cfg.effect_name)+'.nif'
        changes[data/'Meshes'/path]=model
        _,sig,bounds=native.PRESETS[cfg.preset]
        # A local emitter may be rotated. A half-diagonal margin covers
        # the new box along any model axis for CK selection and framing.
        margin=max((math.hypot(*o['box'])/2 for o in settings.values() if 'box' in o),default=0)
        box=struct.pack('<6h',*(max(-32768,min(32767,round((x+(-margin if i<3 else margin))*cfg.scale)))
                                for i,x in enumerate(bounds)))
        fields=sub('EDID',zstr(name))+sub('OBND',box)+sub('MODL',zstr(path))
        # Fallout suppresses even the visual burst when Outer Radius is zero.
        # The stock grenade shell uses 256. Leave damage and force at zero.
        fields+=sub('DATA',bytes(36)+struct.pack('<f',256)+bytes(44) if sig=='EXPL' else b'\x01')
        sig=sig.encode()
        groups.setdefault(sig,[]).append((cfg.form_id,packed(Record(sig,0x01000000|cfg.form_id,0,fields,tail))))
        report[name]=dict(stats,record=sig.decode(),local_id=f'{cfg.form_id:06X}',model=path)
        if cfg.cue_order:
            if cfg.cue_timeline:
                timeline[cfg.cue_order]=cfg.cue_start
            steps.append((cfg.cue_order,0x01000000|cfg.form_id,cfg.cue_delay,None if sig==b'EXPL' and not cfg.cue_timeline else cfg.cue_duration))
    if not ids: raise ValueError('Add at least one effect scene first.')
    if steps:
        if 0xfff in ids or (bundle+'_Cue').lower() in names:
            raise ValueError('A timed cue reserves local ID 4095 and Effect ID Cue.')
        starts=[timeline.get(s[0]) for s in sorted(steps)] if timeline else None
        cue=cue_record(game,bundle,steps,tail,starts)
        ids.add(0xfff)
        groups[b'ACTI']=[(0xfff,packed(cue))]
        runtime=game/'Tools/BlenderEffectWorkshop/Runtime'
        pex=(runtime/'UPTFXTimedCue.pex').read_bytes()
        if pex[:4]!=bytes.fromhex('dec057fa'):
            raise ValueError('Missing or invalid timed cue script.')
        changes[data/'Scripts/UPTFXTimedCue.pex']=pex
        changes[data/'Scripts/Source/User/UPTFXTimedCue.psc']=(runtime/'UPTFXTimedCue.psc').read_bytes()
        report[cue.editor_id]=dict(record='ACTI',local_id='000FFF',steps=len(steps))
    header=sub('HEDR',struct.pack('<fII',1.0,len(ids),max(ids)+1))+sub('CNAM',zstr('UPT Blender Effect Workshop'))
    header+=sub('MAST',zstr('Fallout4.esm'))+sub('DATA',bytes(8))
    esp=packed(Record(b'TES4',0,0,header,tail))+b''.join(group(s,0,b''.join(v for _,v in sorted(rs))) for s,rs in sorted(groups.items()))
    changes[data/(bundle+'.esp')]=esp
    history=game/'Tools/BlenderEffectWorkshop/exports'/sha(str(data).casefold().encode())[:16]/bundle
    manifest=history/'current.json'
    history.mkdir(parents=True,exist_ok=True)
    # Serialize separate Blender sessions publishing into the same Data folder.
    with (history.parent/'publish.lock').open('a+b') as lock:
        lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc: raise ValueError('Another export is publishing into this Data folder.') from exc
        previous=json.loads(manifest.read_text()) if manifest.exists() else {}
        for p,b in changes.items():
            if not p.resolve().is_relative_to(data): raise ValueError('Destination escapes the export directory.')
            if p.exists() and p.read_bytes()!=b and previous.get(str(p))!=sha(p.read_bytes()):
                raise ValueError('Foreign or edited output; choose a different bundle name: '+str(p))
        changes[manifest]=json.dumps({str(p):sha(b) for p,b in changes.items()},indent=2,sort_keys=True).encode()
        changes={p:b for p,b in changes.items() if not p.exists() or p.read_bytes()!=b}
        receipt=transact(changes,history=history,label='Publish '+bundle)['receipt'] if changes else None
    return dict(plugin=str(data/(bundle+'.esp')),effects=report,receipt=receipt)
