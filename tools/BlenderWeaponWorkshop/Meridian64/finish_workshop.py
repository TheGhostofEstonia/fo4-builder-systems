"""Build paintable Texture Workshop layers on the casting, then bake that same stack."""
from pathlib import Path
import subprocess
import bpy
import numpy as np
from texture_workshop import bake,fo4_export,fo4_material,layers,map_tools,material_paint

def gauge_material(here,data,ns):
    dest=data/'Textures'/ns
    image=bpy.data.images.load(str(here/'build/Paint/IndexFace.png'));image.pack()
    pixels=np.empty(len(image.pixels),dtype='f');image.pixels.foreach_get(pixels)
    diffuse=pixels.reshape(512,512,4)
    files=fo4_export.write_maps(dest,'IndexFace',{'diffuse':diffuse})
    mat=bpy.data.materials.new('Printed index dial');mat.fo4_weapon_bgsm=ns+'/IndexFace.bgsm'
    (data/'Materials'/mat.fo4_weapon_bgsm).write_bytes(fo4_material.encode({'diffuse':ns+'/'+files['diffuse'].name},specular=.22,smoothness=.48))
    mat.use_nodes=True;nodes=mat.node_tree.nodes;shader=nodes.get('Principled BSDF')
    tex=nodes.new('ShaderNodeTexImage');tex.image=image;mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
    shader.inputs['Roughness'].default_value=.48
    return mat

def dial_uv(ob,side):
    bpy.context.view_layer.update()
    uv=ob.data.uv_layers.active
    for loop in ob.data.loops:
        p=ob.matrix_world@ob.data.vertices[loop.vertex_index].co
        uv.data[loop.index].uv=(.5+side*(p.y-2.78)/2.40,.5+(p.z-2.26)/2.40)

def paint_shell(shell,here,data,ns):
    bpy.context.view_layer.objects.active=shell
    for modifier in list(shell.modifiers):bpy.ops.object.modifier_apply(modifier=modifier.name)
    mesh=shell.data
    uv=mesh.uv_layers.active;uv.name='Casting atlas'
    coords=np.array([v.co[:] for v in mesh.vertices]);mid=(coords.min(0)+coords.max(0))/2;span=np.ptp(coords,axis=0)
    for face in mesh.polygons:
        n=face.normal
        axis=max(range(3),key=lambda i:abs(n[i]))
        for li in face.loop_indices:
            x,y,z=(mesh.vertices[mesh.loops[li].vertex_index].co[:]-mid)/span
            if axis==0:
                panel=int(n.x>0);u=.5+(y if panel else -y);v=z+.5
            elif axis==2:
                panel=2 if n.z>0 else 3;u=.5+y;v=.5+x
            else:
                uv.data[li].uv=((.18 if n.y>0 else .60)+.155*(x+.5),.855+.138*(z+.5))
                continue
            uv.data[li].uv=(.025+.95*u,.025+panel*.205+.185*v)
    mat=shell.active_material.copy();mat.name='Lagoon | instrument casting';shell.data.materials[0]=mat
    project=here/'build/Paint'
    python=here.parents[1]/'TextureWorkshop/materials49/.venv/Scripts/python.exe'
    subprocess.run([python,here/'graphics.py',project],check=True)
    finishes=[('Recess',(.024,.052,.045),.82,.06),('Buff',(.022,.24,.218),.18,.16),
              ('Legend',(.89,.79,.53),.53,.1),('Vermilion',(.76,.104,.028),.45,.18),
              ('Primer',(.16,.103,.057),.76,.08),('Alloy',(.46,.43,.38),.32,.82)]
    bake_finish(shell,mat,uv.name,finishes,project,data,ns,'Casting')

def paint_component(obj,here,data,ns,kind):
    mat=obj.active_material.copy()
    mat.name=kind+' | contact finish'
    obj.data.materials[0]=mat
    finishes=([('Thumb polish',(.135,.059,.030),.21,.06),('Grip recess',(.045,.018,.012),.64,.04)]
              if kind=='Phenolic' else [('Nickel patina',(.25,.28,.27),.46,.75),('Bright lands',(.54,.56,.53),.24,.88)])
    bake_finish(obj,mat,obj.data.uv_layers.active.name,finishes,here/'build/Paint',data,ns,kind)

def bake_finish(shell,mat,uv_name,finishes,project,data,ns,texture_name):
    for name,color,rough,metal in finishes:
        def swatch(role,value):
            image=bpy.data.images.new(name+' '+role,4,4,float_buffer=True)
            image.colorspace_settings.name='Non-Color'
            image.pixels.foreach_set(np.tile([*value,1],16).astype('f'));image.update();image.pack()
            return image
        maps={k:swatch(k,c) for k,c in [('color',color),('roughness',[rough]*3),('metallic',[metal]*3)]}
        mat,mask=material_paint.add_layer(shell,mat,maps,uv_name,'meridian_'+name,name,1024)
        surf=material_paint.nodes_for(mat,'meridian_'+name)['surface']
        surf.inputs['Roughness variation'].default_value=.29 if name in ('Primer','Recess') else .09
        surf.inputs['Colour variation'].default_value=.23 if name in ('Primer','Recess') else .04
        surf.inputs['Detail scale'].default_value=95
        surf.inputs['Paint relief'].default_value={'Primer':-.013,'Alloy':-.023,'Legend':.003}.get(name,0)
        src=bpy.data.images.load(str(project/(name+'.png')))
        src.colorspace_settings.name='Non-Color'
        pixels=np.empty(len(src.pixels),dtype='f');src.pixels.foreach_get(pixels)
        mask.image.pixels.foreach_set(pixels);mask.image.update();mask.image.pack();bpy.data.images.remove(src)
    assert len(layers.stack(mat,strict=True)[1])==len(finishes)
    with bake.isolated(bpy.context,shell,uv_name,False) as (scene,clone,materials,bake_uv):
        channels=bake.run(bpy.context,scene,clone,materials,1024,bake_uv,'SPECULAR')
    maps={'diffuse':map_tools.diffuse_alpha(channels['color'],channels['alpha']),
          'normal':np.clip(channels['normal'],0,1),'smoothspec':map_tools.smoothspec(channels['specular'],channels['roughness'])}
    dest=data/'Textures'/ns
    files=fo4_export.write_maps(dest,texture_name,maps)
    mat.fo4_weapon_bgsm=ns+'/'+texture_name+'.bgsm'
    (data/'Materials'/mat.fo4_weapon_bgsm).write_bytes(fo4_material.encode({role:ns+'/'+path.name for role,path in files.items()}))
