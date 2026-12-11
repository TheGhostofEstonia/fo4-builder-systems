"""Author and bake the test-hall campfire with the installed Blender workshop."""
import math
from pathlib import Path
import bpy
import fo4_effect_workshop as fx

here=Path(__file__).resolve().parent
workshop=here.parents[1]
game=workshop.parents[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
if not hasattr(bpy.types.Scene,'fo4fx'): fx.register()
with bpy.data.libraries.load(str(workshop/'Examples/EffectGallery.blend')) as (src,dst):
    dst.scenes=['Fire']
scene=dst.scenes[0]
original=bpy.context.window.scene
bpy.context.window.scene=scene
bpy.data.scenes.remove(original)
scene.name='Test Hall • Wood Fire'
cfg=scene.fo4fx
cfg.game=str(game)
cfg.output=str(here/'Build/Data')
cfg.effect_name='SplitLogFire'
cfg.bundle='TestHall'
cfg.form_id=2048
cfg.tile='512'
cfg.start,cfg.end=1,24
scene.frame_end=24
scene.render.resolution_x=scene.render.resolution_y=512
scene.cycles.samples=32
scene.camera.data.ortho_scale=2.65
scene.camera.location.z=.10
source=next(o for o in scene.objects if o.type=='MESH')
# Break up the flame silhouette with three separately moving tongues.
for i,(x,z,width,height,lean,offset) in enumerate([
    (-.40,-.28,.53,.74,-.20,.55),(.12,.06,.65,1.10,.14,1.35),(.48,-.42,.37,.57,.30,2.60)]):
    ob=source if i==0 else source.copy()
    if i: scene.collection.objects.link(ob)
    ob.name=['Windward tongue','Main flame','Leeward tongue'][i]
    ob.location=(x,.12*i,z)
    ob.scale=(width,1,height)
    ob.rotation_euler.y=lean
    mat=source.data.materials[0].copy()
    ob.material_slots[0].link='OBJECT'
    ob.material_slots[0].material=mat
    mat.name=ob.name+' • heat front'
    tree=mat.node_tree
    tree.animation_data_clear()
    noise=next(n for n in tree.nodes if n.type=='TEX_NOISE')
    noise.inputs['Distortion'].default_value=1.2
    # Trace a closed orbit in noise space. The native atlas wraps cleanly
    # from sample seven to zero without duplicating an endpoint tile.
    coord=next(n for n in tree.nodes if n.type=='TEX_COORD')
    stretch=next(n for n in tree.nodes if n.type=='VECT_MATH' and n.operation=='MULTIPLY')
    drift=tree.nodes.new('ShaderNodeVectorMath')
    drift.operation='ADD'
    drift.location=(stretch.location.x-60,stretch.location.y+250)
    tree.links.new(coord.outputs['Generated'],drift.inputs[0])
    tree.links.new(drift.outputs[0],stretch.inputs[0])
    # Dissolve all four card edges before the three flame fronts overlap.
    separate=next(n for n in tree.nodes if n.type=='SEPXYZ')
    mix=next(n for n in tree.nodes if n.type=='MIX_SHADER')
    opacity=mix.inputs[0].links[0].from_socket
    for axis in ('X','Z'):
        fade=tree.nodes.new('ShaderNodeValToRGB')
        fade.label=axis+' soft silhouette'
        ramp=fade.color_ramp
        ramp.elements[0].color=(0,0,0,1)
        ramp.elements[1].color=(0,0,0,1)
        ramp.elements.new(.15).color=(1,1,1,1)
        ramp.elements.new(.85).color=(1,1,1,1)
        ramp.interpolation='EASE'
        tree.links.new(separate.outputs[axis],fade.inputs[0])
        multiply=tree.nodes.new('ShaderNodeMath')
        multiply.operation='MULTIPLY'
        tree.links.new(opacity,multiply.inputs[0])
        tree.links.new(fade.outputs[0],multiply.inputs[1])
        opacity=multiply.outputs[0]
    tree.links.new(opacity,mix.inputs[0])
    for f in range(1,25):
        phase=2*math.pi*(f-1)/23*7/8+offset
        noise.inputs['W'].default_value=offset+.36*math.cos(phase)
        drift.inputs[1].default_value=(.03*math.sin(phase),0,.14*math.sin(phase))
        drift.inputs[1].keyframe_insert('default_value',frame=f)
        noise.inputs['W'].keyframe_insert('default_value',frame=f)
flame,bits=cfg.layers
flame.rate=.78
flame.size=1.18
flame.speed=.85
flame.life=1.1
bits.rate=.36
bits.size=.78
bits.life=1.25
bits.speed=.88
_,doc=fx.native.load(game,'FIRE')
uv=fx.native.tiles(fx.native.layers(doc)[0])
dds=fx.atlas.bake(scene,uv,512,here/'FXAtlases',game/'Tools/Elric/texconv.exe',cfg.start,cfg.end)
flame.dds='//FXAtlases/'+dds.name
bits.dds=''
scene.frame_set(9)
scene.render.filepath=str(here/'FlameSource.png')
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGBA'
bpy.ops.render.render(scene=scene.name,write_still=True)
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(here/'SplitLogFire.blend'),relative_remap=False)
print(fx.publish.export(game,Path(cfg.output),cfg.bundle,[scene]))
