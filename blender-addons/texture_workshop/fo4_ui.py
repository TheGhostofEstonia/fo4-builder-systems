"""Fallout export, channel packing and specialized material profiles."""
from pathlib import Path
import subprocess,json
import bpy,numpy as np
from bpy.props import StringProperty,BoolProperty,EnumProperty,IntProperty,FloatProperty,FloatVectorProperty,PointerProperty
from . import core,map_tools,fo4_export

def update_alpha(self,context):
    obj=self.preview_object
    if obj and obj.active_material:
        node=obj.active_material.node_tree.nodes.get('TW alpha threshold')
        if node:node.inputs[1].default_value=self.alpha_threshold/255

class TW_FO4Settings(bpy.types.PropertyGroup):
    output_folder:StringProperty(name='Bundle backup folder',subtype='DIR_PATH',description='Versioned authoring bundles and backups; game assets also go directly into Fallout Data / 000UPT')
    asset_name:StringProperty(name='Asset name',default='PaintedMesh')
    texture_folder:StringProperty(name='Mod asset folder',default='000UPT',description='Shared path under Data/Meshes, Data/Textures and Data/Materials; custom folders remain inside 000UPT')
    resolution:EnumProperty(name='Resolution',items=[('1024','1K',''),('2048','2K',''),('4096','4K','')],default='1024')
    new_uv:BoolProperty(name='New unique game UV on export copy',default=True)
    projection_distance:FloatProperty(name='Projection distance',description='0 estimates distance automatically; positive values are world-space Blender units',default=0,min=0,subtype='DISTANCE')
    projection_keep_detail:BoolProperty(name='Keep target normal / bump detail',default=True,description='Combine existing painted normal detail with the projected geometry')
    projection_preview:BoolProperty(name='Create baked target preview',default=True,description='Add a separate baked copy beside the original target')
    uv_map:StringProperty(name='Existing export UV')
    metal_policy:EnumProperty(name='Specular source',items=[('SPECULAR','Specular input','Bake Principled Specular IOR Level; preserves imported Fallout SmoothSpec red'),('METALNESS','Metalness to reflectance','Approximate scalar reflectance: mix 0.04 and base-colour luminance by metallic. Tune in game')])
    alpha_mode:EnumProperty(name='Alpha mode',items=[('OPAQUE','Opaque','Ignore alpha in game'),('CLIP','Alpha test','Cut out pixels below threshold'),('BLEND','Alpha blend','Use smooth transparency')])
    alpha_threshold:IntProperty(name='Alpha threshold',default=128,min=0,max=255,update=update_alpha)
    two_sided:BoolProperty(name='Two-sided material')
    emittance:FloatProperty(name='Glow multiplier',default=1,min=0,max=1000)
    specular_multiplier:FloatProperty(name='Specular multiplier',default=1,min=0,max=10)
    smoothness_multiplier:FloatProperty(name='Smoothness multiplier',default=1,min=0,max=1)
    specular_map:StringProperty(name='Specular intensity (linear)',subtype='FILE_PATH')
    roughness_map:StringProperty(name='Roughness (linear)',subtype='FILE_PATH')
    diffuse_map:StringProperty(name='Diffuse colour',subtype='FILE_PATH')
    opacity_map:StringProperty(name='Opacity (linear)',subtype='FILE_PATH')
    normal_map:StringProperty(name='DirectX normal DDS',subtype='FILE_PATH')
    packed_map:StringProperty(name='SmoothSpec DDS',subtype='FILE_PATH')
    glow_map:StringProperty(name='Glow DDS',subtype='FILE_PATH')
    cubemap:StringProperty(name='Environment cubemap DDS',subtype='FILE_PATH')
    wrinkle_map:StringProperty(name='Wrinkle DDS',subtype='FILE_PATH')
    skin:BoolProperty(name='Skin / Facegen profile',description='Enable Skin Tint and Facegen; requires a matching character mesh')
    palette_map:StringProperty(name='Palette DDS',subtype='FILE_PATH')
    palette_enabled:BoolProperty(name='Diffuse contains palette indices',description='Enable grayscale-to-palette lookup; requires an authored indexed diffuse texture')
    palette_dark:FloatVectorProperty(name='Palette start',subtype='COLOR',size=3,min=0,max=1,default=(.02,.01,.005))
    palette_light:FloatVectorProperty(name='Palette end',subtype='COLOR',size=3,min=0,max=1,default=(.8,.5,.2))
    preview_channel:EnumProperty(name='Channel',items=[(k,k.replace('_',' ').title(),'') for k in ('diffuse','normal','specular','smoothness','alpha','alpha_test','glow')])
    preview_object:PointerProperty(type=bpy.types.Object)
    last_export:StringProperty(subtype='DIR_PATH')
    status:StringProperty(default='Game files go to Data / 000UPT; versioned backups are kept.')

