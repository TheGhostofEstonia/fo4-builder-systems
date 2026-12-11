import bpy, json, hashlib, struct, importlib.util, math
from pathlib import Path
from mathutils import Vector
root=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4')
out=root/'Tools/TextureWorkshop/nif-export-upgrade'
source=root/'Data/Meshes/000UPT/001/baked_mesh.blend'
addon=Path(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons')
spec=importlib.util.spec_from_file_location('audit_bgsm',str(addon/'io_scene_nifly/pyn/bgsmaterial.py'))
bgsm=importlib.util.module_from_spec(spec);spec.loader.exec_module(bgsm)
def fileinfo(p):
 return {'path':str(p),'size':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
def dds(p):
 raw=p.read_bytes();r=fileinfo(p);r.update(height=struct.unpack_from('<I',raw,12)[0],width=struct.unpack_from('<I',raw,16)[0],mips=struct.unpack_from('<I',raw,28)[0],fourcc=raw[84:88].decode('ascii'))
 if r['fourcc']=='DX10':r['dxgi']=struct.unpack_from('<I',raw,128)[0]
 return r
bpy.ops.wm.open_mainfile(filepath=str(source))
report={'blender_version':bpy.app.version_string,'source':fileinfo(source),'scenes':[s.name for s in bpy.data.scenes], 'meshes':[],'maps':[dds(p) for p in sorted((root/'Data/Textures/000UPT/001').glob('*'))]}
for o in bpy.data.objects:
 if o.type!='MESH':continue
 m=o.data;m.calc_loop_triangles();uv=m.uv_layers.active
 points=[o.matrix_world @ v.co for v in m.vertices]
 degenerate=[]
 if uv:
  for t in m.loop_triangles:
   a,b,c=[uv.data[i].uv for i in t.loops]
   if abs((b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x))<1e-12:degenerate.append(t.index)
 info={'name':o.name,'vertices':len(m.vertices),'polygons':len(m.polygons),'triangles':len(m.loop_triangles),'uv_layers':[u.name for u in m.uv_layers],'active_uv':uv.name if uv else None,'degenerate_uv_triangles':degenerate,'matrix_world':[list(row) for row in o.matrix_world],'bounds':[[min(v[i] for v in points) for i in range(3)],[max(v[i] for v in points) for i in range(3)]],'modifiers':[x.type for x in o.modifiers],'materials':[]}
 for mat in m.materials:
  info['materials'].append({'name':mat.name,'custom':dict(mat.items()),'images':[{'node':n.name,'image':n.image.name,'path':n.image.filepath,'size':list(n.image.size),'packed':bool(n.image.packed_file)} for n in mat.node_tree.nodes if n.type=='TEX_IMAGE' and n.image]})
 report['meshes'].append(info)
matpath=root/'Data/Materials/000UPT/001.bgsm';mat=bgsm.BGSMaterial(str(matpath))
report['bgsm']={**fileinfo(matpath),'fields':{},'textures':mat.textures,'texture_files_exist':{k:(root/'Data/Textures'/v).is_file() for k,v in mat.textures.items()}}
for key,typ in mat._fields_:
 value=getattr(mat,key)
 if isinstance(value,bytes):value=value.decode('ascii')
 elif not isinstance(value,(str,int,float,bool)):value=list(value)
 report['bgsm']['fields'][key]=value
(out/'existing_asset_audit.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
