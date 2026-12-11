"""Inspect and edit the existing painted shader stack without duplicating its state."""
import bpy
from bpy.props import StringProperty, BoolProperty, EnumProperty
from . import core, material_paint


def is_local(context):
    obj=context.active_object
    mat=obj.active_material if obj and obj.type=='MESH' else None
    return bool(mat and not mat.library and mat.users<=1+int(mat.use_fake_user)
                and (obj.data.users==1 or obj.material_slots[obj.active_material_index].link=='OBJECT'))


def active_parts(context):
    obj=context.active_object
    mat=obj.active_material if obj and obj.type=='MESH' else None
    if not mat or not mat.use_nodes: return {}
    canvas=context.scene.tool_settings.image_paint.canvas
    matches=[n for n in mat.node_tree.nodes if n.get('tw_material_part') in {'mask','detail_mask'}
             and n.type=='TEX_IMAGE' and n.image==canvas and canvas is not None]
    if len(matches)!=1: return {}
    parts=material_paint.nodes_for(mat,matches[0]['tw_material_key'])
    return parts if {'mask','surface','uv','tiling','opacity','coverage','mix'}.issubset(parts) else {}


class _Index:
    """One pass over a node tree. Socket.links scans every link of the tree on each
    access, so panel redraws look links and tagged layer nodes up here instead."""
    def __init__(self,nt):
        self.incoming={};self.outgoing={};self.parts={};self.names={};self.mix_keys=[]
        for link in nt.links:
            self.incoming.setdefault(link.to_socket.as_pointer(),[]).append(link)
            self.outgoing.setdefault(link.from_socket.as_pointer(),[]).append(link)
        for n in nt.nodes:
            key=n.get('tw_material_key');part=n.get('tw_material_part')
            if part=='mix':self.mix_keys.append(key)
            if key is not None:
                self.parts.setdefault(key,{})[part]=n
                self.names.setdefault(key,[]).append(part)

    def linked(self,socket):
        links=self.incoming.get(socket.as_pointer(),())
        return links[0].from_socket if len(links)==1 else None

    def links_from(self,socket):
        return self.outgoing.get(socket.as_pointer(),[])


def stack(material,strict=False):
    """Return connected layers top-first, plus the untouched underlying shader.

    A custom shader may be the base. Reordering is restricted to an unbranched
    chain of complete Workshop layers ending directly at Material Output.
    """
    if not material or not material.use_nodes: return None,[],None
    nt=material.node_tree
    output=next((n for n in nt.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output),None)
    if output is None: return None,[],None
    index=_Index(nt)
    sink=output.inputs['Surface']; source=index.linked(sink); result=[]; seen=set()
    required={'mix','mask','surface','uv','tiling','opacity','coverage'}
    while source and source.node.get('tw_material_part')=='mix':
        mix=source.node; key=mix.get('tw_material_key')
        if not key or key in seen:
            raise ValueError('Painted layer stack contains a cycle or duplicate layer key. Restore its shader links first.')
        seen.add(key)
        parts=dict(index.parts.get(key,{}))
        names=index.names.get(key,[])
        expected={'mix':'MIX_SHADER','mask':'TEX_IMAGE','surface':'GROUP','uv':'UVMAP',
                  'tiling':'VECT_MATH','opacity':'MATH','coverage':'MATH'}
        if (not required.issubset(parts) or len(names)!=len(set(names))
                or parts['mix']!=mix or mix.type!='MIX_SHADER'
                or any(parts[part].type!=kind for part,kind in expected.items())
                or parts['mask'].image is None or not parts['surface'].outputs.get('Surface')):
            raise ValueError('A painted layer is incomplete. Restore its nodes before editing the stack.')
        if strict:
            feeds=index.links_from(source)
            if len(feeds)!=1 or feeds[0].to_socket!=sink:
                raise ValueError('A painted shader feeds custom side links. Restore a linear stack before reordering.')
            if (index.linked(mix.inputs[0])!=parts['coverage'].outputs[0]
                    or index.linked(mix.inputs[2])!=parts['surface'].outputs.get('Surface')):
                raise ValueError('A painted layer has custom shader links. Restore its standard links before reordering.')
        result.append(parts)
        sink=mix.inputs[1]; source=index.linked(sink)
        if source is None:
            raise ValueError('A painted layer has no underlying surface. Restore its first shader input.')
    if strict and any(key not in seen for key in index.mix_keys):
        raise ValueError('Painted layers are outside the main stack. Restore their shader links before reordering.')
    return output,result,source


def layer_name(parts):
    parent=parts['surface'].parent
    text=parent.label if parent else parts['mask'].image.name
    return text.removeprefix('Painted PBR | ').strip() or 'Painted material'


def _find(entries,layer_key):
    for index,parts in enumerate(entries):
        if parts['mix'].get('tw_material_key')==layer_key: return index,parts
    raise ValueError('That layer is no longer in the active material stack.')


def _connect_stack(material,output,entries,base):
    previous=base
    for parts in reversed(entries):
        material.node_tree.links.new(previous,parts['mix'].inputs[1])
        previous=parts['mix'].outputs[0]
    material.node_tree.links.new(previous,output.inputs['Surface'])


def bring_to_top(material,layer_key):
    """Reorder a caller-owned material without changing masks or layer controls."""
    output,entries,base=stack(material,strict=True)
    index,_=_find(entries,layer_key)
    if index==0:return False
    entries.insert(0,entries.pop(index))
    _connect_stack(material,output,entries,base)
    return True


