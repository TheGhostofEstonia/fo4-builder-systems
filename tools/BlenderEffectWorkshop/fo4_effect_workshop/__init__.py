bl_info = {"name":"Fallout 4 Effect Workshop","author":"UPT","version":(1,2,0),
           "blender":(5,2,0),"location":"3D View > Sidebar > Fallout FX","category":"Import-Export"}

import json
import subprocess
from bpy_extras.io_utils import ExportHelper
from pathlib import Path
import bpy
from bpy.props import (BoolProperty,CollectionProperty,EnumProperty,FloatProperty,FloatVectorProperty,
                       IntProperty,PointerProperty,StringProperty)
from . import native,atlas,publish

DEFAULT_GAME=r'D:\SteamLibrary\steamapps\common\Fallout 4'


class FXLayer(bpy.types.PropertyGroup):
    custom_box: BoolProperty(name="Override emission volume")
    box: FloatVectorProperty(name="Width / height / depth",default=(24,4,4),min=0,max=1024,
                             description="Full dimensions in local emitter units")
    gravity: FloatProperty(name="Gravity multiplier",default=1,min=-4,max=4,
                           description="Scale the layer's native gravity fields; negative values reverse them")
    custom_colors: BoolProperty(name="Override color over life")
    birth: FloatVectorProperty(name="Birth",subtype='COLOR',default=(1,1,1),min=0,max=1)
    middle: FloatVectorProperty(name="Midlife",subtype='COLOR',default=(1,1,1),min=0,max=1)
    death: FloatVectorProperty(name="Death",subtype='COLOR',default=(1,1,1),min=0,max=1)
    speed: FloatProperty(name="Speed",default=1,min=0,max=8)
    size: FloatProperty(name="Particle size",default=1,min=.02,max=8)
    rate: FloatProperty(name="Birth rate",default=1,min=0,max=8)
    life: FloatProperty(name="Lifetime",default=1,min=.05,max=8)
    brightness: FloatProperty(name="Base brightness",default=1,min=0,max=16)
    tint: FloatVectorProperty(name="Base tint",subtype='COLOR',default=(1,1,1),min=0,max=1)
    dds: StringProperty(name="Atlas override",subtype='FILE_PATH')
    columns: IntProperty(default=1)
    rows: IntProperty(default=1)
    cap: IntProperty()
    original: StringProperty()


class FXScene(bpy.types.PropertyGroup):
    game: StringProperty(name="Fallout 4 folder",subtype='DIR_PATH',default=DEFAULT_GAME)
    output: StringProperty(name="Data folder override",subtype='DIR_PATH')
    bundle: StringProperty(name="Plugin name",default='Workshop')
    preset: EnumProperty(name="Effect family",items=[(k,k.title(),'') for k in native.PRESETS])
    loaded: StringProperty()
    include: BoolProperty(name="Include in export",default=False)
    effect_name: StringProperty(name="Effect ID")
    form_id: IntProperty(name="Local FormID (decimal)",min=2048,max=16777214,default=2048)
    scale: FloatProperty(name="Model scale",default=1,min=.05,max=20)
    optimize: BoolProperty(name="Fold constant float curves",default=True)
    layers: CollectionProperty(type=FXLayer)
    selected: IntProperty(default=0)
    tile: EnumProperty(name="Pixels per tile",items=[(str(x),str(x),'') for x in (64,128,256,512,1024)],default='256')
    start: IntProperty(name="First frame",default=1)
    end: IntProperty(name="Last frame",default=30)
    cue_timeline: BoolProperty(name="Use overlap timeline",default=False)
    cue_start: FloatProperty(name="Start time (seconds)",min=0,max=3600,default=0)
    cue_duration: FloatProperty(name="Emitter duration (seconds)",min=.1,max=300,default=3)
    cue_order: IntProperty(name="Cue order (0 = skip)",min=0,max=128,default=0)
    cue_delay: FloatProperty(name="Seconds before this step",min=0,max=300,default=0)


class FO4FX_UL_layers(bpy.types.UIList):
    def draw_item(self,context,layout,data,item,icon,active_data,active_propname,index):
        layout.label(text=item.name,icon='PARTICLES')


