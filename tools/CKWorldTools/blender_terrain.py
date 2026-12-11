"""Background Blender terrain source, boolean stack, partition and FO4 exporter."""
from pathlib import Path
import argparse,hashlib,importlib,json,math,sys,time
import bpy,bmesh
from mathutils import Matrix,Vector
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from terrain_geometry import validate_recipe,partition_triangles,paint_at

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def resolve(path,recipe):
    value=Path(path);return value.resolve() if value.is_absolute() else (recipe.parent/value).resolve()

def height_field(path,recipe,spec=None):
    from heightmap import load
    spec=spec or {};return load(resolve(path,recipe),width=spec.get('heightmap_width',spec.get('width')),height=spec.get('heightmap_height',spec.get('height')))

def base_mesh(config,recipe):
    base=config['base'];kind=base.get('kind','grid')
    if kind=='mesh':
        path=resolve(base['path'],recipe);before=set(bpy.data.objects)
        if path.suffix.lower()=='.blend':
            with bpy.data.libraries.load(str(path),link=False) as (source,target):
                target.objects=[base['object']] if base.get('object') else list(source.objects)
            for obj in set(bpy.data.objects)-before:
                if obj.name not in bpy.context.scene.objects:bpy.context.scene.collection.objects.link(obj)
        elif path.suffix.lower()=='.fbx':bpy.ops.import_scene.fbx(filepath=str(path),use_anim=False)
        elif path.suffix.lower()=='.obj':bpy.ops.wm.obj_import(filepath=str(path))
        else:raise ValueError('Import a .blend, .fbx or .obj mesh')
        meshes=[o for o in bpy.data.objects if o not in before and o.type=='MESH' and (o.name==base['object'] if base.get('object') else not o.hide_render)]
        if not meshes:raise ValueError('No matching imported terrain mesh')
        scale=float(base.get('source_units_per_meter',1));vertices=[];faces=[];import_uv=[];import_normals=[];import_materials=[];import_smooth=[]
        # Import evaluates a copy; the external Blender/FBX/OBJ file remains unchanged.
        for obj in meshes:
            evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=evaluated.to_mesh();offset=len(vertices)
            vertices.extend(tuple((obj.matrix_world@v.co)/scale) for v in mesh.vertices)
            normal_matrix=obj.matrix_world.to_3x3().inverted().transposed();uv=mesh.uv_layers.active
            for polygon in mesh.polygons:
                faces.append(tuple(offset+i for i in polygon.vertices));import_materials.append(polygon.material_index);import_smooth.append(polygon.use_smooth)
                for loop in polygon.loop_indices:
                    point=vertices[offset+mesh.loops[loop].vertex_index]
                    import_uv.append(tuple(uv.data[loop].uv) if uv else (point[0]/2,point[1]/2));import_normals.append(tuple((normal_matrix@mesh.corner_normals[loop].vector).normalized()))
            evaluated.to_mesh_clear()
        for obj in set(bpy.data.objects)-before:bpy.data.objects.remove(obj,do_unlink=True)
    else:
        sx,sy=map(float,base.get('size_m',[32,32]));nx,ny=base.get('resolution',[32,32]);heightmap=base.get('heightmap') or (base.get('path') if kind=='heightmap' else None)
        field=height_field(heightmap,recipe,base) if heightmap else None;low,high=map(float,base.get('height_range_m',[0,10]));z=float(base.get('height_m',0))
        vertices=[];faces=[]
        for y in range(ny+1):
            for x in range(nx+1):vertices.append((sx*(x/nx-.5),sy*(y/ny-.5),low+(high-low)*field.sample(x/nx,y/ny) if field else z))
        for y in range(ny):
            for x in range(nx):
                a=y*(nx+1)+x;faces.append((a,a+1,a+nx+2,a+nx+1))
        # Keep the solid base beneath the lowest possible boundary target, too.
        minimum=min(p[2] for p in vertices)
        for modifier in config['modifiers']:
            if modifier['kind']=='boundary_blend' and modifier.get('enabled',True):minimum=min(minimum,min(modifier.get('height_range_m',[0,10])) if modifier.get('target')=='heightmap' else modifier.get('height_m',0))
        floor=minimum-float(base.get('thickness_m',2));top_count=len(vertices)
        vertices.extend((x,y,floor) for x,y,_ in vertices[:top_count])
        for y in range(ny):
            for x in range(nx):
                a=top_count+y*(nx+1)+x;faces.append((a+nx+1,a+nx+2,a+1,a))
        ring=list(range(nx+1))+[y*(nx+1)+nx for y in range(1,ny+1)]+[ny*(nx+1)+x for x in range(nx-1,-1,-1)]+[y*(nx+1) for y in range(ny-1,0,-1)]
        for a,b in zip(ring,ring[1:]+ring[:1]):faces.append((a+top_count,b+top_count,b,a))
    mesh=bpy.data.meshes.new('TerrainBase');mesh.from_pydata(vertices,[],faces);mesh.update()
    if kind=='mesh':
        uv=mesh.uv_layers.new(name='UVMap')
        for loop,coordinates in zip(uv.data,import_uv):loop.uv=coordinates
        mesh.normals_split_custom_set(import_normals)
        for polygon,material,smooth in zip(mesh.polygons,import_materials,import_smooth):polygon.material_index=material;polygon.use_smooth=smooth
    obj=bpy.data.objects.new('TerrainSource',mesh);bpy.context.scene.collection.objects.link(obj);return obj

