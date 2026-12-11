"""Edit selected FO4 NIF fields while retaining original block IDs and unknown payloads."""
import io
import math
import os
import struct
import sys
from pathlib import Path

PRESETS = {
    'FIRE': ('effects/shaderparticles/fire02smallfxsp', 'MSTT', (-60,-60,-20,60,60,100)),
    'SPARKS': ('effects/sparks01', 'MSTT', (-15,-15,-15,15,15,15)),
    'WATERFALL': ('water/fxwaterfall512x128', 'MSTT', (-101,-291,-644,99,136,17)),
    'EXPLOSION': ('effects/explosiongrenade01', 'EXPL', (-68,-60,0,68,60,64)),
}

# Shared with the Blender panel so older blends can use the new controls
# immediately, without reloading (and clearing) their saved layer settings.
BOX_FAMILIES = {'SPARKS', 'WATERFALL'}


def has_gravity(family, layer):
    return family != 'EXPLOSION' or layer in ('pSmoke', 'pSmallDarkSpots')


def dependencies(game):
    pipeline = Path(game)/'Tools/FalloutAnimationPipeline'
    if not (pipeline/'ba2_assets.py').is_file():
        raise ValueError('Select the Fallout 4 folder containing FalloutAnimationPipeline.')
    if str(pipeline) not in sys.path:
        sys.path.insert(0,str(pipeline))
    try:
        from nifgen.formats.nif import NifFile
    except ImportError:
        base = Path(os.environ['APPDATA'])/'Blender Foundation/Blender'
        for folder in sorted(base.glob('*/scripts/addons/io_scene_niftools/dependencies'),reverse=True):
            if (folder/'nifgen/formats/nif').is_dir():
                sys.path.append(str(folder))
                break
        from nifgen.formats.nif import NifFile
    return NifFile


def load(game,preset):
    codec = dependencies(game)
    from ba2_assets import read_asset
    raw = read_asset(Path(game)/'Data/Fallout4 - Meshes.ba2','meshes/'+PRESETS[preset][0]+'.nif')
    doc = codec.from_stream(io.BytesIO(raw))
    if doc.bs_header.bs_version != 130 or len(doc.roots)!=1:
        raise ValueError('Expected a Fallout 4 single-root NIF.')
    return raw,doc


def kind(obj):
    return type(obj).__name__


def layers(doc):
    return [b for b in doc.blocks if kind(b)=='NiParticleSystem']


def tiles(layer):
    return [tuple(float(getattr(v,k)) for k in 'xyzw') for v in layer.data.subtexture_offsets]


def field(obj,name,doc):
    at = obj.io_start
    for key,typ,args,_ in obj._get_filtered_attribute_list(obj,include_abstract=False):
        length = typ.get_size(getattr(obj,key),doc,*args)
        if key==name:
            return at,length
        at += length
    raise ValueError(f'{kind(obj)} has no serialized field {name}')