def read_layers(scene):
    cfg=scene.fo4fx
    _,doc=native.load(bpy.path.abspath(cfg.game),cfg.preset)
    systems=native.layers(doc)
    cfg.layers.clear()
    for system in systems:
        item=cfg.layers.add()
        item.name=system.name
        uv=native.tiles(system)
        item.columns=round(1/uv[0][1])
        item.rows=round(1/uv[0][3])
        item.original=system.shader_property.source_texture
        item.cap=system.data.bs_max_vertices
        modifier, = (m for m in system.modifiers if native.kind(m)=='BSPSysSimpleColorModifier')
        for field,color in zip(('birth','middle','death'),modifier.colors,strict=True):
            setattr(item,field,(color.r,color.g,color.b))
        for m in system.modifiers:
            if native.kind(m)=='NiPSysBoxEmitter':
                item.box=(m.width,m.height,m.depth)
    cfg.selected=0
    if not cfg.effect_name:
        cfg.effect_name=cfg.preset.title()
        used={s.fo4fx.form_id for s in bpy.data.scenes if s!=scene and s.fo4fx.include}
        while cfg.form_id in used: cfg.form_id+=1
    cfg.loaded=cfg.preset
    cfg.include=True


class FXLoad(bpy.types.Operator):
    bl_idname="fo4fx.load_layers"
    bl_label="Load native layers"
    bl_options={'UNDO'}

    def invoke(self,context,event):
        if context.scene.fo4fx.layers: return context.window_manager.invoke_confirm(self,event)
        return self.execute(context)

    def execute(self,context):
        try: read_layers(context.scene)
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class FXVariant(bpy.types.Operator):
    bl_idname="fo4fx.new_variation"
    bl_label="Duplicate FX settings"
    bl_description="Create a separately exportable variant sharing the camera and bake geometry"
    bl_options={'UNDO'}

    def execute(self,context):
        source=context.scene
        cfg=source.fo4fx
        siblings=[s.fo4fx for s in bpy.data.scenes if s.fo4fx.bundle.casefold()==cfg.bundle.casefold()]
        taken={s.form_id for s in siblings}
        fid=next((i for i in range(2048,16777215) if i not in taken),None)
        if fid is None:
            self.report({'ERROR'},'No free local FormID.')
            return {'CANCELLED'}
        names={s.effect_name.casefold() for s in siblings}
        i=2
        while (cfg.effect_name[:39]+str(i)).casefold() in names:
            i+=1
        name=cfg.effect_name[:39]+str(i)
        variation=source.copy()
        # A copied scene can have no users after switching windows. Keep
        # both export records in the .blend across save and reopen.
        source.use_fake_user=True
        variation.use_fake_user=True
        variation.name=name
        variation.fo4fx.form_id=fid
        variation.fo4fx.effect_name=name
        variation.fo4fx.cue_order=0
        variation.fo4fx.include=True
        context.window.scene=variation
        return {'FINISHED'}


class FXBake(bpy.types.Operator):
    bl_idname="fo4fx.bake_atlas"
    bl_label="Bake camera into selected layer"

    def execute(self,context):
        cfg=context.scene.fo4fx
        try:
            if not bpy.data.filepath: raise ValueError('Save the Blender project before baking.')
            if cfg.loaded!=cfg.preset: raise ValueError('Load the selected family first.')
            layer=cfg.layers[cfg.selected]
            game=Path(bpy.path.abspath(cfg.game))
            _,doc=native.load(game,cfg.preset)
            ps=next(p for p in native.layers(doc) if p.name==layer.name)
            path=atlas.bake(context.scene,native.tiles(ps),int(cfg.tile),Path(bpy.data.filepath).parent/'FXAtlases',
                            game/'Tools/Elric/texconv.exe',cfg.start,cfg.end)
            layer.dds=bpy.path.relpath(str(path))
            self.report({'INFO'},'Baked '+path.name)
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class FXExport(bpy.types.Operator):
    bl_idname="fo4fx.export_bundle"
    bl_label="Export bundle to Fallout 4"

    def execute(self,context):
        cfg=context.scene.fo4fx
        try:
            scenes=[s for s in bpy.data.scenes if s.fo4fx.include and s.fo4fx.bundle==cfg.bundle]
            if any(s.fo4fx.preset!=s.fo4fx.loaded for s in scenes): raise ValueError('Reload changed effect families before export.')
            game=Path(bpy.path.abspath(cfg.game))
            result=publish.export(game,Path(bpy.path.abspath(cfg.output)) if cfg.output else game/'Data',cfg.bundle,scenes)
            print(json.dumps(result,indent=2))
            self.report({'INFO'},f"Exported {len(scenes)} effects to {result['plugin']}")
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class FXCloudBank(bpy.types.Operator,ExportHelper):
    bl_idname="fo4fx.export_cloud_bank"
    bl_label="Bake storm cloud layer"
    filename_ext=".dds"
    filter_glob: StringProperty(default="*.dds",options={'HIDDEN'})
    seed: IntProperty(name="Cloud seed",min=0,max=2000000000,default=3107)
    warm: BoolProperty(name="Copper sunset lighting",default=False)

    def execute(self,context):
        game=Path(bpy.path.abspath(context.scene.fo4fx.game))
        python=game/'Tools/TextureWorkshop/materials49/.venv/Scripts/python.exe'
        converter=game/'Tools/TextureWorkshop/materials49/tools/texconv.exe'
        script=Path(__file__).with_name('cloud_volume.py')
        output=Path(bpy.path.abspath(self.filepath))
        context.window.cursor_set('WAIT')
        try:
            args=[python,script,output,'--seed',str(self.seed),'--texconv',converter]
            if self.warm:args.append('--warm')
            subprocess.run(args,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError,subprocess.CalledProcessError) as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        finally:
            context.window.cursor_set('DEFAULT')
        self.report({'INFO'},'Baked '+output.name)
        return {'FINISHED'}


