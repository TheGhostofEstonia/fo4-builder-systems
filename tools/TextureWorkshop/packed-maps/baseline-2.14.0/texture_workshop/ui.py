from pathlib import Path
import json
import bpy
import bpy.utils.previews
from bpy.props import StringProperty, BoolProperty, IntProperty, FloatProperty, FloatVectorProperty, EnumProperty, CollectionProperty, PointerProperty
from bpy_extras import view3d_utils
from . import library, core, material_paint, layers

CATEGORIES=[('MOSS','Moss',''),('ROOTS','Roots',''),('CRACKS','Cracks',''),('VINES','Vines',''),('CUSTOM','Custom / PBR','')]
_previews=None

def prefs(context): return context.preferences.addons[__package__].preferences
def folder(context):
    value=getattr(prefs(context),context.scene.tw_settings.category.lower()+'_folder')
    return bpy.path.abspath(value) if value else str(Path(__file__).parent/'assets'/context.scene.tw_settings.category.lower())

def reset_library(self,context):
    self.items.clear(); self.index=0; self.status='Choose a folder, then Scan folder.'

def canvas_resolution(s):
    """'AUTO' is resolved after the paint UV exists; fixed choices are pixel counts."""
    return 'AUTO' if s.resolution=='AUTO' else int(s.resolution)

def current(context):
    s=context.scene.tw_settings
    if not s.items or s.index<0 or s.index>=len(s.items):
        raise ValueError('Choose a folder and click Scan folder first.')
    return s.items[s.index]


def adjustment_parts(context):
    """A resumed painted layer takes precedence over the folder-library selection."""
    active=layers.active_parts(context)
    if active: return active
    obj=context.active_object
    if not obj or obj.type!='MESH': return {}
    try: return material_paint.nodes_for(obj.active_material,material_paint.key(current(context),context.scene.tw_settings.category))
    except ValueError: return {}

def update_opacity(self,context):
    mat=self.id_data
    if mat.use_nodes:
        for node in mat.node_tree.nodes:
            if node.get('tw_opacity')==self.category:
                node.inputs[1].default_value=self.value

class TW_LayerOpacity(bpy.types.PropertyGroup):
    category: StringProperty()
    value: FloatProperty(name='Layer opacity',min=0,max=1,default=1,update=update_opacity)

class TW_Preferences(bpy.types.AddonPreferences):
    bl_idname=__package__
    moss_folder: StringProperty(name='Moss folder',subtype='DIR_PATH')
    roots_folder: StringProperty(name='Roots folder',subtype='DIR_PATH')
    cracks_folder: StringProperty(name='Cracks folder',subtype='DIR_PATH')
    vines_folder: StringProperty(name='Vines folder',subtype='DIR_PATH')
    custom_folder: StringProperty(name='Custom / PBR folder',subtype='DIR_PATH')
    def draw(self,context):
        self.layout.label(text='Each category remembers its own folder. Empty = bundled starter textures.')
        for k,_,_ in CATEGORIES: self.layout.prop(self,k.lower()+'_folder')
        self.layout.label(text='Save Preferences to retain folders between Blender sessions.')

class TW_Item(bpy.types.PropertyGroup):
    name: StringProperty()
    source_folder: StringProperty()
    color: StringProperty(name='Color',subtype='FILE_PATH')
    opacity: StringProperty(name='Opacity',subtype='FILE_PATH')
    roughness: StringProperty(name='Roughness',subtype='FILE_PATH')
    normal: StringProperty(name='Normal (OpenGL)',subtype='FILE_PATH')
    height: StringProperty(name='Height',subtype='FILE_PATH')
    metallic: StringProperty(name='Metallic',subtype='FILE_PATH')
    emissive: StringProperty(name='Glow / emissive (colour)',subtype='FILE_PATH')
    smoothspec: StringProperty(name='Fallout specular R / smoothness G',subtype='FILE_PATH')
    normal_dx: StringProperty(name='Normal (DirectX / Fallout BC5)',subtype='FILE_PATH')
    orm: StringProperty(name='Packed AO R / roughness G / metallic B (ORM, ARM)',subtype='FILE_PATH')
    rma: StringProperty(name='Packed roughness R / metallic G / AO B (RMA)',subtype='FILE_PATH')

