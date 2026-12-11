import bpy,sys,math
from pathlib import Path
from mathutils import Vector
ROOT=Path(__file__).resolve().parents[1]
args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else ['Head','Interior','Consist']
for mode in args:
    source=ROOT/('ER2_PostApocalyptic.blend' if mode=='Consist' else 'Sources/ER2_'+('Head' if mode=='Interior' else mode)+'.blend')
    bpy.ops.wm.open_mainfile(filepath=str(source));scene=bpy.context.scene
    for c in bpy.data.collections:c.hide_render=False;c.hide_viewport=False
    scene.render.engine='CYCLES';scene.cycles.samples=24;scene.cycles.use_denoising=True
    scene.render.threads_mode='FIXED';scene.render.threads=6
    scene.render.resolution_x=1600;scene.render.resolution_y=1000;scene.render.resolution_percentage=100
    scene.view_settings.view_transform='AgX'
    world=bpy.data.worlds.new('Overcast');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.55,.61,.7,1);world.node_tree.nodes['Background'].inputs[1].default_value=.65
    def light(name,loc,power,size,target):
        data=bpy.data.lights.new(name,'AREA');data.energy=power;data.shape='DISK';data.size=size
        ob=bpy.data.objects.new(name,data);scene.collection.objects.link(ob);ob.location=loc;ob.rotation_euler=(Vector(target)-ob.location).to_track_quat('-Z','Y').to_euler()
    light('Softbox',(5,-7,17),3800,12,(0,0,1));light('Fill',(-8,3,10),2600,10,(0,0,1))
    if mode=='Consist':loc=(34,-34,22);target=(0,19,2.2);lens=43
    elif mode=='Interior':
        loc=(.12,-5.75,2.67);target=(.12,5.7,2.55);lens=18
        for y in (-3,0,3,6):light('InteriorBounce',(0,y,3.6),65,2,(0,y,1.4))
    else:loc=(13,-23,8);target=(0,-1.8,2.15);lens=46
    data=bpy.data.cameras.new('PreviewCamera');cam=bpy.data.objects.new('PreviewCamera',data);scene.collection.objects.link(cam);scene.camera=cam;cam.location=loc;cam.rotation_euler=(Vector(target)-cam.location).to_track_quat('-Z','Y').to_euler();data.lens=lens;data.clip_end=1000;data.clip_start=.03
    if mode!='Interior':
        bpy.ops.mesh.primitive_plane_add(size=300,location=(0,20,-.045));g=bpy.context.object;g.name='PreviewGround'
        mat=bpy.data.materials.new('Ground');mat.diffuse_color=(.09,.105,.10,1);mat.use_nodes=True;mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.09,.105,.10,1);mat.node_tree.nodes.get('Principled BSDF').inputs['Roughness'].default_value=.95;g.data.materials.append(mat)
    scene.render.filepath=str(ROOT/'Previews'/('ER2_'+mode+'.png'));bpy.ops.render.render(write_still=True)
    print('RENDERED',mode,flush=True)