class FXPanel(bpy.types.Panel):
    bl_idname='VIEW3D_PT_fo4fx'
    bl_label='Fallout 4 Effect Workshop'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='Fallout FX'

    def draw(self,context):
        ui=self.layout
        cfg=context.scene.fo4fx
        ui.prop(cfg,'game')
        ui.operator(FXCloudBank.bl_idname,icon='TEXTURE')
        ui.prop(cfg,'preset')
        ui.operator(FXLoad.bl_idname,text='Reload native layers' if cfg.layers else 'Load native layers')
        if not cfg.layers or cfg.loaded!=cfg.preset: return
        ui.prop(cfg,'effect_name')
        ui.prop(cfg,'form_id')
        ui.operator(FXVariant.bl_idname)
        ui.prop(cfg,'scale')
        ui.template_list('FO4FX_UL_layers','',cfg,'layers',cfg,'selected',rows=3)
        layer=cfg.layers[cfg.selected]
        box=ui.box()
        box.label(text=f'{layer.cap} particle slots · {layer.columns} × {layer.rows} atlas')
        for field in ('size','speed','life','rate','brightness','tint','dds'): box.prop(layer,field)
        if cfg.preset in native.BOX_FAMILIES:
            box.prop(layer,'custom_box')
            if layer.custom_box: box.prop(layer,'box')
        if native.has_gravity(cfg.preset,layer.name): box.prop(layer,'gravity')
        box.prop(layer,'custom_colors')
        if layer.custom_colors:
            for field in ('birth','middle','death'): box.prop(layer,field)
        box.label(text=Path(layer.original).name)
        row=box.row(align=True)
        for field in ('start','end','tile'): row.prop(cfg,field)
        box.operator(FXBake.bl_idname)
        ui.prop(cfg,'optimize')
        ui.prop(cfg,'cue_order')
        if cfg.cue_order:
            ui.prop(cfg,'cue_timeline')
            ui.prop(cfg,'cue_start' if cfg.cue_timeline else 'cue_delay')
            if cfg.preset!='EXPLOSION':
                ui.prop(cfg,'cue_duration')
            elif cfg.cue_timeline:
                ui.prop(cfg,'cue_duration',text='Burst tail (seconds)')
        ui.prop(cfg,'include')
        ui.prop(cfg,'bundle')
        ui.prop(cfg,'output')
        ui.operator(FXExport.bl_idname,icon='EXPORT')


CLASSES=(FXLayer,FXScene,FO4FX_UL_layers,FXLoad,FXVariant,FXBake,FXExport,FXCloudBank,FXPanel)
def register():
    for cls in CLASSES: bpy.utils.register_class(cls)
    bpy.types.Scene.fo4fx=PointerProperty(type=FXScene)

def unregister():
    del bpy.types.Scene.fo4fx
    for cls in reversed(CLASSES): bpy.utils.unregister_class(cls)