def material_objects(config):
    result=[]
    for spec in config['materials']:
        mat=bpy.data.materials.new(spec.get('name','Terrain'));mat.use_nodes=True;mat.diffuse_color=spec.get('color',[.32,.28,.22,1])
        node=mat.node_tree.nodes.get('Principled BSDF');node.inputs['Base Color'].default_value=mat.diffuse_color;node.inputs['Roughness'].default_value=.9
        colors=mat.node_tree.nodes.new('ShaderNodeVertexColor');colors.layer_name='Col';mat.node_tree.links.new(colors.outputs['Color'],node.inputs['Base Color'])
        if spec.get('bgsm'):mat['BSLSP_Shader_Name']=spec['bgsm'].replace('/','\\')
        result.append(mat)
    return result

def source_paint(source,config):
    color=source.data.color_attributes.new(name='Col',type='BYTE_COLOR',domain='CORNER');source.data.color_attributes.active_color=color
    channels=[source.data.attributes.new('CKWT_Weight_'+str(i),'FLOAT','POINT') for i in range(len(config['materials']))]
    values=[paint_at(tuple(v.co),config['materials'],config['modifiers']) for v in source.data.vertices]
    for loop in source.data.loops:color.data[loop.index].color=values[loop.vertex_index][0]
    for i,(_,weights) in enumerate(values):
        for channel,weight in zip(channels,weights):channel.data[i].value=weight