class TW_Settings(bpy.types.PropertyGroup):
    category: EnumProperty(name='Category',items=CATEGORIES,update=reset_library)
    recursive: BoolProperty(name='Include subfolders',default=True)
    items: CollectionProperty(type=TW_Item)
    index: IntProperty(default=0)
    paint_on_top: BoolProperty(name='Paint above existing layers',default=True,description='Bring the chosen material to the top when Paint selected material is clicked; preserves its strokes and may reveal previously covered paint. Disable to keep layer order')
    status: StringProperty(default='Choose a folder, then Scan folder.')
    resolution: EnumProperty(name='New paint canvas',items=[('AUTO','Auto - match surface size','Pick 256-4096 px from surface area and paint UV fill to reach the texel size below; small parts stop costing 2K canvases'),('1024','1K - quick tests',''),('2048','2K - standard',''),('4096','4K - fine detail','')],default='AUTO')
    texel_mm: FloatProperty(name='Texel size (mm)',default=2.0,min=.25,max=50.0,description='Target millimetres per mask pixel for Auto canvases; larger values save memory')
    unique_paint_uv: BoolProperty(name='Legacy coverage setting',default=True,description='Retained for older projects; physical paint UVs are now always prepared')
    paint_through: BoolProperty(name='Paint through surfaces',default=False,description='Also paint occluded faces behind the brush; off paints only the visible surface',update=lambda self,context:setattr(context.scene.tool_settings.image_paint,'use_occlude',not self.paint_through))
    coverage: EnumProperty(name='Coverage',items=[('AUTO','Automatic','Uses an opacity map or existing image alpha'),('MASK','Opacity file','Use the selected opacity map'),('ALPHA','Image alpha','Use the color image alpha channel'),('DARK','Dark pixels','Dark marks become opaque; white background disappears'),('LIGHT','Light pixels','White marks become opaque; black background disappears')])
    tint: FloatVectorProperty(name='Mask tint',subtype='COLOR',size=3,min=0,max=1,default=(.13,.24,.055),description='Color for dark/light masks or opacity-only textures; color images retain their own colors')
    decal_size: FloatProperty(name='Width',default=1.5,min=.02,max=100,subtype='DISTANCE')
    offset: FloatProperty(name='Surface gap',default=.008,min=.001,max=1,subtype='DISTANCE')

class TW_UL_Library(bpy.types.UIList):
    def draw_item(self,context,layout,data,item,icon,active_data,active_propname,index):
        path=item.color or item.opacity or item.emissive
        preview=_previews.get(path) if _previews else None
        row=layout.row()
        row.label(text=item.name,icon_value=preview.icon_id if preview else 0)
        count=sum(bool(getattr(item,r)) for r in core.ROLES)
        row.label(text=str(count)+' maps' if count>1 else 'Image')

class TW_OT_Scan(bpy.types.Operator):
    bl_idname='tw.scan'; bl_label='Scan folder'; bl_description='Find images and group related PBR maps by filename; never modifies the source folder'
    def execute(self,context):
        s=context.scene.tw_settings
        try: records,warnings=library.discover(folder(context),s.recursive)
        except (ValueError,OSError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}
        s.items.clear(); s.index=0
        _previews.clear()
        for record in records:
            item=s.items.add(); item.name=record['name']; item.source_folder=record['folder']
            for role,path in record['maps'].items(): setattr(item,role,path)
            image=item.color or item.opacity or item.emissive
            # Preview failures shouldn't hide an otherwise loadable texture set.
            if image not in _previews:
                try: _previews.load(image,image,'IMAGE')
                except Exception: pass
        s.status=f'{len(records)} textures / sets found'
        if warnings:
            s.status+=f'; {len(warnings)} scan notes'
            text=bpy.data.texts.get('Texture Workshop - Scan Notes') or bpy.data.texts.new('Texture Workshop - Scan Notes')
            text.clear(); text.write('\n'.join(warnings))
            self.report({'WARNING'},'Some duplicate or specialized maps were skipped. See Text Editor: Texture Workshop - Scan Notes.')
        elif not records: self.report({'WARNING'},'No supported images found in this folder.')
        return {'FINISHED'}

