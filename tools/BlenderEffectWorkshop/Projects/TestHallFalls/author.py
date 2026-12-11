"""Build the spillway spray in Blender and export it on Fallout 4's waterfall rig."""
import math
from pathlib import Path

import bpy
import fo4_effect_workshop as fx

here = Path(__file__).resolve().parent
workshop = here.parents[1]
game = workshop.parents[1]
bpy.ops.wm.read_factory_settings(use_empty=True)
if not hasattr(bpy.types.Scene, 'fo4fx'):
    fx.register()
with bpy.data.libraries.load(str(workshop / 'Examples/EffectGallery.blend')) as (_, dst):
    dst.scenes = ['Waterfall']
scene = dst.scenes[0]
original = bpy.context.window.scene
bpy.context.window.scene = scene
bpy.data.scenes.remove(original)
scene.name = 'Spillway spray'
cfg = scene.fo4fx
cfg.game = str(game)
cfg.output = str(here / 'Build/Data')
cfg.effect_name = 'Spillway'
cfg.bundle = 'TestHallFalls'
cfg.form_id = 2048
cfg.tile = '512'
cfg.start, cfg.end = 1, 8
scene.frame_end = 8
scene.cycles.samples = 32
scene.render.film_transparent = True
scene.render.resolution_x = scene.render.resolution_y = 512

# Give the gallery droplets eight staggered ballistic phases. Fade droplets
# at birth and death so repositioning cannot flash when the atlas wraps.
import random
rng = random.Random(51)
for drop in sorted((o for o in scene.objects if o.type == 'MESH'), key=lambda o: o.name):
    drop.animation_data_clear()
    size = drop.scale.copy()
    phase = rng.random()
    x = rng.triangular(-.55, .55, 0)
    y = rng.uniform(-.26, -.05)
    drift = .58*x + rng.uniform(-.12, .12)
    height = rng.uniform(.25, .79)
    base = rng.uniform(-.64, -.32)
    for frame in range(1, 9):
        t = ((frame-1)/8 + phase) % 1
        drop.location = (x + drift*t, y, base + 4*height*t*(1-t))
        drop.rotation_euler.y = math.atan2(drift, 4*height*(1-2*t))
        drop.scale = size * (.75 * min(1, t*8, (1-t)*8))
        for key in ('location', 'rotation_euler', 'scale'):
            drop.keyframe_insert(key, frame=frame)

# Fine mist behind the sharp droplets. The radial fade keeps every card edge
# transparent; two noise scales break up the veil into drifting pockets.
bpy.ops.mesh.primitive_plane_add(size=2, rotation=(math.pi/2, 0, 0), location=(0,.08,-.13))
card = bpy.context.object
card.name = 'Aerated mist behind droplets'
card.scale = (1.06, .82, 1)
mat = bpy.data.materials.new('Sunlit water mist')
card.data.materials.append(mat)
mat.use_nodes = True
tree = mat.node_tree
nodes = tree.nodes
nodes.clear()
link = tree.links.new
uv = nodes.new('ShaderNodeTexCoord').outputs['UV']

def calc(op, a, b):
    node = nodes.new('ShaderNodeMath')
    node.operation = op
    for socket, value in zip(node.inputs, (a, b)):
        if isinstance(value, (float, int)):
            socket.default_value = value
        else:
            link(value, socket)
    return node.outputs[0]

rad = nodes.new('ShaderNodeVectorMath')
rad.operation = 'DISTANCE'
link(uv, rad.inputs[0])
rad.inputs[1].default_value = (.5,.5,0)
edge = calc('MAXIMUM', 0, calc('SUBTRACT', 1, calc('MULTIPLY', rad.outputs['Value'], 2.12)))
offset = nodes.new('ShaderNodeVectorMath')
offset.operation = 'ADD'
link(uv, offset.inputs[0])
for frame in range(1,9):
    phase = 2*math.pi*(frame-1)/8
    offset.inputs[1].default_value = (.037*math.cos(phase), .048*math.sin(phase), 0)
    offset.inputs[1].keyframe_insert('default_value', frame=frame)
def noise(scale):
    node = nodes.new('ShaderNodeTexNoise')
    link(offset.outputs[0], node.inputs['Vector'])
    node.inputs['Scale'].default_value = scale
    node.inputs['Detail'].default_value = 4
    node.inputs['Distortion'].default_value = .35
    return node.outputs['Fac']
density = calc('MAXIMUM', 0, calc('SUBTRACT', noise(6.5), .32))
opacity = calc('MULTIPLY', calc('MULTIPLY', edge, density), calc('MULTIPLY', noise(28), 3.2))
out = nodes.new('ShaderNodeOutputMaterial')
mix = nodes.new('ShaderNodeMixShader')
emission = nodes.new('ShaderNodeEmission')
emission.inputs['Color'].default_value = (.81,.91,.94,1)
link(opacity, mix.inputs[0])
link(nodes.new('ShaderNodeBsdfTransparent').outputs[0], mix.inputs[1])
link(emission.outputs[0], mix.inputs[2])
link(mix.outputs[0], out.inputs['Surface'])

spray, = cfg.layers
spray.rate = .94
spray.size = .92
_, doc = fx.native.load(game, 'WATERFALL')
layout = fx.native.tiles(fx.native.layers(doc)[0])
dds = fx.atlas.bake(scene, layout, 512, here / 'FXAtlases', game / 'Tools/Elric/texconv.exe', 1, 8)
spray.dds = '//FXAtlases/' + dds.name
scene.frame_set(4)
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(here/'Spillway.blend'), relative_remap=False)
print(fx.publish.export(game, Path(cfg.output), cfg.bundle, [scene]))