def boundary_modifier(source,spec,index,recipe,bounds):
    """Outer XY envelope only: internal tunnel/hole edges never define the mask."""
    xmin,ymin,xmax,ymax=bounds;width=float(spec.get('width_m',3));target=height_field(spec['heightmap'],recipe,spec) if spec.get('target')=='heightmap' else None
    low,high=map(float,spec.get('height_range_m',[0,10]));height=float(spec.get('height_m',0));name='CKWT_BoundaryTarget_'+str(index)
    weight_name='CKWT_BoundaryWeight_'+str(index);weight=source.data.attributes.new(weight_name,'FLOAT','POINT');target_attr=source.data.attributes.new(name,'FLOAT','POINT')
    for vertex in source.data.vertices:
        x,y,z=vertex.co;distance=max(0,min(x-xmin,xmax-x,y-ymin,ymax-y));w=max(0,1-distance/width);w=w*w*(3-2*w)
        # Only upward-facing original surface vertices are conformed. The bottom,
        # interior cave edges and boolean cutters do not become flatten targets.
        if vertex.normal.z<=.1:w=0
        target_z=low+(high-low)*target.sample((x-xmin)/(xmax-xmin),(y-ymin)/(ymax-ymin)) if target else height
        weight.data[vertex.index].value=w;target_attr.data[vertex.index].value=target_z
    tree=bpy.data.node_groups.new('Boundary blend '+str(index),'GeometryNodeTree');tree.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry');tree.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    start=tree.nodes.new('NodeGroupInput');end=tree.nodes.new('NodeGroupOutput');target_node=tree.nodes.new('GeometryNodeInputNamedAttribute');target_node.data_type='FLOAT';target_node.inputs['Name'].default_value=name
    weight_node=tree.nodes.new('GeometryNodeInputNamedAttribute');weight_node.data_type='FLOAT';weight_node.inputs['Name'].default_value=weight_name
    current=tree.nodes.new('GeometryNodeInputPosition');separate=tree.nodes.new('ShaderNodeSeparateXYZ');tree.links.new(current.outputs['Position'],separate.inputs[0])
    difference=tree.nodes.new('ShaderNodeMath');difference.operation='SUBTRACT';tree.links.new(target_node.outputs['Attribute'],difference.inputs[0]);tree.links.new(separate.outputs['Z'],difference.inputs[1])
    scale=tree.nodes.new('ShaderNodeMath');scale.operation='MULTIPLY';tree.links.new(difference.outputs[0],scale.inputs[0]);tree.links.new(weight_node.outputs['Attribute'],scale.inputs[1])
    offset=tree.nodes.new('ShaderNodeCombineXYZ');tree.links.new(scale.outputs[0],offset.inputs['Z'])
    position=tree.nodes.new('GeometryNodeSetPosition');tree.links.new(start.outputs['Geometry'],position.inputs['Geometry']);tree.links.new(offset.outputs[0],position.inputs['Offset']);tree.links.new(position.outputs['Geometry'],end.inputs['Geometry'])
    modifier=source.modifiers.new('Boundary blend '+str(index),'NODES');modifier.node_group=tree

def modifier_stack(source,config,recipe):
    bounds=(min(v.co.x for v in source.data.vertices),min(v.co.y for v in source.data.vertices),max(v.co.x for v in source.data.vertices),max(v.co.y for v in source.data.vertices))
    helpers=bpy.data.collections.new('Terrain modifier volumes');bpy.context.scene.collection.children.link(helpers)
    for index,spec in enumerate(config['modifiers']):
        if spec.get('enabled',True) is False:continue
        kind=spec['kind']
        if kind=='volume':
            shape=spec.get('shape','BOX');size=Vector(spec.get('size_m',[1,1,1]));center=Vector(spec.get('center_m',[0,0,0]));rotation=tuple(math.radians(v) for v in spec.get('rotation_degrees',[0,0,0]))
            if shape=='BOX':bpy.ops.mesh.primitive_cube_add(size=1,location=center,rotation=rotation)
            elif shape=='SPHERE':bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,radius=.5,location=center,rotation=rotation)
            else:bpy.ops.mesh.primitive_cylinder_add(vertices=32,radius=.5,depth=1,location=center,rotation=rotation)
            obj=bpy.context.object;obj.name='Modifier_'+str(index)+'_'+spec.get('operation','ADD');obj.scale=size
            for collection in list(obj.users_collection):collection.objects.unlink(obj)
            helpers.objects.link(obj);obj.hide_render=True;obj.display_type='WIRE'
            boolean=source.modifiers.new(obj.name,'BOOLEAN');boolean.operation={'ADD':'UNION','SUBTRACT':'DIFFERENCE','INTERSECT':'INTERSECT'}[spec.get('operation','ADD')];boolean.solver='EXACT';boolean.object=obj
        elif kind=='noise':
            texture=bpy.data.textures.new('Noise_'+str(index),type='CLOUDS');texture.noise_scale=float(spec.get('scale_m',4));texture.noise_depth=2
            modifier=source.modifiers.new('Noise_'+str(index),'DISPLACE');modifier.texture=texture;modifier.texture_coords='GLOBAL';modifier.strength=float(spec.get('strength_m',1));modifier.mid_level=.5;modifier.direction='Z'
        elif kind=='boundary_blend':boundary_modifier(source,spec,index,recipe,bounds)
        elif kind=='paint':
            # The region remains an editable helper, with exact recipe values saved.
            helper=bpy.data.objects.new('Paint_'+str(index),None);helpers.objects.link(helper);helper.empty_display_type='SPHERE';helper.empty_display_size=float(spec.get('radius_m',2));helper.location=spec.get('center_m',[0,0,0]);helper['ckwt_modifier']=json.dumps(spec)