def compile_effect(game,preset,settings,scale=1.0,optimize=True,repair_paths=True):
    raw,doc=load(game,preset)
    systems=layers(doc)
    if list(settings)!=[p.name for p in systems]:
        raise ValueError('Layer list differs from the donor. Load its layers again.')
    edits={}
    sizes=list(map(int,doc.block_size))
    indices={b:i for i,b in enumerate(doc.blocks)}
    def put(owner,obj,name,new,old=None):
        at,length=field(obj,name,doc)
        idx=indices[owner]
        if not (owner.io_start<=at and at+length<=owner.io_start+int(doc.block_size[idx])):
            raise ValueError('Field extends beyond its NIF block.')
        if old is not None and raw[at:at+length]!=old:
            raise ValueError('Source field encoding mismatch: '+name)
        if at in edits and edits[at]!=(length,new):
            raise ValueError('Two layers requested different edits to a shared NIF field.')
        if at not in edits:
            sizes[idx]+=len(new)-length
        edits[at]=length,new

    def scalar(owner,obj,name,value):
        if not math.isfinite(value):
            raise ValueError('Non-finite effect parameter.')
        put(owner,obj,name,struct.pack('<f',value),struct.pack('<f',getattr(obj,name)))

    scalar(doc.roots[0],doc.roots[0],'scale',doc.roots[0].scale*scale)
    links={}
    for b in doc.blocks:
        if kind(b)=='NiControllerSequence':
            for link in b.controlled_blocks:
                links.setdefault(link.controller,[]).append(link.interpolator)
    curve_scale={}
    for p in systems:
        opts=settings[p.name]
        e,=[m for m in p.modifiers if kind(m) in ('NiPSysBoxEmitter','NiPSysMeshEmitter','NiPSysSphereEmitter','NiPSysCylinderEmitter')]
        for attr,key in [('speed','speed'),('speed_variation','speed'),('life_span','life'),('life_span_variation','life'),
                         ('initial_radius','size'),('radius_variation','size')]:
            scalar(e,e,attr,getattr(e,attr)*opts[key])
        if opts.get('box') is not None:
            extent = opts['box']
            if kind(e) != 'NiPSysBoxEmitter' or len(extent) != 3 or not all(0 <= v <= 1024 for v in extent):
                raise ValueError('Emission volume needs a box emitter and three extents in 0..1024.')
            for axis, value in zip(('width','height','depth'),extent):
                scalar(e,e,axis,value)
        if opts.get('age_colors') is not None:
            modifier, = (m for m in p.modifiers if kind(m)=='BSPSysSimpleColorModifier')
            for color, rgb in zip(modifier.colors,opts['age_colors'],strict=True):
                if len(rgb)!=3 or not all(0 <= v <= 1 for v in rgb):
                    raise ValueError('Life colors need three RGB values in 0..1.')
                for channel, value in zip('rgb',rgb):
                    scalar(modifier,color,channel,value)
        gravity = opts.get('gravity',1)
        if gravity != 1:
            forces = [m for m in p.modifiers if kind(m)=='NiPSysGravityModifier']
            if not forces or not -4 <= gravity <= 4:
                raise ValueError('Gravity multiplier needs an existing force and a value in -4..4.')
            for force in forces:
                scalar(force,force,'strength',force.strength*gravity)
        shader=p.shader_property
        if shader.name:
            raise ValueError('External shader material requires a separate material edit.')
        scalar(shader,shader,'base_color_scale',shader.base_color_scale*opts['brightness'])
        for c,mult in zip('rgb',opts['tint']):
            scalar(shader,shader.base_color,c,getattr(shader.base_color,c)*mult)
        if path:=opts.get('texture'):
            src=shader.source_texture.encode('ascii')
            dst=path.encode('ascii')
            put(shader,shader,'source_texture',struct.pack('<I',len(dst))+dst,struct.pack('<I',len(src))+src)
        for ctl in doc.blocks:
            if getattr(ctl,'target',None) is not p: continue
            key={'NiPSysEmitterCtlr':'rate','NiPSysEmitterSpeedCtlr':'speed','NiPSysEmitterLifeSpanCtlr':'life'}.get(kind(ctl))
            if not key: continue
            for interp in [ctl.interpolator,*links.get(ctl,[])]:
                if kind(interp)!='NiFloatInterpolator': continue
                factor=opts[key]
                if interp in curve_scale and curve_scale[interp]!=factor:
                    raise ValueError('Conflicting changes to a shared interpolator.')
                curve_scale[interp]=factor

    # The shipped waterfall billboard names WaterFoam.dds, absent from the base
    # archives. Its three adjacent sheets resolve the matching WaterFoam_d.dds.
    if repair_paths and preset=='WATERFALL':
        for shape in doc.blocks:
            if kind(shape)=='BSTriShape' and shape.name=='SprayBillboard:2':
                shader=shape.shader_property
                if shader.source_texture.lower()==r'textures\water\waterfoam.dds':
                    old=shader.source_texture.encode('ascii')
                    new=old[:-4]+b'_d.dds'
                    put(shader,shader,'source_texture',struct.pack('<I',len(new))+new,struct.pack('<I',len(old))+old)
    folded=0
    for interp in doc.blocks:
        if kind(interp)!='NiFloatInterpolator': continue
        factor=curve_scale.get(interp,1.0)
        data=interp.data
        if data is None:
            if factor!=1 and abs(interp.value)<1e30: scalar(interp,interp,'value',interp.value*factor)
            continue
        group=data.data
        keys=list(group.keys)
        constant=(keys and int(group.interpolation) in (1,2,5) and
                  all(k.value==keys[0].value and getattr(k,'forward',0)==0 and getattr(k,'backward',0)==0 for k in keys))
        if optimize and constant:
            scalar(interp,interp,'value',keys[0].value*factor)
            put(interp,interp,'data',struct.pack('<i',-1),struct.pack('<i',indices[data]))
            folded+=1
        else:
            for k in keys:
                for attr,*_ in k._get_filtered_attribute_list(k):
                    if attr in ('value','forward','backward'):
                        scalar(data,k,attr,getattr(k,attr)*factor)
    at,length=field(doc,'block_size',doc)
    fmt='<'+str(len(sizes))+'I'
    if raw[at:at+length]!=struct.pack(fmt,*doc.block_size):
        raise ValueError('Unexpected NIF size table.')
    edits[at]=length,struct.pack(fmt,*sizes)
    out=bytearray(raw)
    for at,(length,new) in sorted(edits.items(),reverse=True):
        out[at:at+length]=new
    check=type(doc).from_stream(io.BytesIO(out))
    if list(map(kind,check.blocks))!=list(map(kind,doc.blocks)) or list(check.block_size)!=sizes:
        raise ValueError('NIF graph validation failed.')
    return bytes(out),dict(systems=len(systems),particle_slots=sum(int(p.data.bs_max_vertices) for p in systems),
                           constant_curves_folded=folded,bytes=len(out))
