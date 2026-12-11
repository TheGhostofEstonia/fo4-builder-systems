"""Bake one layer's glow on a disposable scene; never edit the authoring mesh."""
import numpy as np
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
import bpy
from bpy.props import StringProperty
from . import core, material_paint, image_io


def export(context, parts, destination):
    obj=core.selected_mesh(context)
    if not parts or 'Glow colour' not in parts['surface'].outputs:
        raise ValueError('Enable the latest glow controls on the active painted layer first.')
    target=Path(destination).expanduser().resolve()
    if target.suffix.lower()!='.dds': raise ValueError('Choose a .dds filename, conventionally ending in _g.dds.')
    settings=target.with_suffix('.settings.json')
    if target.exists() or settings.exists(): raise ValueError('Choose a new filename; existing exports are preserved.')
    if not target.parent.is_dir(): raise ValueError('Choose an existing export directory.')
    converter=image_io.texconv_path()
    uv_name=parts['uv'].uv_map
    if not obj.data.uv_layers.get(uv_name): raise ValueError('The painted coverage UV is missing.')
    if parts['mix'].mute: raise ValueError('Show this layer before exporting its glow.')
    width,height=core.image_size(parts['mask'].image)
    if width & (width-1) or height & (height-1):
        raise ValueError('Use a power-of-two paint canvas for Fallout DDS output.')
    layer_key=parts['mask']['tw_material_key']
    intensity=float(parts['surface'].inputs['Glow intensity'].default_value)
    report={
        'scope':'Active painted layer only; other layers and occlusion by them are excluded.',
        'uv_map':uv_name,'texture':target.name,
        'format':'BC7_UNORM_SRGB with mipmaps',
        'BGSM_settings':{'bEmitEnabled':True,'bGlowmap':True,'cEmittanceColor':'#FFFFFF','fEmittanceMult':intensity},
        'notes':['Colour, mask levels, edge breakup, opacity and source alpha are baked into RGB.',
                 'Intensity stays in the material multiplier; texture brightness is not multiplied twice.',
                 'Set Glow Texture to this file relative to Data/Textures. This JSON is a settings guide, not a BGSM.',
                 'Use the named coverage UV for the exported mesh. Overlapping UVs can overlap baked paint.',
                 'Blender and Fallout brightness differ. Tune in CK/game; add CK lights for light cast onto surroundings.']}
    scene=clone=mesh=material=image=None
    try:
        scene=bpy.data.scenes.new('TW temporary glow bake')
        scene.render.engine='CYCLES'; scene.cycles.device='CPU'; scene.cycles.samples=1
        scene.render.bake.margin=8; scene.render.bake.use_clear=True
        clone=obj.copy(); mesh=obj.data.copy(); clone.data=mesh
        clone.animation_data_clear(); clone.hide_render=False; clone.hide_viewport=False
        clone.modifiers.clear()  # Bake the UV-bearing source mesh, not a generated topology.
        scene.collection.objects.link(clone)
        material=obj.active_material.copy(); material.use_fake_user=False
        mesh.materials.clear(); mesh.materials.append(material)
        # Reset object-linked slots so the disposable object always uses its copy.
        clone.material_slots[0].link='DATA'
        mesh.polygons.foreach_set('material_index',np.zeros(len(mesh.polygons),np.int32))
        # Only faces from the requested source slot participate.
        import bmesh
        bm=bmesh.new()
        try:
            bm.from_mesh(mesh)
            remove=[face for face in bm.faces if obj.data.polygons[face.index].material_index!=obj.active_material_index]
            bmesh.ops.delete(bm,geom=remove,context='FACES'); bm.to_mesh(mesh)
        finally: bm.free()
        if not mesh.polygons: raise ValueError('No faces use the active material slot.')
        mesh.uv_layers.active=mesh.uv_layers[uv_name]; mesh.uv_layers[uv_name].active_render=True
        nodes=material.node_tree.nodes; links=material.node_tree.links
        copied=material_paint.nodes_for(material,layer_key)
        emission=nodes.new('ShaderNodeEmission')
        links.new(copied['surface'].outputs['Glow colour'],emission.inputs['Color'])
        links.new(copied['coverage'].outputs[0],emission.inputs['Strength'])
        output=next(n for n in nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output)
        links.new(emission.outputs[0],output.inputs['Surface'])
        image=bpy.data.images.new('TW glow export',width=width,height=height,alpha=False,float_buffer=True)
        image.colorspace_settings.name='sRGB'
        bake=nodes.new('ShaderNodeTexImage'); bake.image=image
        for node in nodes: node.select=False
        bake.select=True; nodes.active=bake
        scene.view_layers[0].objects.active=clone; clone.select_set(True,view_layer=scene.view_layers[0])
        with tempfile.TemporaryDirectory(prefix='tw-glow-') as temporary:
            with context.temp_override(scene=scene,view_layer=scene.view_layers[0],object=clone,active_object=clone,
                                       selected_objects=[clone],selected_editable_objects=[clone]):
                bpy.ops.object.bake(type='EMIT')
            png=Path(temporary)/(target.stem+'.png')
            image.file_format='PNG'; image.filepath_raw=str(png); image.save()
            result=subprocess.run([converter,'-nologo','-f','BC7_UNORM_SRGB','-srgb','-m','0','-o',temporary,str(png)],
                                  capture_output=True,text=True,timeout=120,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode: raise ValueError('Glow DDS conversion failed: '+(result.stdout+result.stderr).strip())
            dds=next((p for p in Path(temporary).iterdir() if p.suffix.lower()=='.dds'),None)
            if not dds: raise ValueError('The DDS converter produced no texture.')
            # Exclusive creation also protects against a filename appearing during bake.
            with target.open('xb') as stream, dds.open('rb') as source: shutil.copyfileobj(source,stream)
            with settings.open('x',encoding='utf-8') as stream: json.dump(report,stream,indent=2)
        return report
    finally:
        if scene: bpy.data.scenes.remove(scene)
        if clone: bpy.data.objects.remove(clone,do_unlink=True)
        if mesh and mesh.users==0: bpy.data.meshes.remove(mesh)
        if material and material.users==0: bpy.data.materials.remove(material)
        if image and image.users==0: bpy.data.images.remove(image)


class TW_OT_ExportGlow(bpy.types.Operator):
    bl_idname='tw.export_glow'; bl_label='Export this layer glow DDS'
    bl_description='Bake only this layer on its coverage UV to a new BC7 DDS; export brightness as a material setting'
    filepath: StringProperty(subtype='FILE_PATH',default='painted_glow_g.dds')
    filter_glob: StringProperty(default='*.dds',options={'HIDDEN'})
    def invoke(self,context,event):
        from . import fo4_export
        s=context.scene.tw_fo4
        try:
            folder=fo4_export.texture_directory(s);folder.mkdir(parents=True,exist_ok=True)
            self.filepath=str(folder/(fo4_export.stem(s.asset_name)+'_g.dds'))
        except (ValueError,OSError) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}
        context.window_manager.fileselect_add(self); return {'RUNNING_MODAL'}
    def execute(self,context):
        from .ui import adjustment_parts
        try:
            export(context,adjustment_parts(context),bpy.path.abspath(self.filepath))
            self.report({'INFO'},'Layer glow DDS and material-settings guide exported.'); return {'FINISHED'}
        except (ValueError,RuntimeError,OSError,subprocess.TimeoutExpired) as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}


def register(): bpy.utils.register_class(TW_OT_ExportGlow)
def unregister(): bpy.utils.unregister_class(TW_OT_ExportGlow)
