from pathlib import Path
import bpy, json, numpy as np, texture_workshop
from texture_workshop import material_paint, layers, ui

context=bpy.context
obj=context.active_object
paint=context.scene.tool_settings.image_paint
brush=paint.brush
def image_info(im):
    if not im:return None
    w,h=im.size
    data={'name':im.name,'size':[w,h],'dirty':im.is_dirty,'source':im.source,'path':im.filepath}
    if w and h and im.get('tw_material_mask'):
        pixels=np.empty(w*h*4,np.float32);im.pixels.foreach_get(pixels)
        channel=pixels.reshape(h,w,4)[:,:,0]
        samples=channel[np.linspace(0,h-1,64,dtype=int)[:,None],np.linspace(0,w-1,64,dtype=int)[None,:]].ravel().tolist()
        data.update(sample_min=min(samples),sample_max=max(samples),sample_mean=sum(samples)/len(samples),nonzero=sum(v>.001 for v in samples),white=sum(v>.99 for v in samples))
    return data

report={'file':bpy.data.filepath,'dirty':bpy.data.is_dirty,'mode':context.mode,'object':obj.name,
        'addon_version':list(texture_workshop.bl_info['version']),
        'paint_mode':paint.mode,'canvas':image_info(paint.canvas),'active_slot':obj.active_material_index,
        'uvs':[{'name':u.name,'active':u==obj.data.uv_layers.active,'render':u.active_render} for u in obj.data.uv_layers],
        'brush':{k:str(getattr(brush,k,None)) for k in ('name','size','strength','color','secondary_color','blend','texture','mask_texture','stroke_method','use_pressure_strength','use_pressure_size','use_alpha')},
        'unified':{k:str(getattr(paint.unified_paint_settings,k,None)) for k in ('use_unified_color','use_unified_strength','use_unified_size')},
        'materials':[]}
if brush.mask_texture:
    report['brush_mask']={'mapping':brush.mask_texture_slot.mask_map_mode,
                         'image':image_info(brush.mask_texture.image),'alpha':brush.mask_texture.use_alpha}
try:report['selected_item']={k:getattr(ui.current(context),k) for k in ('name','source_folder',*ui.core.ROLES)}
except Exception as error:report['selected_item_error']=str(error)
for index,slot in enumerate(obj.material_slots):
    mat=slot.material
    row={'slot':index,'name':mat.name if mat else None,'faces':sum(p.material_index==index for p in obj.data.polygons)}
    if mat and mat.use_nodes:
        row.update(active_node=mat.node_tree.nodes.active.name if mat.node_tree.nodes.active else None,
                   paint_active_slot=mat.paint_active_slot,paint_images=[im.name if im else None for im in mat.texture_paint_images],layers=[])
        output,entries,base=layers.stack(mat)
        row['stack']=[{'key':e['mask']['tw_material_key'],'name':layers.layer_name(e)} for e in entries]
        for key in {n.get('tw_material_key') for n in mat.node_tree.nodes if n.get('tw_material_part')=='mask'}:
            p=material_paint.nodes_for(mat,key)
            surf=p.get('surface')
            row['layers'].append({'key':key,'mask':image_info(p['mask'].image),'uv':p['uv'].uv_map,
                'opacity':p['opacity'].inputs[1].default_value,'mix_muted':p['mix'].mute,
                'surface':surf.node_tree.name,
                'controls':{s.name:str(s.default_value) for s in surf.inputs if hasattr(s,'default_value') and not s.is_linked},
                'maps':[{'node':n.name,'image':n.image.name if n.image else None,'size':list(n.image.size) if n.image else None} for n in surf.node_tree.nodes if n.type=='TEX_IMAGE'],
                'mix_inputs':[[l.from_node.name+':'+l.from_socket.name for l in s.links] for s in p['mix'].inputs],
                'mix_outputs':[l.to_node.name+':'+l.to_socket.name for l in p['mix'].outputs[0].links]})
    report['materials'].append(row)
Path(__file__).with_name('live-before.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('Saved read-only paint diagnosis.')
