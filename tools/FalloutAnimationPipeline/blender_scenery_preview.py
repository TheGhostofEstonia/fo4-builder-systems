"""Background preview of measured vanilla scenery footprints. argv: project manifest output.png."""
import sys,json,math
from pathlib import Path
import bpy
from mathutils import Vector
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from train_scenery import layout
args=sys.argv[sys.argv.index('--')+1:];config=json.loads(Path(args[0]).read_text());manifest=json.loads(Path(args[1]).read_text());items=layout(config,manifest)
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
def box(name,center,size,color,yaw=0):
 bpy.ops.mesh.primitive_cube_add(size=1,location=center);o=bpy.context.object;o.name=name;o.scale=size;o.rotation_euler.z=yaw
 m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);o.data.materials.append(m)
 return o
units=config.get('units_per_meter',70)
colors={'shelter':(.23,.52,.63),'bench':(.54,.3,.16),'lamp':(.94,.72,.12),'sign':(.22,.65,.28)}
points=[]
for p in manifest['platforms']:
 x,y,_=p['center_units'];z=p['top_units'];points.append(Vector((x/units,y/units,z/units)))
 box('Platform',(x/units,y/units,(z-7)/units),(3,p['length_m'],.2),(.47,.47,.49),p['yaw_rad'])
for item in items:
 b=item['bounds_units'];s=item['scale'];local=Vector(((b[0]+b[3])*s/2,(b[1]+b[4])*s/2,(b[2]+b[5])*s/2))
 a=item['yaw'];x,y,z=item['position'];c=((x+math.cos(a)*local.x-math.sin(a)*local.y)/units,(y+math.sin(a)*local.x+math.cos(a)*local.y)/units,(z+local.z)/units)
 obj=box(item['key'],c,tuple(max(.03,(b[i+3]-b[i])*s/units) for i in range(3)),colors[item['role']],a)
 if item['role']=='shelter':
  wire=obj.modifiers.new('Bounds frame','WIREFRAME');wire.thickness=.02
center=sum(points,Vector())/len(points);span=max(12,max((p-center).length for p in points)*2+12)
bpy.ops.object.camera_add(location=center+Vector((span*.65,-span*.8,span*.7)));camera=bpy.context.object;camera.rotation_euler=(center-camera.location).to_track_quat('-Z','Y').to_euler();camera.data.type='ORTHO';camera.data.ortho_scale=span
scene=bpy.context.scene;scene.camera=camera;scene.render.engine='BLENDER_WORKBENCH';scene.display.shading.light='STUDIO';scene.display.shading.color_type='MATERIAL';scene.display.shading.show_shadows=True;scene.display.shading.show_cavity=True
scene.world.color=(.3,.3,.3);scene.render.resolution_x=1200;scene.render.resolution_y=850;scene.render.resolution_percentage=100;scene.render.filepath=str(Path(args[2]).resolve());bpy.ops.wm.save_as_mainfile(filepath=str(Path(args[2]).with_suffix('.blend').resolve()));bpy.ops.render.render(write_still=True)