class TW_OT_Starter(bpy.types.Operator):
    bl_idname='tw.starter'; bl_label='Use starter textures'; bl_description='Point this category at the bundled example library'
    def execute(self,context):
        s=context.scene.tw_settings
        setattr(prefs(context),s.category.lower()+'_folder',str(Path(__file__).parent/'assets'/s.category.lower()))
        return bpy.ops.tw.scan()

class TW_OT_SaveFolders(bpy.types.Operator):
    bl_idname='tw.save_folders'; bl_label='Remember folders'; bl_description='Save Blender preferences, including the category library paths'
    def execute(self,context):
        bpy.ops.wm.save_userpref(); self.report({'INFO'},'Library folders saved in Blender preferences.'); return {'FINISHED'}

class TW_OT_EmptyItem(bpy.types.Operator):
    bl_idname='tw.empty_item'; bl_label='Choose files manually'; bl_description='Create a manual texture-set entry and select its maps below'
    def execute(self,context):
        s=context.scene.tw_settings; item=s.items.add(); item.name='Manual texture set'; s.index=len(s.items)-1; return {'FINISHED'}

class TW_OT_Base(bpy.types.Operator):
    bl_idname='tw.apply_base'; bl_label='Apply PBR material'; bl_options={'REGISTER','UNDO'}
    bl_description='Create and assign a new material to the active slot; keeps the old material datablock'
    def execute(self,context):
        try:
            ob=core.selected_mesh(context); item=current(context); maps=core.load_maps(item)
            if 'color' not in maps: raise ValueError('Choose a Color file for a base material.')
            from . import paint_uv
            uv_name=paint_uv.prepare(context,ob)
            mat=core.pbr_material(maps,item.name,uv_name=uv_name)
            old=ob.active_material
            if old: old.use_fake_user=True
            if ob.material_slots:
                ob.material_slots[ob.active_material_index].link='OBJECT'; ob.active_material=mat
            else:
                if ob.data.users>1: ob.data=ob.data.copy()
                ob.data.materials.append(mat)
            self.report({'INFO'},'PBR material assigned to active slot. Previous material retained; Ctrl+Z undoes.')
            return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_Paint(bpy.types.Operator):
    bl_idname='tw.paint'; bl_label='Paint selected material'; bl_options={'REGISTER','UNDO'}
    bl_description='Prepare physical paint UVs and paint the selected PBR maps, including glow, over every material slot'
    def execute(self,context):
        try:
            s=context.scene.tw_settings
            mat,node=material_paint.prepare(context,current(context),s.category,canvas_resolution(s),unique_paint_uv=s.unique_paint_uv,texel=s.texel_mm/1000)
            material_paint.activate(context,mat,node,paint_on_top=s.paint_on_top)
            self.report({'INFO'},'Painting '+current(context).name+(' above existing layers.' if s.paint_on_top else ' at its current layer position.'))
            return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_UpdateMaterial(bpy.types.Operator):
    bl_idname='tw.update_material'; bl_label='Update painted material'; bl_options={'REGISTER','UNDO'}
    bl_description='Apply changed texture set files to this material layer while keeping its painted mask'
    def execute(self,context):
        try:
            s=context.scene.tw_settings
            mat,node=material_paint.prepare(context,current(context),s.category,canvas_resolution(s),update_only=True)
            material_paint.activate(context,mat,node)
            self.report({'INFO'},'Texture maps updated. Painted mask preserved.'); return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_EraseMaterial(bpy.types.Operator):
    bl_idname='tw.erase_material'; bl_label='Erase selected material'; bl_options={'REGISTER','UNDO'}
    bl_description='Paint away only the selected texture set, revealing the existing surface below it'
    def execute(self,context):
        try:
            ob=core.selected_mesh(context); s=context.scene.tw_settings
            parts=material_paint.nodes_for(ob.active_material,material_paint.key(current(context),s.category))
            if not parts: raise ValueError('Paint this texture set once before using its eraser.')
            material_paint.activate_existing(context,material_paint.key(current(context),s.category),erase=True)
            return {'FINISHED'}
        except (ValueError,RuntimeError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_UpgradeLayer(bpy.types.Operator):
    bl_idname='tw.upgrade_layer'; bl_label='Enable latest layer controls'; bl_options={'REGISTER','UNDO'}
    bl_description='Upgrade this layer using stored textures; preserves paint and does not need the original library'
    def execute(self,context):
        try:
            parts=adjustment_parts(context)
            if not parts: raise ValueError('Activate a painted layer first.')
            mat,mask=material_paint.upgrade_existing(context,parts['mask']['tw_material_key'])
            material_paint.activate(context,mat,mask)
            return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}

