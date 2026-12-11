"""Saved cameras for inspecting the carved font and the tray at its centre."""
import bpy
from mathutils import Vector

def configure(scene,here):
    world=bpy.data.worlds.new('Cool studio sky');scene.world=world;world.use_nodes=True
    world.node_tree.nodes.get('Background').inputs[0].default_value=(.24,.31,.40,1)
    world.node_tree.nodes.get('Background').inputs[1].default_value=.43
    def aim(obj,at):obj.rotation_euler=(Vector(at)-obj.location).to_track_quat('-Z','Y').to_euler()
    def area(name,xyz,energy,size,color,at):
        data=bpy.data.lights.new(name,'AREA');data.energy=energy;data.shape='DISK';data.size=size;data.color=color
        obj=bpy.data.objects.new(name,data);scene.collection.objects.link(obj);obj.location=xyz;aim(obj,at)
    area('Daylight',(-160,-210,320),1350000,190,(.91,.95,1),(0,0,65))
    area('Warm fill',(220,-120,130),650000,145,(1,.81,.62),(0,0,75))
    area('Rim',(35,190,235),1600000,110,(.76,.86,1),(0,0,95))
    def camera(name,xyz,at,width):
        data=bpy.data.cameras.new(name);ob=bpy.data.objects.new(name,data);scene.collection.objects.link(ob)
        ob.location=xyz;aim(ob,at);data.type='ORTHO';data.ortho_scale=width
        data.clip_start=.1;data.clip_end=1600
        return ob
    scene.camera=camera('Fountain portrait',(100,-390,320),(0,0,58),310)
    camera('Offering detail',(34,-150,153),(0,0,121),67)
    camera('Sanctuary portrait',(135,-500,245),(0,4,109),440)
    scene.render.engine='CYCLES';scene.cycles.samples=12;scene.cycles.use_denoising=True
    scene.render.resolution_x=850;scene.render.resolution_y=720;scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
