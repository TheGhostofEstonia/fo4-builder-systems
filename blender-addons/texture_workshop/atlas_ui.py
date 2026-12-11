"""Guided atlas authoring and vertex blend panels."""
from pathlib import Path
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from . import atlas, blending, core, ui
from .fo4_export import GAME_DATA, DEFAULT_NAMESPACE


class TW_Region(bpy.types.PropertyGroup):
    uid: StringProperty()
    name: StringProperty(name='Region name', default='Region')
    x: IntProperty(name='Left (px)', min=0, default=0)
    y: IntProperty(name='Bottom (px)', min=0, default=0)
    width: IntProperty(name='Width (px)', min=1, default=512)
    height: IntProperty(name='Height (px)', min=1, default=512)
    material: PointerProperty(name='Source material', type=bpy.types.Material)
    repeat_x: FloatProperty(name='Source repeat U', min=.01, max=100, default=1)
    repeat_y: FloatProperty(name='Source repeat V', min=.01, max=100, default=1)
    rotation: EnumProperty(name='Source rotation', items=[(str(v), str(v) + ' degrees', '') for v in (0, 90, 180, 270)])
    horizontal_trim: BoolProperty(name='Seamless horizontal trim', description='Must span the full atlas width. Leaves no horizontal gutter so U can repeat across the entire image')


class TW_AtlasSettings(bpy.types.PropertyGroup):
    name: StringProperty(name='Atlas name', default='My Trim Sheet')
    width: IntProperty(name='Atlas width', min=64, max=8192, default=2048)
    height: IntProperty(name='Atlas height', min=64, max=8192, default=2048)
    padding: IntProperty(name='Padding (px)', min=0, max=128, default=8)
    regions: CollectionProperty(type=TW_Region)
    index: IntProperty(default=0)
    columns: IntProperty(name='Columns', min=1, max=16, default=2)
    rows: IntProperty(name='Rows', min=1, max=16, default=2)
    split_ratio: FloatProperty(name='Split at', min=.05, max=.95, default=.5, subtype='FACTOR')
    preview: PointerProperty(type=bpy.types.Collection)
    material: PointerProperty(type=bpy.types.Material)
    color_image: PointerProperty(type=bpy.types.Image)
    roughness_image: PointerProperty(type=bpy.types.Image)
    metallic_image: PointerProperty(type=bpy.types.Image)
    opacity_image: PointerProperty(type=bpy.types.Image)
    normal_image: PointerProperty(type=bpy.types.Image)
    baked_signature: StringProperty()
    output_folder: StringProperty(name='Export folder', subtype='DIR_PATH', default=str(GAME_DATA/'Textures'/DEFAULT_NAMESPACE/'Atlases'))
    status: StringProperty(default='Create a grid, then split or resize the regions.')
    fit_mode: EnumProperty(name='UV fit', items=[('BOUNDS', 'Selected UV bounds', 'Fit the selected unwrapped UV group into the box'), ('FACE', 'Each quad face', 'Assign the entire box to each selected quad'), ('TRIM', 'Repeat U / match height', 'Full-width horizontal trim only; matches height and preserves UV aspect')])
    uv_rotation: EnumProperty(name='UV rotation', items=[(str(v), str(v) + ' degrees', '') for v in (0, 90, 180, 270)])
    flip_u: BoolProperty(name='Flip U')
    flip_v: BoolProperty(name='Flip V')
    trim_repeat: FloatProperty(name='Trim density', min=.01, max=100, default=1)
    subdivisions: IntProperty(name='Subdivision cuts', min=1, max=32, default=3)


class TW_UL_Regions(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.name, icon='MATERIAL' if item.material else 'ERROR')