def evaluated_triangles(source,config):
    deps=bpy.context.evaluated_depsgraph_get();evaluated=source.evaluated_get(deps);mesh=evaluated.to_mesh(preserve_all_data_layers=True,depsgraph=deps);mesh.calc_loop_triangles()
    if len(mesh.loop_triangles)>500000:raise ValueError('Evaluated terrain exceeds 500000 input triangles; reduce detail')
    normal_matrix=source.matrix_world.to_3x3().inverted().transposed();uv=mesh.uv_layers.active;records=[]
    for tri in mesh.loop_triangles:
        corners=[]
        for loop_index in tri.loops:
            loop=mesh.loops[loop_index];point=source.matrix_world@mesh.vertices[loop.vertex_index].co;normal=(normal_matrix@mesh.corner_normals[loop_index].vector).normalized();color,weights=paint_at(tuple(point),config['materials'],config['modifiers'])
            texture_uv=tuple(uv.data[loop_index].uv) if uv else (point.x/config['materials'][0].get('uv_scale_m',2),point.y/config['materials'][0].get('uv_scale_m',2))
            corners.append((*point,*texture_uv,*normal,*color,*weights))
        material=mesh.polygons[tri.polygon_index].material_index
        averages=[sum(c[12+i] for c in corners)/3 for i in range(len(config['materials']))]
        if any(m['kind']=='paint' for m in config['modifiers']):material=max(range(len(averages)),key=averages.__getitem__)
        records.append({'corners':corners,'material':min(material,len(config['materials'])-1),'smooth':mesh.polygons[tri.polygon_index].use_smooth})
    evaluated.to_mesh_clear();return records

def section_object(name,triangles,origin,units,materials,config):
    vertices=[];faces=[];lookup={};corners=[]
    render_vertices={}
    for tri in triangles:
        face=[]
        for c in tri['corners']:
            signature=tuple(round(v,8) for v in c[:12]);bucket=render_vertices.setdefault(tri['material'],set());bucket.add(signature)
            if len(bucket)>60000:raise ValueError(name+' exceeds the safe render-vertex limit; reduce tile size or mesh detail')
            key=tuple(round(v,9) for v in c[:3])
            if key not in lookup:lookup[key]=len(vertices);vertices.append(tuple((c[i]-origin[i])*units for i in range(3)))
            face.append(lookup[key]);corners.append(c)
        faces.append(face)
    mesh=bpy.data.meshes.new(name);mesh.from_pydata(vertices,[],faces);mesh.update();uv=mesh.uv_layers.new(name='UVMap');color=mesh.color_attributes.new(name='Col',type='BYTE_COLOR',domain='CORNER')
    for material in materials:mesh.materials.append(material)
    for i,c in enumerate(corners):uv.data[i].uv=c[3:5];color.data[i].color=c[8:12]
    mesh.color_attributes.active_color=color
    normals=[Vector(c[5:8]).normalized() for c in corners];mesh.normals_split_custom_set(normals)
    for polygon,tri in zip(mesh.polygons,triangles):polygon.material_index=tri['material'];polygon.use_smooth=tri['smooth']
    for channel in range(len(materials)):
        attr=mesh.attributes.new('CKWT_Weight_'+str(channel),'FLOAT','CORNER')
        for i,c in enumerate(corners):attr.data[i].value=c[12+channel]
    obj=bpy.data.objects.new(name,mesh);bpy.context.scene.collection.objects.link(obj);return obj

