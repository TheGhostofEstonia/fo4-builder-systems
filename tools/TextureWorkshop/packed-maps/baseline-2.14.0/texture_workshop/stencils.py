"""Bundled scalar brush masks, independent of the user's PBR material library."""
import json
from pathlib import Path
from functools import lru_cache
from math import pi
import textwrap
import bpy
import bpy.utils.previews
from bpy.props import EnumProperty, PointerProperty
from . import material_paint

ROOT=Path(__file__).parent/'assets'/'stencils'
_previews=None
_enum=[]


@lru_cache(maxsize=1)
def records():
    payload=json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))
    return payload['stencils']


def entry(context):
    selected=context.scene.tw_stencils.selected
    record=next((r for r in records() if r['id']==selected),None)
    if record is None: raise ValueError('Choose a bundled stencil first.')
    return record


def mask_path(record):
    path=(ROOT/record['file']).resolve()
    if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
        raise ValueError('Bundled stencil is missing: '+record['name'])
    return path


def enum_items(self,context):
    return _enum


class TW_StencilSettings(bpy.types.PropertyGroup):
    selected: EnumProperty(name='Material detail stencil',items=enum_items)


class TW_OT_UseStencil(bpy.types.Operator):
    bl_idname='tw.use_stencil'; bl_label='Use selected stencil'; bl_options={'REGISTER','UNDO'}
    bl_description='Use this image as the brush coverage mask; keeps your size, strength, stroke, angle and falloff'
    def execute(self,context):
        try:
            record=entry(context)
            brush=material_paint.active_brush(context)
            slot=brush.mask_texture_slot
            values={name:getattr(slot,name) for name in ('mask_map_mode','angle','use_rake','use_random','random_angle')}
            material_paint.set_brush_mask(context,str(mask_path(record)))
            for name,value in values.items(): setattr(slot,name,value)
            brush['tw_stencil_id']=record['id']
            self.report({'INFO'},record['name']+' loaded. Left drag paints coverage of your selected material.')
            return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}


class TW_OT_StencilSettings(bpy.types.Operator):
    bl_idname='tw.stencil_settings'; bl_label='Use recommended stroke'; bl_options={'REGISTER','UNDO'}
    bl_description='Set anchored stamps and direction-aware rotation for the loaded stencil; keeps radius and strength'
    def execute(self,context):
        try:
            brush=material_paint.active_brush(context); record=entry(context)
            if not brush.mask_texture or brush.get('tw_stencil_id')!=record['id']:
                raise ValueError('Use selected stencil before applying its recommended stroke.')
            slot=brush.mask_texture_slot
            slot.mask_map_mode='VIEW_PLANE'; slot.angle=0
            slot.use_rake=False; slot.use_random=not record['directional']; slot.random_angle=pi
            brush.stroke_method='ANCHORED'; brush.spacing=record.get('spacing',25)
            self.report({'INFO'},'Anchored: click and drag out one stamp. Set Mask angle to align grain or scratches.')
            return {'FINISHED'}
        except ValueError as error: self.report({'ERROR'},str(error)); return {'CANCELLED'}


class TW_PT_Stencils(bpy.types.Panel):
    bl_label='Material detail stencils'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'
    def draw(self,context):
        col=self.layout
        col.label(text=str(len(records()))+' stencils available')
        col.template_icon_view(context.scene.tw_stencils,'selected',show_labels=True,scale=5,scale_popup=4)
        try: record=entry(context)
        except ValueError: return
        col.label(text=record['name'])
        if record.get('category'): col.label(text=record['category'])
        for text in (record['geometry'],record['scale_hint']):
            for line in textwrap.wrap(text,width=max(24,int(context.region.width/7))): col.label(text=line)
        for line in textwrap.wrap(record['orientation'],width=max(24,int(context.region.width/7))): col.label(text=line)
        try: material_paint.active_brush(context); enabled=True
        except ValueError: enabled=False
        buttons=col.column(align=True); buttons.enabled=enabled
        buttons.operator('tw.use_stencil',icon='BRUSH_DATA')
        buttons.operator('tw.stencil_settings',icon='SETTINGS')
        if not enabled: col.label(text='Activate Paint or Erase material first.',icon='INFO')
        col.label(text='White marks reveal the selected material.')
        col.label(text='Relief: adjust Painted material adjustments.')


CLASSES=(TW_StencilSettings,TW_OT_UseStencil,TW_OT_StencilSettings,TW_PT_Stencils)


def refresh():
    """Reload installed assets without resetting the scene's selected stencil."""
    records.cache_clear()
    _previews.clear(); _enum.clear()
    for i,record in enumerate(records()):
        preview=_previews.load(record['id'],str(mask_path(record)),'IMAGE')
        _enum.append((record['id'],record['name'],record['geometry'],preview.icon_id,int(record['id'])-1))


def register():
    global _previews
    _previews=bpy.utils.previews.new()
    refresh()
    for cls in CLASSES: bpy.utils.register_class(cls)
    bpy.types.Scene.tw_stencils=PointerProperty(type=TW_StencilSettings)


def unregister():
    global _previews
    del bpy.types.Scene.tw_stencils
    for cls in reversed(CLASSES): bpy.utils.unregister_class(cls)
    if _previews is not None: bpy.utils.previews.remove(_previews)
    _previews=None; _enum.clear(); records.cache_clear()
