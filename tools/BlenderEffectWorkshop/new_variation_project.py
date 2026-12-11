"""Starter project opened in a separate Blender process by the CK menu."""
from pathlib import Path
import uuid

import bpy
import fo4_effect_workshop as fx

workshop = Path(__file__).resolve().parent
game = workshop.parents[1]


def create(bundle):
    if bpy.data.filepath or bpy.data.is_dirty:
        raise RuntimeError('Open this starter in a fresh Blender session.')
    if not hasattr(bpy.types.Scene,'fo4fx'):
        fx.register()
    original = bpy.context.window.scene
    with bpy.data.libraries.load(str(workshop/'Examples/EffectGallery.blend')) as (_, dst):
        dst.scenes = ['Sparks','Explosion']
    ribbon, flash = dst.scenes
    for scene, family, name, fid in [(ribbon,'SPARKS','RibbonSparks',2048),
                                     (flash,'EXPLOSION','IonFlash',2049)]:
        cfg = scene.fo4fx
        scene.use_fake_user = True
        cfg.game = str(game)
        cfg.preset = family
        cfg.bundle = bundle
        cfg.effect_name = scene.name = name
        cfg.form_id = fid
        cfg.output = ''
        fx.read_layers(scene)
    bpy.context.window.scene = flash
    bpy.data.scenes.remove(original)
    for layer in ribbon.fo4fx.layers:
        layer.custom_box = True
        layer.box = (100,3,2)
        layer.gravity = .38
        layer.custom_colors = True
        layer.birth,layer.middle,layer.death = (1,1,1),(.12,.75,1),(.02,.04,.3)
    flash.fo4fx.cue_order = 1
    for layer in flash.fo4fx.layers:
        layer.custom_colors = True
        layer.birth,layer.middle,layer.death = (.92,1,1),(.16,.60,1),(.045,.07,.19)
    if bpy.ops.fo4fx.new_variation()!={'FINISHED'}:
        raise RuntimeError('Could not fork the second cue step.')
    after = bpy.context.window.scene
    after.name = after.fo4fx.effect_name = 'CinderAftershock'
    after.fo4fx.cue_order = 2
    after.fo4fx.cue_delay = .85
    after.fo4fx.scale = .72
    for layer in after.fo4fx.layers:
        layer.birth,layer.middle,layer.death = (1,.8,.42),(.96,.22,.025),(.14,.04,.02)
        if fx.native.has_gravity('EXPLOSION',layer.name):
            layer.gravity = -.45
    bpy.context.window.scene = ribbon
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.show_region_ui = True
    return ribbon


if __name__ == '__main__':
    create('Variation'+uuid.uuid4().hex[:8])
