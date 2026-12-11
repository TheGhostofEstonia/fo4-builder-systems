"""Bake a rolling fireball and flying embers into the workshop's one-shot rig."""
import math
from pathlib import Path
import bpy
import fo4_effect_workshop as fx

here = Path(__file__).resolve().parent
game = here.parents[3]
bpy.ops.wm.read_factory_settings(use_empty=True)
if not hasattr(bpy.types.Scene, 'fo4fx'):
    fx.register()
original = bpy.context.window.scene
with bpy.data.libraries.load(str(here.parents[1] / 'Examples/EffectGallery.blend')) as (_, dst):
    dst.scenes = ['Explosion', 'Sparks']
scene, embers = dst.scenes
bpy.context.window.scene = scene
bpy.data.scenes.remove(original)
scene.name = 'Fireball and trailing soot'
embers.name = 'Incandescent fragments'
cfg = scene.fo4fx
cfg.game = str(game)
cfg.output = str(here/'Build/Data')
cfg.effect_name = 'RollingBurst'
cfg.bundle = 'TestHallBlast'
cfg.form_id = 2048
cfg.tile = '512'
cfg.start, cfg.end = 1, 24
cfg.scale = 1.6
source = next(o for o in scene.objects if o.type == 'MESH')
original_mat = source.data.materials[0]
scene.camera.data.ortho_scale = 2.5
scene.cycles.samples = 32
# Three overlapping lobes expand at different speeds, rise, then cool.
for i, (x, y, z, radius) in enumerate([(0,.1,.15,.93),(-.39,-.06,-.18,.61),(.38,-.16,-.08,.64)]):
    ob = source if i == 0 else source.copy()
    if i:
        scene.collection.objects.link(ob)
    ob.name = ['Rising core','Left billow','Right billow'][i]
    mat = original_mat.copy()
    ob.material_slots[0].link = 'OBJECT'
    ob.material_slots[0].material = mat
    tree = mat.node_tree
    tree.animation_data_clear()
    noise = next(n for n in tree.nodes if n.type == 'TEX_NOISE')
    volume = next(n for n in tree.nodes if n.type == 'PRINCIPLED_VOLUME')
    strength = volume.inputs['Emission Strength'].links[0].from_node.inputs[1]
    for f, growth, height, heat in [(1,.53,-.19,22),(7,.89,-.06,15),(15,.99,.05,7),(24,1.05,.14,1.3)]:
        ob.location = (x*growth,y,z+height)
        ob.scale = (radius*growth,radius*.84*growth,radius*.91*growth)
        ob.keyframe_insert('location',frame=f)
        ob.keyframe_insert('scale',frame=f)
        strength.default_value = heat
        strength.keyframe_insert('default_value',frame=f)
        noise.inputs['W'].default_value = i*1.1 + f*.037
        noise.inputs['W'].keyframe_insert('default_value',frame=f)

layers = {layer.name:layer for layer in cfg.layers}
for layer in layers.values():
    layer.dds = ''
layers['pSmallDarkSpots'].brightness = 1.8
layers['pSmallDarkSpots'].life = 1.12
layers['pSmallDarkSpots'].speed = 1.15
layers['pSmoke'].life = 1.25
layers['pSmoke'].size = 1.14
_, doc = fx.native.load(game,'EXPLOSION')
systems = {s.name:s for s in fx.native.layers(doc)}
for key, source_scene, tile, end in [('pFireBall',scene,512,24),('pSmallDarkSpots',embers,256,30)]:
    path = fx.atlas.bake(source_scene,fx.native.tiles(systems[key]),tile,here/'FXAtlases',
                         game/'Tools/Elric/texconv.exe',1,end)
    layers[key].dds = '//FXAtlases/'+path.name
# The fast hot-gas layer and the longer, 64-frame smoke layer keep their native atlases.
scene.frame_set(9)
scene.frame_end = 24
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(here/'RollingBurst.blend'),relative_remap=False)
print(fx.publish.export(game,Path(cfg.output),cfg.bundle,[scene]))
