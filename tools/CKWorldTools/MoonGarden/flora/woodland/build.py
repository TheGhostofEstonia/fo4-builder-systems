"""Export ten rooted Fallout groundcover clumps and keep their original organ meshes editable."""
import bpy,io,json,struct,sys
from pathlib import Path,PureWindowsPath
from mathutils import Vector
here=Path(__file__).resolve().parent
game=here.parents[4];stage=here.parents[1]/'stage';data=stage/'Data'
target=data/'Meshes/MoonGarden/Flora';target.mkdir(parents=True,exist_ok=True)
sys.path[:0]=[str(here),str(game/'Tools/FalloutAnimationPipeline')]
from forms import Plant,SPECIES
from texture_workshop import nif_export,nif_collision
from fo4_weapon_workshop import publish
from fo4_effect_workshop import native
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete()
scene=bpy.context.scene
scale=nif_collision.preflight(nif_export._library())[2];scene.unit_settings.scale_length=1/scale
codec=native.dependencies(game)
mat=bpy.data.materials.new('Woodland • original botanical surface atlas');mat.use_nodes=True
mat.fo4_weapon_bgsm='MoonGarden/Flora/Woodland/Woodland.bgsm'
nodes=mat.node_tree.nodes;shader=nodes.get('Principled BSDF')
for key,suf in [('Base Color','d'),('Normal','n')]:
    tex=nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(here/'surfaces'/('Woodland_'+suf+'.png')))
    if key=='Normal':
        tex.image.colorspace_settings.name='Non-Color';bump=nodes.new('ShaderNodeNormalMap')
        bump.inputs['Strength'].default_value=.55;mat.node_tree.links.new(tex.outputs['Color'],bump.inputs['Color']);sock=bump.outputs['Normal']
    else:sock=tex.outputs['Color']
    tex.image.pack();mat.node_tree.links.new(sock,shader.inputs[key])
shader.inputs['Roughness'].default_value=.52
shader.inputs['Subsurface Weight'].default_value=.035
manifest={}
for i,(sid,(common,make)) in enumerate(SPECIES.items()):
    p=Plant(4138+i*377)
    make(p)
    coll=bpy.data.collections.new(common);scene.collection.children.link(coll)
    me=bpy.data.meshes.new(sid);me.from_pydata([v*.70 for v in p.verts],[],p.faces);me.update()
    layer=me.uv_layers.new(name='Woodland Atlas')
    for face in me.polygons:
        face.use_smooth=True
        for li in face.loop_indices:layer.data[li].uv=p.uvs[me.loops[li].vertex_index]
    ob=bpy.data.objects.new(sid,me);coll.objects.link(ob)
    me.materials.append(mat)
    for group,ids in p.organs.items():
        vg=ob.vertex_groups.new(name=group);vg.add(ids,1,'REPLACE')
    bpy.context.view_layer.update()
    dest=target/(sid+'.nif')
    _,count=publish.build_art(bpy.context,coll,dest,stage)
    doc=codec.from_stream(io.BytesIO(dest.read_bytes()))
    parts=[s for s in doc.blocks if type(s).__name__=='BSTriShape']
    assert len(parts)==count and all((data/PureWindowsPath(str(s.shader_property.name))).is_file() for s in parts)
    bounds=[tuple(round(op(v[k] for v in p.verts)*.70,2) for k in range(3)) for op in [min,max]]
    manifest[sid]=dict(common=common,nif='MoonGarden/Flora/'+sid+'.nif',bounds=bounds,organGroups=list(p.organs),
                       cmHigh=round(bounds[1][2]/.7,1),drawCalls=count,triangles=sum(s.num_triangles for s in parts))
    # The source gallery gives each collection a distinct work area. Each NIF above is rooted at (0,0,0).
    ob.location=((i%5)*108,(i//5)*120,0)
    ob['Species asset']=True
    print(sid,manifest[sid]['triangles'],bounds,flush=True)
bpy.ops.mesh.primitive_plane_add(size=2800,location=(210,70,-.16))
floor=bpy.context.object;floor.name='Studio ground';ground=bpy.data.materials.new('Ground • warm slate')
ground.use_nodes=True;g=ground.node_tree.nodes.get('Principled BSDF');g.inputs['Base Color'].default_value=(.084,.098,.090,1);g.inputs['Roughness'].default_value=.84;floor.data.materials.append(ground)
world=bpy.data.worlds.new('Soft woodland light');scene.world=world;world.use_nodes=True
world.node_tree.nodes['Background'].inputs[0].default_value=(.53,.61,.71,1);world.node_tree.nodes['Background'].inputs[1].default_value=.57
for angle,colour,power,rot in [('Filtered daylight',(1,.90,.76),3.7,(.52,-.65,-.3)),('Sky fill',(.76,.87,1),1.25,(-.58,.81,-.43))]:
    lamp=bpy.data.lights.new(angle,'SUN');lamp.energy=power;lamp.angle=.35;lamp.color=colour
    o=bpy.data.objects.new(angle,lamp);scene.collection.objects.link(o);o.rotation_euler=rot
camera=bpy.data.cameras.new('Botanical camera');camera.type='ORTHO';camera.clip_end=2200
co=bpy.data.objects.new('Botanical camera',camera);scene.collection.objects.link(co);scene.camera=co
co.location=(350,-540,460);co.rotation_euler=(Vector((215,56,32))-co.location).to_track_quat('-Z','Y').to_euler();camera.ortho_scale=570
scene.render.resolution_x=620;scene.render.resolution_y=620;scene.render.resolution_percentage=100
scene.render.engine='CYCLES';scene.cycles.samples=10;scene.cycles.use_denoising=True
scene.render.image_settings.file_format='JPEG';scene.render.image_settings.quality=93
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(here/'Woodland.blend'),compress=True)
(here/'manifest.json').write_text(json.dumps(manifest,indent=2))