class TW_OT_FO4Export(bpy.types.Operator):
    bl_idname='tw.fo4_export';bl_label='Fallout texture workflow'
    action:EnumProperty(items=[(x,x,'') for x in ('STACK','SMOOTHSPEC','ALPHA','PALETTE','PROFILE','CUBE')])
    def execute(self,context):
        s=context.scene.tw_fo4
        try:
            if self.action=='STACK':
                result=bpy.ops.tw.bake_background(high_low=False)
                return {'CANCELLED'} if result=={'CANCELLED'} else {'FINISHED'}
            elif self.action in {'SMOOTHSPEC','ALPHA'}:fo4_export.pack(context,s,self.action)
            elif self.action=='PALETTE':fo4_export.export_palette(s)
            elif self.action=='PROFILE':fo4_export.export_profile(s)
            else:
                info=map_tools.validate_cube(s.cubemap);s.status=f"Cubemap: six {info['face_size']}px faces, {info['mips']} mip levels"
            self.report({'INFO'},s.status);return {'FINISHED'}
        except (ValueError,RuntimeError,OSError,subprocess.TimeoutExpired) as error:
            self.report({'ERROR'},str(error));return {'CANCELLED'}


def load_baked_mesh(context,s):
    path=Path(s.last_export)/'baked_mesh.blend'
    if not path.is_file():raise ValueError('Bake a mesh first.')
    manifest_path=path.parent/'manifest.json'
    name=json.loads(manifest_path.read_text()).get('mesh_object') if manifest_path.is_file() else None
    with bpy.data.libraries.load(str(path),link=False) as (source,target):
        if not name:
            if len(source.objects)!=1:raise ValueError('Export contains more than one mesh; choose a current export.')
            name=source.objects[0]
        if name not in source.objects:raise ValueError('The baked object is missing from the export.')
        target.objects=[name]
    obj=target.objects[0];context.collection.objects.link(obj);obj.select_set(False)
    obj.location.x+=max(obj.dimensions.x,.01)*1.25;obj.hide_render=True
    return obj


class TW_OT_FO4HighLow(bpy.types.Operator):
    bl_idname='tw.fo4_high_low';bl_label='Bake high detail to low mesh - Fallout NIF + DDS'
    bl_description='Project detailed meshes onto the active simpler mesh and export its Fallout NIF, BGSM and mipmapped DDS maps automatically'
    def execute(self,context):
        result=bpy.ops.tw.bake_background(high_low=True)
        return {'CANCELLED'} if result=={'CANCELLED'} else {'FINISHED'}