def export(recipe,output):
    started=time.time();recipe=Path(recipe).resolve();output=Path(output).resolve();config=validate_recipe(json.loads(recipe.read_text(encoding='utf-8-sig')));output.mkdir(parents=True,exist_ok=True)
    # Fail closed on a folder owned by a different terrain project.
    receipt=output/'terrain-manifest.json'
    if receipt.exists() and json.loads(receipt.read_text()).get('id')!=config['id']:raise ValueError('Output belongs to another terrain id')
    pipeline=ROOT.parent/'FalloutAnimationPipeline';settings=json.loads((pipeline/'config.json').read_text());pynifly=Path(settings['pynifly_reader']).parents[2];collision_root=ROOT.parent/'BlenderAutoCollision'
    sys.path.insert(0,str(pynifly));sys.path.insert(0,str(collision_root))
    import io_scene_nifly,fo4_auto_collision
    io_scene_nifly.register();fo4_auto_collision.register();bpy.ops.wm.read_factory_settings(use_empty=True)
    source=base_mesh(config,recipe);materials=material_objects(config)
    for material in materials:source.data.materials.append(material)
    source_paint(source,config)
    modifier_stack(source,config,recipe);source['ckwt_recipe']=json.dumps(config,indent=2);source['ckwt_coordinates']='meters; +Z up; lower-left image row origin';bpy.context.scene['ckwt_recipe']=json.dumps(config,indent=2)
    bpy.context.view_layer.update();triangles=evaluated_triangles(source,config);sections,coverage=partition_triangles(triangles,config['tile_size_m'],config['section_triangle_limit'])
    if not sections:raise ValueError('Terrain has no usable surface after modifiers')
    source_blend=output/'Terrain.blend';bpy.ops.object.select_all(action='DESELECT');source.select_set(True);bpy.context.view_layer.objects.active=source;bpy.ops.wm.save_as_mainfile(filepath=str(source_blend))
    inputs=[recipe];base=config['base']
    for value in (base.get('path'),base.get('heightmap'),*[m.get('heightmap') for m in config['modifiers'] if m.get('target')=='heightmap']):
        if value:inputs.append(resolve(value,recipe))
    manifest={'version':1,'id':config['id'],'recipe':str(recipe),'recipe_sha256':digest(recipe),'source_files':{str(p):digest(p) for p in inputs},'units_per_meter':config['units_per_meter'],'image_row_origin':'lower_left','tile_size_m':config['tile_size_m'],'source_blend':str(source_blend),'coverage':coverage,'sections':[],'files':{},'external_materials':[m['bgsm'] for m in config['materials'] if m.get('bgsm')],'runtime_verified':False,'navmesh_generated':False,'source_triangle_count':len(triangles),'tools':{'blender':bpy.app.version_string,'pynifly':list(io_scene_nifly.bl_info.get('version',[]))}}
    for (ix,iy),items in sorted(sections.items()):
        name='Section_'+('m'+str(-ix) if ix<0 else str(ix))+'_'+('m'+str(-iy) if iy<0 else str(iy));origin=(ix*config['tile_size_m'],iy*config['tile_size_m'],0)
        obj=section_object(name,items,origin,config['units_per_meter'],materials,config);bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj
        obj.f4ac.triangle_limit=config['section_triangle_limit'];obj.f4ac.enabled=True
        model='Meshes/CKWorldTools/'+config['id']+'/'+name+'.nif';path=output/'Data'/model;path.parent.mkdir(parents=True,exist_ok=True)
        fo4_auto_collision.export_nif(obj,bpy.context,str(path));fo4_auto_collision.validate_nif(io_scene_nifly,path)
        bounds={'min':[min(v.co[i] for v in obj.data.vertices) for i in range(3)],'max':[max(v.co[i] for v in obj.data.vertices) for i in range(3)]}
        manifest['sections'].append({'id':name,'tile':[ix,iy],'model':model,'file':str(path),'position':[v*config['units_per_meter'] for v in origin],'bounds':bounds,'sha256':digest(path),'triangles':len(items),'collision_validated':True,'vertex_colors':True,'weight_channels':len(materials)})
        manifest['files'][model]={'source':str(path),'sha256':digest(path)}
        for generated in fo4_auto_collision.generated_for(obj):fo4_auto_collision.delete_object(generated)
        fo4_auto_collision.delete_object(obj)
    manifest['seconds']=round(time.time()-started,3);manifest['source_blend_sha256']=digest(source_blend);receipt.write_text(json.dumps(manifest,indent=2));print('TERRAIN_MANIFEST='+str(receipt));return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--recipe',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]);export(args.recipe,args.output)