ACTIONS = {
    'ADD': 'Add a configurable rectangle. Move it to unused atlas space before baking.',
    'REMOVE': 'Remove the selected layout definition. Source materials are retained.',
    'GRID': 'Fill an empty layout with a grid. Existing layouts are never replaced.',
    'SPLIT_X': 'Split the selected box left/right, preserving its material.',
    'SPLIT_Y': 'Split the selected box bottom/top, preserving its material.',
    'PREVIEW': 'Rebuild generated preview boxes from the layout. Custom objects are preserved.',
    'READ': 'Read moved/scaled preview boxes back into the pixel layout and validate them.',
    'SELECT': 'Select and frame this region in the viewport.',
    'LIBRARY': 'Create this region material from the selected texture set in the folder library.',
    'ACTIVE': 'Use the active object material as this region source.',
    'SOLID': 'Create an editable Principled material for this region.',
    'FIT': 'Assign the baked atlas and fit selected faces to the active region.',
    'BAKE': 'Bake color, roughness, metallic, opacity and OpenGL tangent normal maps. Supports direct Principled materials.',
    'EXPORT': 'Export PNGs and layout.json into a new version folder. Existing exports are preserved.',
    'BLEND': 'Add a PBR layer from the chosen library texture set, controlled by vertex colors.',
    'PAINT': 'Paint white onto the blend mask to reveal the overlay.',
    'ERASE': 'Paint black onto the blend mask to reveal the original surface.',
    'FILL': 'Fill the whole mesh blend mask with white.',
    'CLEAR': 'Fill the whole mesh blend mask with black.',
    'RESTORE': 'Restore the original active-slot material, retaining the painted mask.',
    'SUBDIVIDE': 'Subdivide this mesh without smoothing. More vertices give finer blend control.',
    'HELP': 'Open the atlas guide in a Blender text datablock.',
}