def preview_array(s):
    root=Path(s.last_export)
    if not s.last_export or not root.is_dir():raise ValueError('Export or pack maps first.')
    channel=s.preview_channel
    direct=root/(('alpha' if channel=='alpha_test' else channel)+'.png')
    if direct.is_file():
        data=map_tools.image_pixels(str(direct),True)
        if channel=='alpha_test':data[:,:,:3]=(data[:,:,:3]>=s.alpha_threshold/255).astype(np.float32)
        return data,False
    suffix={'diffuse':'d','normal':'n','specular':'s','smoothness':'s','alpha':'d','alpha_test':'d','glow':'g'}[channel]
    paths=list(root.rglob('*_'+suffix+'.png'))
    if len(paths)!=1:raise ValueError('This export does not contain that channel.')
    color=channel in {'diffuse','glow'}
    a=map_tools.image_pixels(str(paths[0]),not color)
    if channel in {'specular','smoothness','alpha','alpha_test'}:
        index={'specular':0,'smoothness':1,'alpha':3,'alpha_test':3}[channel]
        scalar=a[:,:,index]
        if channel=='alpha_test':scalar=(scalar>=s.alpha_threshold/255).astype(np.float32)
        a=map_tools.rgba(np.repeat(scalar[:,:,None],3,axis=2))
    return a,color

class TW_OT_FO4Preview(bpy.types.Operator):
    bl_idname='tw.fo4_preview';bl_label='View exported channel'
    def execute(self,context):
        try:
            a,color=preview_array(context.scene.tw_fo4);h,w=a.shape[:2]
            im=bpy.data.images.new('TW preview | '+context.scene.tw_fo4.preview_channel,width=w,height=h,alpha=True,float_buffer=True)
            im.colorspace_settings.name='sRGB' if color else 'Non-Color'
            im.pixels.foreach_set(a.ravel());im.update()
            context.area.type='IMAGE_EDITOR';context.area.spaces.active.image=im
            self.report({'INFO'},'Shift+F5 returns this area to the 3D View.');return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}

class TW_OT_FO4AlphaPreview(bpy.types.Operator):
    bl_idname='tw.fo4_alpha_preview';bl_label='Create alpha-test mesh preview';bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        try:
            s=context.scene.tw_fo4;ob=load_baked_mesh(context,s);ob.name='TW alpha preview'
            mat=ob.active_material;nt=mat.node_tree;shader=next(n for n in nt.nodes if n.type=='BSDF_PRINCIPLED')
            source=shader.inputs['Alpha'].links[0].from_socket
            threshold=nt.nodes.new('ShaderNodeMath');threshold.name='TW alpha threshold';threshold.operation='LESS_THAN'
            threshold.inputs[1].default_value=s.alpha_threshold/255
            inverse=nt.nodes.new('ShaderNodeMath');inverse.operation='SUBTRACT';inverse.inputs[0].default_value=1
            nt.links.new(source,threshold.inputs[0]);nt.links.new(threshold.outputs[0],inverse.inputs[1]);nt.links.new(inverse.outputs[0],shader.inputs['Alpha'])
            s.preview_object=ob
            self.report({'INFO'},'Preview copy created beside the source. Alpha threshold updates this copy.');return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as e:self.report({'ERROR'},str(e));return {'CANCELLED'}

def action(layout,identifier,label):layout.operator('tw.fo4_export',text=label).action=identifier

class TW_PT_FO4(bpy.types.Panel):
    bl_label='Fallout 4 export';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab'
    def draw(self,context):
        c=self.layout;s=context.scene.tw_fo4
        for prop in ('output_folder','asset_name','texture_folder'):c.prop(s,prop)
        c.label(text=s.status)
        from . import bake_jobs
        if bake_jobs._running:
            c.operator('tw.cancel_bake',icon='CANCEL')
            c.label(text='Baking a snapshot; you can keep editing.')

class TW_PT_FO4Bake(bpy.types.Panel):
    bl_label='Bake complete material stack';bl_parent_id='TW_PT_FO4';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab'
    def draw(self,context):
        c=self.layout;s=context.scene.tw_fo4;c.prop(s,'resolution');c.prop(s,'new_uv')
        if not s.new_uv:
            ob=context.active_object
            if ob and ob.type=='MESH':c.prop_search(s,'uv_map',ob.data,'uv_layers')
        c.prop(s,'metal_policy');c.label(text='Reflection conversion needs in-game tuning.')
        for p in ('alpha_mode','alpha_threshold','two_sided','emittance','specular_multiplier','smoothness_multiplier'):c.prop(s,p)
        action(c,'STACK','Bake + export Fallout NIF + DDS')
        c.label(text='All slots; modifiers evaluated on a copy.')
        c.label(text='NIF + BGSM + DDS install automatically.')
        c.label(text='Static collision generated automatically.')
        c.prop(s,'preview_channel');c.operator('tw.fo4_preview');c.operator('tw.fo4_alpha_preview')