class TW_OT_BrushMask(bpy.types.Operator):
    bl_idname='tw.brush_mask'; bl_label='Load brush mask'; bl_options={'REGISTER','UNDO'}
    bl_description='Load a grayscale brush shape: white paints, black leaves the surface untouched; independent of the PBR texture set'
    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default='*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.tga;*.exr;*.dds;*.bmp',options={'HIDDEN'})
    def invoke(self,context,event):
        context.window_manager.fileselect_add(self); return {'RUNNING_MODAL'}
    def execute(self,context):
        try:
            material_paint.set_brush_mask(context,self.filepath)
            self.report({'INFO'},'Brush mask loaded. Texture set controls the material; this image controls stroke coverage.')
            return {'FINISHED'}
        except (ValueError,RuntimeError,OSError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_RoundBrush(bpy.types.Operator):
    bl_idname='tw.round_brush'; bl_label='Round brush'; bl_options={'REGISTER','UNDO'}
    bl_description='Disconnect the brush mask without changing any painted pixels or material files'
    def execute(self,context):
        try:
            material_paint.active_brush(context).mask_texture=None
            return {'FINISHED'}
        except ValueError as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_Erase(bpy.types.Operator):
    bl_idname='tw.erase'; bl_label='Erase this category'; bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        try:
            ob=core.selected_mesh(context); mat=ob.active_material; category=context.scene.tw_settings.category
            node=next((n for n in mat.node_tree.nodes if n.get('tw_layer')==category and n.type=='TEX_IMAGE'),None) if mat and mat.use_nodes else None
            if node is None: raise ValueError('Paint this category once before using its eraser.')
            core.activate_paint(context,mat,node,erase=True); return {'FINISHED'}
        except (ValueError,RuntimeError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_Place(bpy.types.Operator):
    bl_idname='tw.place'; bl_label='Click surface to place decal'; bl_options={'REGISTER','UNDO'}
    bl_description='Select the target mesh, press this button, then click its surface. Escape cancels. Keeps full PBR texture maps'
    atlas_region: BoolProperty(default=False,options={'SKIP_SAVE'})
    def invoke(self,context,event):
        try:
            self.target=core.selected_mesh(context)
            if self.target.get('tw_decal'): raise ValueError('Select the building or target mesh, not an existing decal.')
            if self.atlas_region:
                from . import atlas
                self.maps=atlas.baked_maps(context.scene.tw_atlas)
                atlas.region(context.scene.tw_atlas)
            else:
                self.maps=core.load_maps(current(context)); core.coverage_mode(self.maps,context.scene.tw_settings.coverage)
            if context.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
            self.region=next(r for r in context.area.regions if r.type=='WINDOW')
            self.rv3d=context.space_data.region_3d
            context.area.header_text_set('Texture Workshop: click the selected mesh to place decal | Esc / Right-click cancels')
            context.window.cursor_modal_set('CROSSHAIR'); context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except (ValueError,RuntimeError,OSError) as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}
    def finish(self,context):
        context.area.header_text_set(None); context.window.cursor_modal_restore()
    def modal(self,context,event):
        if event.type in {'MIDDLEMOUSE','WHEELUPMOUSE','WHEELDOWNMOUSE','MOUSEMOVE'}:
            return {'PASS_THROUGH'}
        if event.type in {'ESC','RIGHTMOUSE'}:
            self.finish(context); return {'CANCELLED'}
        if event.type=='LEFTMOUSE' and event.value=='PRESS':
            xy=(event.mouse_x-self.region.x,event.mouse_y-self.region.y)
            if not (0<=xy[0]<self.region.width and 0<=xy[1]<self.region.height): return {'RUNNING_MODAL'}
            direction=view3d_utils.region_2d_to_vector_3d(self.region,self.rv3d,xy)
            origin=view3d_utils.region_2d_to_origin_3d(self.region,self.rv3d,xy)
            matrix=self.target.matrix_world; inv=matrix.inverted()
            hit,position,normal,index=self.target.ray_cast(inv@origin,(inv.to_3x3()@direction).normalized(),depsgraph=context.evaluated_depsgraph_get())
            if not hit: self.report({'INFO'},'Click a visible surface of the selected target mesh.'); return {'RUNNING_MODAL'}
            try:
                world_normal=(inv.transposed().to_3x3()@normal).normalized()
                if self.atlas_region:
                    from . import atlas
                    atlas.place_region_decal(context,self.maps,matrix@position,world_normal,self.target)
                else:
                    core.place_decal(context,self.maps,context.scene.tw_settings,matrix@position,world_normal,self.target)
                self.finish(context); return {'FINISHED'}
            except (ValueError,RuntimeError) as e:
                self.finish(context); self.report({'ERROR'},str(e)); return {'CANCELLED'}
        return {'RUNNING_MODAL'}

class TW_OT_Save(bpy.types.Operator):
    bl_idname='tw.save'; bl_label='Pack textures + save project'
    bl_description='Embed current paint pixels and imported textures in the .blend. Does not overwrite source texture files'
    def execute(self,context):
        try:
            count=core.pack_workshop_images()
            if bpy.data.filepath: bpy.ops.wm.save_mainfile()
            else: bpy.ops.wm.save_as_mainfile('INVOKE_DEFAULT')
            self.report({'INFO'},f'{count} images packed.'); return {'FINISHED'}
        except RuntimeError as e: self.report({'ERROR'},str(e)); return {'CANCELLED'}

class TW_OT_Help(bpy.types.Operator):
    bl_idname='tw.help'; bl_label='Quick guide'
    def execute(self,context):
        text=bpy.data.texts.get('Texture Workshop - Guide') or bpy.data.texts.new('Texture Workshop - Guide')
        text.clear(); text.write((Path(__file__).parent/'USER_GUIDE.txt').read_text(encoding='utf-8'))
        self.report({'INFO'},'Full guide added to Text Editor: Texture Workshop - Guide')
        return {'FINISHED'}
    def invoke(self,context,event): return context.window_manager.invoke_props_dialog(self,width=540)
    def draw(self,context):
        col=self.layout.column(align=True)
        for line in ['1. Select the building or another mesh.', '2. Choose a folder, Scan folder, and select a texture set.', '3. Click Paint selected material, then left-drag on the mesh.', 'The brush paints coverage; all selected PBR maps shade the surface.', 'Erase selected material reveals the surface underneath.', 'Changed file overrides: click Update painted material.', 'Each texture set keeps its own mask; newly added sets sit on top.', 'Texture tiling changes all source maps together, keeping the mask fixed.', 'Decal coverage and mask tint apply only to separately placed decals.', 'Existing UVs are reused: overlapping UVs will repeat paint.', 'Pack textures + save project preserves painting inside the .blend.', '', 'Click OK to add the full guide to the Text Editor.']:
            col.label(text=line)

class TW_PT_Main(bpy.types.Panel):
    bl_label='Texture Workshop'; bl_idname='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'
    def draw(self,context):
        layout=self.layout; s=context.scene.tw_settings
        row=layout.row(); row.label(text='1. Library',icon='FILE_FOLDER'); row.operator('tw.help',text='',icon='QUESTION')
        layout.prop(s,'category',text='')
        layout.prop(prefs(context),s.category.lower()+'_folder',text='Folder')
        if not getattr(prefs(context),s.category.lower()+'_folder'): layout.label(text='Empty folder uses bundled starters.',icon='INFO')
        row=layout.row(align=True); row.operator('tw.scan',icon='FILE_REFRESH'); row.operator('tw.starter',text='Starters')
        row=layout.row(align=True); row.prop(s,'recursive'); row.operator('tw.save_folders',text='',icon='FILE_TICK')
        layout.label(text=s.status)
        layout.template_list('TW_UL_Library','',s,'items',s,'index',rows=4)
        if s.items and 0<=s.index<len(s.items):
            item=s.items[s.index]; path=item.color or item.opacity
            if _previews is not None and path in _previews: layout.template_icon(icon_value=_previews[path].icon_id,scale=5)
            if item.source_folder not in ('','.'): layout.label(text=item.source_folder,icon='FILE_FOLDER')
        layout.operator('tw.empty_item',icon='ADD')

class TW_PT_Files(bpy.types.Panel):
    bl_label='Texture set files / overrides'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        try: item=current(context)
        except ValueError: self.layout.label(text='Scan or choose files manually first.'); return
        self.layout.prop(item,'name')
        for role in core.ROLES: self.layout.prop(item,role)
        self.layout.label(text='Normal: OpenGL; use Flip normal green for DX.')
        self.layout.label(text='Packed ORM is not auto-wired.')
        self.layout.operator('tw.update_material',icon='FILE_REFRESH')
        self.layout.label(text='Updates this set; keeps its painted mask.')

class TW_PT_Apply(bpy.types.Panel):
    bl_label='2. Apply / paint'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'
    def draw(self,context):
        col=self.layout; s=context.scene.tw_settings
        ob=context.active_object
        if ob is None or ob.type!='MESH': col.label(text='Select a mesh to begin.',icon='INFO')
        else: col.label(text='Target: '+ob.name,icon='MESH_DATA')
        col.prop(s,'resolution')
        if s.resolution=='AUTO': col.prop(s,'texel_mm')
        col.label(text='All faces / physical paint UVs',icon='CHECKMARK')
        col.prop(s,'paint_through')
        col.operator('tw.prepare_paint',icon='UV')
        col.operator('tw.repair_paint_faces',icon='MOD_TRIANGULATE')
        if ob and ob.type=='MESH' and ob.data.get('tw_paint_uv_report'):
            try:
                report=json.loads(ob.data['tw_paint_uv_report'])
                col.label(text=f"Last UV stretch: {report['distortion_max']:.4f}x")
            except (ValueError,KeyError):pass
        col.label(text='UVs rechecked when Paint is activated.')
        col.prop(s,'paint_on_top')
        col.operator('tw.paint',icon='BRUSH_DATA')
        col.operator('tw.erase_material',icon='BRUSH_DATA')
        mat=ob.active_material if ob and ob.type=='MESH' else None
        try: parts=material_paint.nodes_for(mat,material_paint.key(current(context),s.category))
        except ValueError: parts={}
        if parts:
            if len(ob.material_slots)>1:col.label(text='Controls: active material slot')
            controls=col.column(); controls.enabled=layers.is_local(context)
            controls.prop(parts['opacity'].inputs[1],'default_value',text='Layer opacity',slider=True)
            controls.prop(parts['tiling'].inputs['Scale'],'default_value',text='Texture tiling')
            if 'Edge breakup' in parts['surface'].inputs:
                controls.prop(parts['surface'].inputs['Edge breakup'],'default_value',text='Edge breakup',slider=True)
            if not layers.is_local(context): col.label(text='Click Paint to edit a local material.',icon='INFO')
        col.label(text='Left drag paints the active mask.')
        col.label(text='Brush controls coverage, not colour.')
        paint=context.scene.tool_settings.image_paint
        if context.mode=='PAINT_TEXTURE' and paint.brush:
            row=col.row(align=True); row.prop(paint.brush,'size',text='Brush size'); row.prop(paint.brush,'strength',text='Strength')
            if not parts or paint.canvas!=parts['mask'].image:
                col.label(text='Different mask active: click Paint above.',icon='ERROR')
            active=layers.active_parts(context)
            if active:
                col.label(text='Painting: '+layers.layer_name(active),icon='BRUSH_DATA')
                try:
                    _,entries,_=layers.stack(mat)
                    above=next(i for i,p in enumerate(entries) if p['mask']==active['mask'])
                    if above:col.label(text=f'{above} layer(s) above this paint target.',icon='INFO')
                except (ValueError,StopIteration):pass
        if mat and mat.use_nodes:
            opacity=next((control for control in mat.tw_layers if control.category==s.category),None)
            if opacity:
                old=col.box(); old.label(text='Earlier colour paint')
                old.prop(opacity,'value',text='Opacity',slider=True)
                old.operator('tw.erase',text='Erase earlier colour paint',icon='BRUSH_DATA')
        decal=col.box(); decal.label(text='Separate surface decal')
        decal.prop(s,'coverage')
        if s.coverage in {'DARK','LIGHT'}: decal.prop(s,'tint',text='Decal tint')
        decal.prop(s,'decal_size'); decal.prop(s,'offset')
        decal.operator('tw.place',icon='ORIENTATION_NORMAL')
        col.separator(); col.operator('tw.apply_base',icon='MATERIAL')
        col.label(text='PBR replaces active material slot; Undo available.')

class TW_PT_MaterialControls(bpy.types.Panel):
    bl_label='Painted material adjustments'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        col=self.layout; ob=context.active_object
        parts=adjustment_parts(context)
        if not parts: col.label(text='Paint the selected material first.'); return
        surface=parts['surface']
        if 'Hue' not in surface.inputs:
            col.operator('tw.upgrade_layer',text='Enable material adjustments'); return
        roles={n.name for n in surface.node_tree.nodes if n.type=='TEX_IMAGE'}
        col.label(text='Layer: '+layers.layer_name(parts))
        if not layers.is_local(context):
            col.label(text='Click the layer Paint button to edit locally.',icon='INFO'); return
        if parts['mix'].mute: col.label(text='Layer hidden; use its visibility button.',icon='INFO')
        for names,enabled in [(('Hue','Saturation','Value'),'Color' in roles),
                              (('Roughness minimum','Roughness maximum'),True),
                              (('Normal strength','Flip normal green'),bool({'Normal','Normal_Dx'} & roles)),
                              (('Height strength','Height distance'),'Height' in roles)]:
            box=col.column(align=True); box.enabled=enabled
            for name in names: box.prop(surface.inputs[name],'default_value',text=name)
            col.separator(factor=.4)
        glow=col.box(); glow.label(text='Glow / neon')
        if 'Glow intensity' in surface.inputs:
            glow.prop(surface.inputs['Glow colour'],'default_value',text='Glow colour')
            glow.prop(surface.inputs['Glow intensity'],'default_value',text='Glow intensity')
            glow.label(text='Paint reveals glow; erase removes it.')
            glow.label(text='Glow map multiplies this colour.' if 'Emissive' in roles else 'Solid glow colour; optional map in Files.')
            glow.label(text='0 = off. Tune final brightness in Fallout.')
            glow.operator('tw.export_glow',icon='EXPORT')
            glow.label(text='Exports this layer; uses its coverage UV.')
        else: glow.operator('tw.upgrade_layer',text='Enable glow controls')
        if 'Smoothspec' in roles:
            col.label(text='FO4: R specular / G smoothness')
            col.label(text='Principled reflection is an approximation.')
        col.label(text='Adjustments keep the painted mask intact.')
        if 'Paint relief' in surface.inputs:
            col.prop(surface.inputs['Paint relief'],'default_value',text='Paint relief')
            col.label(text='Negative: recessed | Positive: raised')
            col.label(text='Distance in Blender units; zero disables.')
        else: col.operator('tw.upgrade_layer',text='Enable painted relief')
        mask_controls=col.box(); mask_controls.label(text='Painted mask levels')
        if 'Mask black point' in surface.inputs:
            for name in ('Mask black point','Mask white point','Invert mask'):
                mask_controls.prop(surface.inputs[name],'default_value',text=name)
            if surface.inputs['Mask white point'].default_value<=surface.inputs['Mask black point'].default_value:
                mask_controls.label(text='Set white point above black point.',icon='ERROR')
            mask_controls.prop(parts['mask'],'interpolation',text='Mask filtering')
            mask_controls.label(text='Original painted pixels remain editable.')
        else: mask_controls.operator('tw.upgrade_layer')
        col.label(text='Height is bump; geometry stays unchanged.')

class TW_PT_Brush(bpy.types.Panel):
    bl_label='Material brush / mask'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'; bl_options={'DEFAULT_CLOSED'}
    def draw(self,context):
        col=self.layout
        try: brush=material_paint.active_brush(context)
        except ValueError: col.label(text='Click Paint selected material first.'); return
        row=col.row(align=True); row.prop(brush,'size'); row.prop(brush,'use_pressure_size',text='',icon='STYLUS_PRESSURE')
        row=col.row(align=True); row.prop(brush,'strength'); row.prop(brush,'use_pressure_strength',text='',icon='STYLUS_PRESSURE')
        col.prop(brush,'spacing')
        col.prop(brush,'stroke_method',text='Stroke')
        col.prop(brush,'use_smooth_stroke',text='Stabilize stroke')
        col.prop(brush,'curve_distance_falloff_preset' if hasattr(brush,'curve_distance_falloff_preset') else 'curve_preset',text='Falloff')
        row=col.row(align=True); row.operator('tw.brush_mask'); row.operator('tw.round_brush')
        if brush.mask_texture:
            image=brush.mask_texture.image
            col.label(text=image.name if image else 'No brush image')
            col.prop(brush.mask_texture_slot,'mask_map_mode',text='Mask mapping')
            col.prop(brush.mask_texture_slot,'angle',text='Mask angle')
            if brush.mask_texture_slot.mask_map_mode=='STENCIL':
                col.prop(brush,'mask_stencil_dimension',text='Stencil size')
                col.label(text='Alt + right-drag: move')
                col.label(text='Alt + Shift / Ctrl + right-drag: scale / rotate')
            else:
                col.prop(brush.mask_texture_slot,'use_rake',text='Follow stroke')
                col.prop(brush.mask_texture_slot,'use_random',text='Random rotation')
                if brush.mask_texture_slot.use_random: col.prop(brush.mask_texture_slot,'random_angle',text='Rotation range')
            col.prop(brush,'use_secondary_overlay_override',text='Hide mask overlay while painting')
        col.label(text='White reveals; black erases. X swaps them.')
        col.label(text='F: size | Shift F: strength')
        col.label(text='Brush settings persist when switching sets.')
        paint=context.scene.tool_settings.image_paint
        protection=col.box(); protection.label(text='Projection protection')
        protection.prop(context.active_object.data,'use_paint_mask',text='Selected faces only')
        protection.prop(paint,'use_occlude',text='Visible surfaces only')
        protection.prop(paint,'use_backface_culling',text='Ignore back faces')
        protection.prop(paint,'use_normal_falloff',text='Fade at grazing angles')
        if paint.use_normal_falloff: protection.prop(paint,'normal_angle',text='Fade angle')
        protection.prop(paint,'seam_bleed',text='UV seam bleed')

class TW_PT_Save(bpy.types.Panel):
    bl_label='3. Save'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'
    def draw(self,context):
        self.layout.operator('tw.save',icon='FILE_TICK')
        self.layout.label(text='Embeds images; source files stay unchanged.')

CLASSES=(TW_LayerOpacity,TW_Preferences,TW_Item,TW_Settings,TW_UL_Library,TW_OT_Scan,TW_OT_Starter,TW_OT_SaveFolders,TW_OT_EmptyItem,TW_OT_Base,TW_OT_Paint,TW_OT_UpdateMaterial,TW_OT_EraseMaterial,TW_OT_UpgradeLayer,TW_OT_BrushMask,TW_OT_RoundBrush,TW_OT_Erase,TW_OT_Place,TW_OT_Save,TW_OT_Help,TW_PT_Main,TW_PT_Files,TW_PT_Apply,TW_PT_MaterialControls,TW_PT_Brush,TW_PT_Save)
def register():
    global _previews
    for cls in CLASSES: bpy.utils.register_class(cls)
    bpy.types.Scene.tw_settings=PointerProperty(type=TW_Settings)
    bpy.types.Material.tw_layers=CollectionProperty(type=TW_LayerOpacity)
    _previews=bpy.utils.previews.new()
def unregister():
    global _previews
    if _previews is not None: bpy.utils.previews.remove(_previews); _previews=None
    del bpy.types.Scene.tw_settings
    del bpy.types.Material.tw_layers
    for cls in reversed(CLASSES): bpy.utils.unregister_class(cls)