class TW_OT_Atlas(bpy.types.Operator):
    bl_idname = 'tw.atlas'
    bl_label = 'Texture Workshop Atlas'
    bl_options = {'REGISTER', 'UNDO'}
    action: EnumProperty(items=[(k, k.title(), v) for k, v in ACTIONS.items()])

    @classmethod
    def description(cls, context, properties):
        return ACTIONS.get(properties.action, cls.bl_label)

    def execute(self, context):
        s = context.scene.tw_atlas
        try:
            action = self.action
            if action == 'ADD':
                atlas.add_region(s)
            elif action == 'REMOVE':
                atlas.region(s)
                s.regions.remove(s.index)
                s.index = max(0, min(s.index, len(s.regions)-1))
            elif action == 'GRID':
                if s.regions:
                    raise ValueError('Grid creation requires an empty layout. Split existing boxes instead.')
                if min(s.width//s.columns, s.height//s.rows) <= s.padding*2+1:
                    raise ValueError('Grid cells are too small for the padding.')
                for y in range(s.rows):
                    for x in range(s.columns):
                        x0, y0 = round(x*s.width/s.columns), round(y*s.height/s.rows)
                        x1, y1 = round((x+1)*s.width/s.columns), round((y+1)*s.height/s.rows)
                        atlas.add_region(s, f'Box {y+1}.{x+1}', (x0, y0, x1-x0, y1-y0))
                s.index = 0
            elif action in {'SPLIT_X', 'SPLIT_Y'}:
                r = atlas.region(s)
                axis = 'width' if action == 'SPLIT_X' else 'height'
                size = getattr(r, axis)
                first = round(size*s.split_ratio)
                if min(first, size-first) <= s.padding*2+1:
                    raise ValueError('The split would make a box too small for its padding.')
                values = {k: getattr(r, k) for k in ('name', 'x', 'y', 'width', 'height', 'material', 'repeat_x', 'repeat_y', 'rotation', 'horizontal_trim')}
                setattr(r, axis, first)
                if action == 'SPLIT_X': r.horizontal_trim = False
                nr = atlas.add_region(s, values['name']+' B')
                for key, value in values.items():
                    if key != 'name': setattr(nr, key, value)
                setattr(nr, axis, size-first)
                if action == 'SPLIT_X': nr.x += first; nr.horizontal_trim = False
                else: nr.y += first
            elif action == 'PREVIEW':
                if context.mode != 'OBJECT': raise ValueError('Switch to Object Mode to update the layout.')
                collection = atlas.build_preview(context)
                bpy.ops.object.select_all(action='DESELECT')
                for ob in collection.objects:
                    if ob.get('tw_region'):
                        ob.select_set(True)
                        context.view_layer.objects.active = ob
                self.frame(context, top=True)
            elif action == 'READ':
                atlas.read_preview(context)
            elif action == 'SELECT':
                r = atlas.region(s)
                if not s.preview: raise ValueError('Build the layout preview first.')
                ob = next((o for o in s.preview.objects if o.get('tw_region') == r.uid), None)
                if ob is None: raise ValueError('Rebuild the layout preview first.')
                if context.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
                bpy.ops.object.select_all(action='DESELECT')
                ob.select_set(True)
                context.view_layer.objects.active = ob
                self.frame(context, top=True)
            elif action == 'LIBRARY':
                r = atlas.region(s)
                item = ui.current(context)
                maps = core.load_maps(item)
                r.material = core.pbr_material(maps, r.name)
                if 'opacity' in maps:
                    nt = r.material.node_tree
                    nt.links.new(nt.nodes['Opacity'].outputs['Color'], nt.nodes['Surface'].inputs['Alpha'])
                    r.material.surface_render_method = 'DITHERED'
            elif action == 'ACTIVE':
                obj = context.active_object
                if not obj or not obj.active_material: raise ValueError('Select an object with a material first.')
                atlas.surface(obj.active_material)
                atlas.region(s).material = obj.active_material
            elif action == 'SOLID':
                r = atlas.region(s)
                mat = bpy.data.materials.new('TW | ' + r.name)
                mat.use_nodes = True
                r.material = mat
            elif action == 'FIT':
                atlas.map_faces(context)
            elif action == 'BAKE':
                context.window_manager.progress_begin(0, 1)
                try: atlas.bake(context)
                finally: context.window_manager.progress_end()
                self.report({'INFO'}, s.status)
            elif action == 'EXPORT':
                self.report({'INFO'}, 'Exported to ' + str(atlas.export(s)))
            elif action == 'BLEND':
                item = ui.current(context)
                maps = core.load_maps(item)
                if 'color' not in maps: raise ValueError('Choose a texture set with a color map.')
                blending.build(context, maps, item.name)
                self.report({'INFO'}, 'Blend ready. Paint white to reveal it; black restores the base.')
            elif action in {'PAINT', 'ERASE'}:
                blending.paint(context, erase=action == 'ERASE')
            elif action in {'FILL', 'CLEAR'}:
                ob = blending.mesh(context)
                if not ob.active_material or not ob.active_material.get('tw_vertex_blend'):
                    raise ValueError('Create a vertex blend first.')
                attr = blending.mask_setup(ob)
                value = 1 if action == 'FILL' else 0
                for datum in attr.data: datum.color = (value, value, value, 1)
                ob.data.update()
            elif action == 'RESTORE':
                ob = blending.mesh(context)
                mat = ob.active_material
                if not mat or not mat.get('tw_vertex_blend'): raise ValueError('The active material has no Workshop blend.')
                mat.use_fake_user = True
                ob.active_material = mat.tw_blend.original
            elif action == 'SUBDIVIDE':
                ob = blending.mesh(context)
                if len(ob.data.polygons)*(s.subdivisions+1)**2 > 1000000:
                    raise ValueError('This would exceed one million faces. Reduce the subdivision cuts.')
                if context.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
                if ob.data.users > 1: ob.data = ob.data.copy()
                bpy.ops.object.mode_set(mode='EDIT')
                try:
                    bpy.ops.mesh.select_all(action='SELECT')
                    bpy.ops.mesh.subdivide(number_cuts=s.subdivisions, smoothness=0)
                finally: bpy.ops.object.mode_set(mode='OBJECT')
            elif action == 'HELP':
                text = bpy.data.texts.get('Texture Workshop - Atlas Guide') or bpy.data.texts.new('Texture Workshop - Atlas Guide')
                text.clear()
                text.write((Path(__file__).parent/'ATLAS_GUIDE.txt').read_text(encoding='utf-8'))
                self.report({'INFO'}, 'Guide added to Text Editor: Texture Workshop - Atlas Guide')
            return {'FINISHED'}
        except (ValueError, RuntimeError, OSError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}

    @staticmethod
    def frame(context, top=False):
        if context.area and context.area.type == 'VIEW_3D':
            area = context.area
            window = next(r for r in area.regions if r.type == 'WINDOW')
            with context.temp_override(region=window):
                if top: bpy.ops.view3d.view_axis(type='TOP')
                bpy.ops.view3d.view_selected(use_all_regions=False)
            area.spaces.active.shading.type = 'MATERIAL'


def button(layout, action, label, icon='NONE'):
    op = layout.operator('tw.atlas', text=label, icon=icon)
    op.action = action


class TW_PT_Atlas(bpy.types.Panel):
    bl_label = 'Atlas & Trim Workshop'
    bl_idname = 'TW_PT_atlas'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Atlas Lab'
    def draw(self, context):
        s = context.scene.tw_atlas
        col = self.layout
        row = col.row()
        row.label(text='1. Plan the texture sheet', icon='UV')
        button(row, 'HELP', '', 'QUESTION')
        col.prop(s, 'name', text='Name')
        row = col.row(align=True); row.prop(s, 'width', text='Width'); row.prop(s, 'height', text='Height')
        col.prop(s, 'padding')
        if not s.regions:
            row = col.row(align=True); row.prop(s, 'columns'); row.prop(s, 'rows')
            button(col, 'GRID', 'Create grid', 'MESH_GRID')
        col.template_list('TW_UL_Regions', '', s, 'regions', s, 'index', rows=5)
        row = col.row(align=True); button(row, 'ADD', 'Add box', 'ADD'); button(row, 'REMOVE', 'Remove', 'REMOVE')
        if s.regions:
            r = atlas.region(s)
            box = col.box(); box.prop(r, 'name', text='Name')
            box.label(text='Box bounds (pixels)')
            row = box.row(align=True); row.prop(r, 'x', text='X'); row.prop(r, 'y', text='Y')
            row = box.row(align=True); row.prop(r, 'width', text='W'); row.prop(r, 'height', text='H')
            box.prop(r, 'horizontal_trim')
            box.prop(s, 'split_ratio', slider=True)
            row = box.row(align=True); button(row, 'SPLIT_X', 'Split X'); button(row, 'SPLIT_Y', 'Split Y')
        try: atlas.validate(s)
        except ValueError as exc:
            col.label(text=str(exc), icon='ERROR')
        row = col.row(align=True); button(row, 'PREVIEW', 'Build / refresh layout', 'FILE_REFRESH'); button(row, 'SELECT', '', 'RESTRICT_SELECT_OFF')
        button(col, 'READ', 'Read moved / scaled boxes', 'IMPORT')
        col.label(text='Coordinates start at the bottom-left.')


class TW_PT_AtlasMaterial(bpy.types.Panel):
    bl_label = '2. Region material'
    bl_parent_id = 'TW_PT_atlas'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Atlas Lab'
    def draw(self, context):
        s = context.scene.tw_atlas; col = self.layout
        if not s.regions: col.label(text='Create a region first.'); return
        r = atlas.region(s)
        col.prop(r, 'material', text='Material')
        row = col.row(align=True); button(row, 'ACTIVE', 'Use active material'); button(row, 'SOLID', 'New material', 'ADD')
        if r.material and r.material.use_nodes:
            try:
                shader, output = atlas.surface(r.material)
                for name in ('Base Color', 'Roughness', 'Metallic'):
                    if not shader.inputs[name].is_linked: col.prop(shader.inputs[name], 'default_value', text=name)
            except ValueError: col.label(text='Bake requires a direct Principled surface.', icon='ERROR')
        row = col.row(align=True); row.prop(r, 'repeat_x', text='Repeat U'); row.prop(r, 'repeat_y', text='V')
        col.prop(r, 'rotation', text='Rotation')
        button(col, 'LIBRARY', 'Use library set for this region', 'MATERIAL')


class TW_PT_AtlasLibrary(bpy.types.Panel):
    bl_label = 'Texture folders / blend source'
    bl_parent_id = 'TW_PT_atlas'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Atlas Lab'; bl_options = {'DEFAULT_CLOSED'}
    def draw(self, context):
        s = context.scene.tw_settings; col = self.layout
        col.prop(s, 'category', text='')
        col.prop(ui.prefs(context), s.category.lower()+'_folder', text='Folder')
        row = col.row(align=True); row.operator('tw.scan'); row.operator('tw.starter', text='Starters')
        col.prop(s, 'recursive')
        col.template_list('TW_UL_Library', 'atlas', s, 'items', s, 'index', rows=3)
        if s.items:
            item = ui.current(context)
            path = item.color or item.opacity
            if ui._previews is not None and path in ui._previews:
                col.template_icon(icon_value=ui._previews[path].icon_id, scale=4)
        col.label(text='File overrides are in the Texture Lab tab.')


class TW_PT_AtlasBake(bpy.types.Panel):
    bl_label = '3. Bake / export atlas'
    bl_parent_id = 'TW_PT_atlas'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Atlas Lab'
    def draw(self, context):
        s = context.scene.tw_atlas; col = self.layout
        button(col, 'BAKE', 'Bake 5 texture maps', 'RENDER_STILL')
        col.label(text='Color / Roughness / Metallic')
        col.label(text='Opacity / OpenGL Normal')
        if s.baked_signature:
            col.label(text='Layout changed: rebake needed' if atlas.signature(s) != s.baked_signature else 'Baked atlas is available', icon='INFO')
        col.label(text='Rebake after editing source shader nodes.')
        col.prop(s, 'output_folder', text='Folder')
        button(col, 'EXPORT', 'Export PNGs + layout', 'EXPORT')
        col.operator('tw.save', text='Pack textures + save project', icon='FILE_TICK')


class TW_PT_AtlasMapping(bpy.types.Panel):
    bl_label = '4. Map faces / place decals'
    bl_parent_id = 'TW_PT_atlas'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Atlas Lab'
    def draw(self, context):
        s = context.scene.tw_atlas; col = self.layout
        col.label(text='Select target faces in Edit Mode.')
        col.prop(s, 'fit_mode')
        col.prop(s, 'uv_rotation', text='Rotation')
        row = col.row(align=True); row.prop(s, 'flip_u'); row.prop(s, 'flip_v')
        if s.fit_mode == 'TRIM': col.prop(s, 'trim_repeat')
        button(col, 'FIT', 'Map faces to selected region', 'UV')
        col.separator()
        col.label(text='Decal: select a target in Object Mode.')
        row = col.row(align=True); row.prop(context.scene.tw_settings, 'decal_size', text='Width'); row.prop(context.scene.tw_settings, 'offset', text='Gap')
        op = col.operator('tw.place', text='Click surface: atlas region', icon='ORIENTATION_NORMAL'); op.atlas_region = True
        op = col.operator('tw.place', text='Click surface: library decal'); op.atlas_region = False


class TW_PT_VertexBlend(bpy.types.Panel):
    bl_label = '5. Vertex material blending'
    bl_parent_id = 'TW_PT_atlas'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Atlas Lab'
    def draw(self, context):
        col = self.layout; ob = context.active_object
        col.label(text='Uses the selected library set as a layer.')
        button(col, 'BLEND', 'Add vertex blend to active material', 'GROUP_VCOL')
        mat = ob.active_material if ob and ob.type == 'MESH' else None
        if mat and mat.get('tw_vertex_blend'):
            controls = mat.tw_blend
            col.prop(controls, 'amount', slider=True); col.prop(controls, 'detail'); col.prop(controls, 'tiling')
            col.prop_search(controls, 'uv_name', ob.data, 'uv_layers', text='UV map')
            row = col.row(align=True); button(row, 'PAINT', 'Paint layer', 'BRUSH_DATA'); button(row, 'ERASE', 'Erase layer', 'BRUSH_DATA')
            row = col.row(align=True); button(row, 'FILL', 'Fill mask'); button(row, 'CLEAR', 'Clear mask')
            button(col, 'RESTORE', 'Restore base material', 'LOOP_BACK')
        if ob and ob.type == 'MESH': col.label(text=f'{len(ob.data.vertices):,} vertices on this mesh')
        row = col.row(align=True); row.prop(context.scene.tw_atlas, 'subdivisions', text='Cuts'); button(row, 'SUBDIVIDE', 'Add vertices')
        col.label(text='White reveals layer; black reveals base.')


CLASSES = (TW_Region, TW_AtlasSettings, TW_UL_Regions, TW_OT_Atlas, TW_PT_Atlas, TW_PT_AtlasMaterial, TW_PT_AtlasLibrary, TW_PT_AtlasBake, TW_PT_AtlasMapping, TW_PT_VertexBlend)


def register():
    for cls in CLASSES: bpy.utils.register_class(cls)
    bpy.types.Scene.tw_atlas = PointerProperty(type=TW_AtlasSettings)


def unregister():
    del bpy.types.Scene.tw_atlas
    for cls in reversed(CLASSES): bpy.utils.unregister_class(cls)