def move(context,layer_key,direction):
    if direction not in {'UP','DOWN'}: raise ValueError('Choose Up or Down for the layer move.')
    obj=core.selected_mesh(context)
    _,entries,_=stack(obj.active_material,strict=True)
    index,_=_find(entries,layer_key)
    destination=index+(-1 if direction=='UP' else 1)
    if not 0<=destination<len(entries): raise ValueError('This layer is already at the end of the stack.')
    # Copy first: links on another object's shared material must remain untouched.
    material=core.owned_material(obj)
    output,entries,base=stack(material,strict=True)
    entries[index],entries[destination]=entries[destination],entries[index]
    _connect_stack(material,output,entries,base)
    return material


def toggle_visibility(context,layer_key):
    obj=core.selected_mesh(context)
    _,entries,_=stack(obj.active_material)
    _find(entries,layer_key)
    material=core.owned_material(obj)
    _,entries,_=stack(material)
    _,parts=_find(entries,layer_key)
    # Native node bypass uses the underlying Shader input, retaining opacity.
    parts['mix'].mute=not parts['mix'].mute
    return material


class TW_OT_LayerPaint(bpy.types.Operator):
    bl_idname='tw.layer_paint'; bl_label='Paint existing layer'; bl_options={'REGISTER','UNDO'}
    bl_description='Resume this mask without requiring its library entry or source files'
    layer_key: StringProperty(options={'HIDDEN'})
    erase: BoolProperty(default=False,options={'HIDDEN'})
    def execute(self,context):
        try:
            material_paint.activate_existing(context,self.layer_key,erase=self.erase)
            # Resume drawing visibly, after activate_existing has isolated ownership.
            parts=material_paint.nodes_for(context.active_object.active_material,self.layer_key)
            if parts['mix'].mute:
                parts['mix'].mute=False
                self.report({'INFO'},'Layer shown for painting.')
            return {'FINISHED'}
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}


class TW_OT_LayerVisibility(bpy.types.Operator):
    bl_idname='tw.layer_visibility'; bl_label='Show / hide painted layer'; bl_options={'REGISTER','UNDO'}
    bl_description='Bypass this painted layer while keeping its opacity and mask'
    layer_key: StringProperty(options={'HIDDEN'})
    def execute(self,context):
        try:
            toggle_visibility(context,self.layer_key); return {'FINISHED'}
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}


class TW_OT_LayerMove(bpy.types.Operator):
    bl_idname='tw.layer_move'; bl_label='Move painted layer'; bl_options={'REGISTER','UNDO'}
    bl_description='Move this layer in the painted material stack without changing any mask pixels'
    layer_key: StringProperty(options={'HIDDEN'})
    direction: EnumProperty(items=[('UP','Up','Move toward the visible top'),('DOWN','Down','Move toward the base')])
    def execute(self,context):
        try:
            move(context,self.layer_key,self.direction); return {'FINISHED'}
        except (ValueError,RuntimeError) as error:
            self.report({'ERROR'},str(error)); return {'CANCELLED'}


class TW_PT_PaintedLayers(bpy.types.Panel):
    bl_label='Painted material layers'; bl_parent_id='TW_PT_main'
    bl_space_type='VIEW_3D'; bl_region_type='UI'; bl_category='Texture Lab'
    def draw(self,context):
        col=self.layout; obj=context.active_object
        material=obj.active_material if obj and obj.type=='MESH' else None
        try: _,entries,_=stack(material)
        except ValueError as error: col.label(text=str(error),icon='ERROR'); return
        if not entries:
            if material and material.use_nodes and any(n.get('tw_material_part')=='mix' for n in material.node_tree.nodes):
                col.label(text='Painted layers use custom output links.',icon='INFO')
                col.label(text='Restore their connection to Material Output.')
            else: col.label(text='Paint a material to add its first layer.')
            return
        try: stack(material,strict=True); reorder=True
        except ValueError: reorder=False
        current=active_parts(context)
        local=is_local(context)
        col.label(text='Top layers cover layers below.')
        for index,parts in enumerate(entries):
            key=parts['mix']['tw_material_key']
            box=col.box(); row=box.row(align=True)
            row.label(text=layer_name(parts),icon='RADIOBUT_ON' if current and current['mask']==parts['mask'] else 'MATERIAL')
            op=row.operator('tw.layer_visibility',text='',icon='HIDE_ON' if parts['mix'].mute else 'HIDE_OFF'); op.layer_key=key
            actions=box.row(align=True)
            op=actions.operator('tw.layer_paint',text='Paint',icon='BRUSH_DATA'); op.layer_key=key
            op=actions.operator('tw.layer_paint',text='Erase',icon='BRUSH_DATA'); op.layer_key=key; op.erase=True
            for direction,icon,enabled in [('UP','TRIA_UP',index>0),('DOWN','TRIA_DOWN',index<len(entries)-1)]:
                button=actions.row(align=True); button.enabled=reorder and enabled
                op=button.operator('tw.layer_move',text='',icon=icon); op.layer_key=key; op.direction=direction
            slider=box.row(); slider.enabled=local
            slider.prop(parts['opacity'].inputs[1],'default_value',text='Opacity',slider=True)
            if parts['mix'].mute: box.label(text='Hidden: unhide to see painted changes.',icon='INFO')
        if not local: col.label(text='Click Paint to edit this object independently.',icon='INFO')
        if not reorder: col.label(text='Custom shader links prevent reordering.',icon='INFO')


CLASSES=(TW_OT_LayerPaint,TW_OT_LayerVisibility,TW_OT_LayerMove,TW_PT_PaintedLayers)


def register():
    for cls in CLASSES: bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES): bpy.utils.unregister_class(cls)
