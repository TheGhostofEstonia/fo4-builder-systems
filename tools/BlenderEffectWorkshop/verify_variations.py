"""Read back the installed VariationLab example through independent NIF/VMAD readers."""
import io
import math
import sys
import tempfile
from pathlib import Path
import bpy
import fo4_effect_workshop as fx

workshop = Path(__file__).resolve().parent
game = workshop.parents[1]
data = game/'Data'
bpy.ops.wm.open_mainfile(filepath=str(workshop/'Examples/VariationLab.blend'))
codec = fx.native.dependencies(game)
sys.path.insert(0,str(game/'Tools/CKWorldTools'))
from game_test.plugin_records import records
from quest_native_records import decode_vmad

plugin = data/'UPTFX_VariationLab.esp'
rs = {r.editor_id:r for r in records(plugin)}
assert len(rs)==5
assert {s.name for s in bpy.data.scenes}=={'RibbonSparks','IonFlash','CinderAftershock'}
for scene in bpy.data.scenes:
    cfg=scene.fo4fx
    rec=rs['UPTFX_VariationLab_'+cfg.effect_name]
    assert rec.form_id==0x01000000|cfg.form_id
    _,stock=fx.native.load(game,cfg.preset)
    decoded=codec.from_stream(io.BytesIO((data/'Meshes'/dict(rec.subs())[b'MODL'][:-1].decode()).read_bytes()))
    for p,original,layer in zip(fx.native.layers(decoded),fx.native.layers(stock),cfg.layers,strict=True):
        assert p.data.bs_max_vertices==original.data.bs_max_vertices
        for mod,old in zip(p.modifiers,original.modifiers,strict=True):
            kind=fx.native.kind(mod)
            if kind=='NiPSysGravityModifier':
                assert math.isclose(mod.strength,old.strength*layer.gravity,rel_tol=1e-6)
            if kind=='NiPSysBoxEmitter':
                assert (mod.width,mod.height,mod.depth)==tuple(layer.box)
            if kind=='BSPSysSimpleColorModifier':
                for key,color,baseline in zip(('birth','middle','death'),mod.colors,old.colors,strict=True):
                    assert (color.r,color.g,color.b)==tuple(getattr(layer,key))
                    assert color.a==baseline.a
cue=rs['UPTFX_VariationLab_Cue']
script,=decode_vmad(dict(cue.subs())[b'VMAD'])['scripts']
assert script['name']=='UPTFXTimedCue'
props={p['name']:p['value'] for p in script['properties']}
assert props['Bursts']==[{'form':rs['UPTFX_VariationLab_'+name].form_id,'alias':-1}
                        for name in ('IonFlash','CinderAftershock')]
assert props['Delays'][0]==0 and math.isclose(props['Delays'][1],.85,rel_tol=1e-6)
assert (data/'Scripts/UPTFXTimedCue.pex').read_bytes()==(workshop/'Runtime/UPTFXTimedCue.pex').read_bytes()
with tempfile.TemporaryDirectory() as tmp:
    out=Path(tmp)
    scenes=list(bpy.data.scenes)
    fx.publish.export(game,out,'VariationLab',scenes)
    assert (out/plugin.name).read_bytes()==plugin.read_bytes()
    after=bpy.data.scenes['CinderAftershock']
    after.fo4fx.cue_order=1
    try:
        fx.publish.export(game,out,'VariationLab',scenes)
    except ValueError as exc:
        assert 'same cue order' in str(exc)
    else:
        raise AssertionError('Conflicting sequence order accepted')
    assert (out/plugin.name).read_bytes()==plugin.read_bytes()
    names=('RibbonSparks','IonFlash','CinderAftershock')
    for i,(name,start) in enumerate(zip(names,(0,1.25,1.25)),1):
        cfg=bpy.data.scenes[name].fo4fx
        cfg.cue_order=i
        cfg.cue_timeline=True
        cfg.cue_start=start
        cfg.cue_duration=4 if i==1 else 2
    bpy.context.scene.fo4fx.output=tmp
    assert bpy.ops.fo4fx.export_bundle()=={'FINISHED'}
    button=next(r for r in records(out/plugin.name,{b'ACTI'}))
    script,=decode_vmad(dict(button.subs())[b'VMAD'])['scripts']
    props={p['name']:p['value'] for p in script['properties']}
    assert props['Starts']==[0,1.25,1.25] and props['Durations']==[4,2,2]
    assert [entry['form'] for entry in props['Effects']]==[rs['UPTFX_VariationLab_'+name].form_id for name in names]
print('PASS: native variation settings, legacy cue, repeat export, conflict handling and overlapping cue export.')