class TW_PT_FO4HighLow(bpy.types.Panel):
    bl_label='High detail to low mesh';bl_parent_id='TW_PT_FO4'
    bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab'
    def draw(self,context):
        c=self.layout;s=context.scene.tw_fo4;target=context.active_object
        c.label(text='Select source meshes, then target last.')
        c.label(text='Aligned meshes; Object Mode.')
        c.label(text='Target: '+(target.name if target and target.type=='MESH' else 'None'))
        c.label(text='Sources: '+str(sum(o.type=='MESH' and o!=target for o in context.selected_objects)))
        c.prop(s,'resolution');c.prop(s,'new_uv')
        if not s.new_uv and target and target.type=='MESH':c.prop_search(s,'uv_map',target.data,'uv_layers')
        c.prop(s,'projection_preview')
        c.operator('tw.fo4_high_low',text='Bake high to low - NIF + DDS',icon='RENDER_STILL')
        c.label(text='NIF + BGSM + BC5 normal and DDS maps.')
        c.label(text='Static collision follows the low mesh.')
        c.label(text='Uses the target material colours and glow.')


class TW_PT_FO4Projection(bpy.types.Panel):
    bl_label='Advanced projection';bl_parent_id='TW_PT_FO4HighLow'
    bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab';bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        c=self.layout;s=context.scene.tw_fo4
        c.prop(s,'projection_distance');c.label(text='0 = automatic distance and retry.')
        c.prop(s,'projection_keep_detail')

class TW_PT_FO4Pack(bpy.types.Panel):
    bl_label='Pack existing maps';bl_parent_id='TW_PT_FO4';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab';bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        c=self.layout;s=context.scene.tw_fo4
        c.prop(s,'specular_map');c.prop(s,'roughness_map')
        c.label(text='R = specular; G = 1 - roughness')
        c.label(text='Scalar inputs read as linear red channels.')
        c.label(text='Do not sRGB-encode scalar map values.',icon='INFO')
        action(c,'SMOOTHSPEC','Pack SmoothSpec DDS + previews')
        c.separator();c.prop(s,'diffuse_map');c.prop(s,'opacity_map')
        action(c,'ALPHA','Pack diffuse-alpha DDS + previews')

class TW_PT_FO4Special(bpy.types.Panel):
    bl_label='Palette, cubemap and skin profiles';bl_parent_id='TW_PT_FO4';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Texture Lab';bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        c=self.layout;s=context.scene.tw_fo4
        c.prop(s,'palette_dark');c.prop(s,'palette_light');action(c,'PALETTE','Create palette ramp DDS')
        c.prop(s,'palette_map');c.prop(s,'palette_enabled')
        c.prop(s,'cubemap');action(c,'CUBE','Validate six-face cubemap')
        c.prop(s,'wrinkle_map');c.prop(s,'skin')
        c.label(text='Skin/wrinkles require a matching face mesh.')
        c.separator();c.label(text='BGSM from existing game DDS files')
        for p in ('diffuse_map','normal_map','packed_map','glow_map'):c.prop(s,p)
        action(c,'PROFILE','Export BGSM profile + textures')

CLASSES=(TW_FO4Settings,TW_OT_FO4Export,TW_OT_FO4HighLow,TW_OT_FO4Preview,TW_OT_FO4AlphaPreview,TW_PT_FO4,TW_PT_FO4HighLow,TW_PT_FO4Projection,TW_PT_FO4Bake,TW_PT_FO4Pack,TW_PT_FO4Special)
def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.Scene.tw_fo4=PointerProperty(type=TW_FO4Settings)
def unregister():
    del bpy.types.Scene.tw_fo4
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
