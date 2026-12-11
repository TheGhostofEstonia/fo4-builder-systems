from pathlib import Path
import bpy,importlib,json,hashlib,traceback,numpy as np
import texture_workshop
from texture_workshop import ui,core,material_paint,paint_uv,bake,uv_audit,layers
root=Path(__file__).parent;ctx=bpy.context;area=ctx.area
report={'version':'2.10.0'}

def snapshot(group):
    result={}
    for prop in group.bl_rna.properties:
        name=prop.identifier
        if name=='rna_type':continue
        value=getattr(group,name)
        if prop.type=='COLLECTION':result[name]=[snapshot(item) for item in value]
        elif not prop.is_readonly:result[name]=tuple(value) if getattr(prop,'is_array',False) else value
    return result

def restore(group,values):
    for name,value in values.items():
        if isinstance(value,list):continue
        setattr(group,name,value)
    for name,value in values.items():
        if isinstance(value,list):
            collection=getattr(group,name);collection.clear()
            for item in value:restore(collection.add(),item)

try:
    obj=core.selected_mesh(ctx);old_mesh=obj.data
    coords=np.array([tuple(v.co) for v in old_mesh.vertices]);matrix=obj.matrix_world.copy()
    old_uvs={u.name:np.array([tuple(d.uv) for d in u.data]) for u in old_mesh.uv_layers}
    parts=layers.active_parts(ctx);key=parts['mask']['tw_material_key'] if parts else None
    paint=ctx.scene.tool_settings.image_paint
    detail=bool(parts and 'detail_mask' in parts and paint.canvas==parts['detail_mask'].image)
    brush=paint.brush;erase=bool(brush and 'Erase' in brush.name)
    brush_values={n:getattr(brush,n) for n in ('size','strength','spacing','stroke_method','mask_texture')} if brush else {}
    image_hashes={}
    for image in bpy.data.images:
        if image.has_data and image.type!='RENDER_RESULT' and (image.get('tw_material_mask') or image.get('tw_canvas') or image.is_dirty):
            image_hashes[image.name]=hashlib.sha256(core.pixels(image).tobytes()).hexdigest();image.pack()
    bpy.ops.wm.save_as_mainfile(filepath=str(root/'live-before.blend'),copy=True)
    settings={s:snapshot(s.tw_settings) for s in bpy.data.scenes}
    old_layers={m:[snapshot(item) for item in m.tw_layers] for m in bpy.data.materials}
    pref=snapshot(ctx.preferences.addons['texture_workshop'].preferences)
    scene=ctx.scene;selected=list(ctx.selected_objects)
    before=uv_audit.measure(obj,parts['uv'].uv_map if parts else old_mesh.uv_layers.active.name,4096,4096)
    ui.unregister()
    for module in (core,paint_uv,material_paint,bake,ui,texture_workshop):importlib.reload(module)
    ui.register();paint_uv.register()
    for s,values in settings.items():restore(s.tw_settings,values)
    for mat,items in old_layers.items():
        mat.tw_layers.clear()
        for item in items:restore(mat.tw_layers.add(),item)
    restore(ctx.preferences.addons['texture_workshop'].preferences,pref)
    name=paint_uv.prepare(ctx,obj)
    if key:
        p=material_paint.nodes_for(obj.active_material,key)
        material_paint.activate(ctx,obj.active_material,p['detail_mask' if detail else 'mask'],erase=erase)
    if brush:
        for name_,value in brush_values.items():setattr(paint.brush,name_,value)
    after=uv_audit.measure(obj,name,4096,4096)
    assert after['distortion_max']<1.02 and not after['degenerate_faces']
    assert np.array_equal(coords,np.array([tuple(v.co) for v in obj.data.vertices])) and obj.matrix_world==matrix
    assert all(np.array_equal(value,np.array([tuple(d.uv) for d in obj.data.uv_layers[name_].data])) for name_,value in old_uvs.items())
    assert all(hashlib.sha256(core.pixels(bpy.data.images[name_]).tobytes()).hexdigest()==digest for name_,digest in image_hashes.items())
    assert ctx.scene==scene and set(ctx.selected_objects)==set(selected) and ctx.active_object==obj
    assert snapshot(scene.tw_settings)['items']==settings[scene]['items']
    report.update(object=obj.name,before_stretch=before['distortion_max'],after_stretch=after['distortion_max'],
        transferred_masks=json.loads(obj.data['tw_paint_uv_report'])['transferred_masks'],
        original_geometry_uvs_pixels_preserved=True,library_and_selection_preserved=True,
        normal_falloff=paint.use_normal_falloff,backface_culling=paint.use_backface_culling,
        paint_mode=paint.mode,canvas=paint.canvas.name if paint.canvas else '',
        library_folder=ctx.preferences.addons['texture_workshop'].preferences.custom_folder)
    area.type='VIEW_3D'
    bpy.ops.wm.save_as_mainfile(filepath=str(root/'live-after.blend'),copy=True)
except Exception:
    report['error']=traceback.format_exc();raise
finally:
    area.type='VIEW_3D';(root/'live-verification.json').write_text(json.dumps(report,indent=2))
