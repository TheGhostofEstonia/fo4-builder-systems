"""Open the installed gallery through the enabled Blender add-on and inspect its native dependencies."""
import hashlib
import io
import json
import struct
from pathlib import Path
import bpy
import fo4_effect_workshop as fx

HERE=Path(__file__).resolve().parent
game=HERE.parents[1]
data=game/'Data'
bpy.ops.wm.open_mainfile(filepath=str(HERE/'Examples/EffectGallery.blend'))
assert bpy.ops.fo4fx.export_bundle()=={'FINISHED'}
cfg=bpy.context.scene.fo4fx
fx.native.dependencies(game)
from game_test.plugin_records import records
from ba2_assets import index

archive_names=set()
def texture_names(path):
    with path.open('rb') as f:
        magic,version,kind,count,offset=struct.unpack('<4sI4sIQ',f.read(24))
        assert magic==b'BTDX' and kind==b'DX10'
        f.seek(offset)
        return {f.read(struct.unpack('<H',f.read(2))[0]).decode().replace('\\','/').lower() for _ in range(count)}

for archive in data.glob('Fallout4 - Textures*.ba2'):
    archive_names.update(texture_names(archive))
mesh_names=set(index(data/'Fallout4 - Meshes.ba2')) | set(index(data/'Fallout4 - Animations.ba2'))
tables={r.editor_id:r for r in records(data/'UPTFX_EffectGallery.esp',{b'MSTT',b'EXPL'})}
assert len(tables)==4
stats={}
for scene in bpy.data.scenes:
    cfg=scene.fo4fx
    rec=tables['UPTFX_EffectGallery_'+cfg.effect_name]
    fields=dict(rec.subs())
    assert rec.form_id==0x1000000+cfg.form_id
    if cfg.preset=='EXPLOSION': assert rec.signature==b'EXPL' and fields[b'DATA']==bytes(36)+struct.pack('<f',256)+bytes(44)
    dest=data/'Meshes'/fields[b'MODL'][:-1].decode()
    raw,stock=fx.native.load(game,cfg.preset)
    decoded=type(stock).from_stream(io.BytesIO(dest.read_bytes()))
    neutral={p.name:dict(speed=1,life=1,rate=1,size=1,brightness=1,tint=(1,1,1)) for p in fx.native.layers(stock)}
    assert fx.native.compile_effect(game,cfg.preset,neutral,optimize=False,repair_paths=False)[0]==raw
    folded=0
    for original,b in zip(stock.blocks,decoded.blocks,strict=True):
        assert type(b)==type(original)
        if type(b).__name__=='NiFloatInterpolator' and original.data and not b.data:
            keys=original.data.data.keys
            assert all(k.value==b.value and getattr(k,'forward',0)==getattr(k,'backward',0)==0 for k in keys)
            folded+=1
        if type(b).__name__=='BSEffectShaderProperty':
            for key,typ,args,_ in b._get_filtered_attribute_list(b):
                ref=getattr(b,key)
                if isinstance(ref,str) and ref.lower().endswith('.dds'):
                    assert (data/ref).is_file() or ref.replace('\\','/').lower() in archive_names,ref
        if type(b).__name__=='BSBehaviorGraphExtraData':
            hkx=b.behaviour_graph_file.replace('\\','/').lower()
            assert 'meshes/'+hkx in mesh_names or (data/'Meshes'/hkx).is_file(),hkx
    for p,item in zip(fx.native.layers(decoded),cfg.layers,strict=True):
        assert p.data.bs_max_vertices==item.cap
        if item.dds:
            baked=Path(bpy.path.abspath(item.dds)).read_bytes()
            assert (data/p.shader_property.source_texture).read_bytes()==baked
            assert hashlib.sha256(baked).hexdigest()==Path(p.shader_property.source_texture).stem
            w,h=fx.publish.atlas_dimensions(baked)
            assert w==item.columns*int(cfg.tile) and h==item.rows*int(cfg.tile)
    scaled={k:dict(v,rate=.6,speed=.8,life=1.1) for k,v in neutral.items()}
    modified,_=fx.native.compile_effect(game,cfg.preset,scaled)
    assert modified!=raw
    stats[cfg.preset]=dict(editor_id=rec.editor_id,particle_slots=sum(i.cap for i in cfg.layers),folded=folded,
                           particle_systems=len(cfg.layers))
print(json.dumps(stats,indent=2))
