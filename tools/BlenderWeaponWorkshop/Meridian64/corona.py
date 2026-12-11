"""Paint an original translucent muzzle plume and build its crossed axial and end-on cards."""
import math
import bpy
import numpy as np
from texture_workshop import map_tools,fo4_material

def build(coll,data,ns):
    n=256
    y,x=(np.indices((n,n))+.5)/n
    dest=data/'Textures'/ns
    for end_on in (False,True):
        if end_on:
            dx,dy=(x-.5)*2,(y-.5)*2
            radius=np.hypot(dx,dy);angle=np.arctan2(dy,dx)
            petal=np.maximum(0,np.cos(5*angle+.7*np.sin(3*angle)))**7
            plume=np.exp(-radius**2/(.024+.11*petal))*np.clip(1-radius,0,1)
            hot=np.exp(-radius**2/.013)
        else:
            length=x
            width=.035+.17*np.sin(np.pi*x)**.72
            cross=(y-.5+.022*np.sin(x*17))/width
            plume=np.exp(-2.6*cross**2)*np.sin(np.pi*x)**.45*(1-x)**.6
            ridges=.25+.75*(.5+.5*np.cos(11*cross+18*x+1.5*np.sin(27*x)))**2
            plume*=ridges
            hot=np.exp(-13*cross**2)*np.exp(-7*x)
        rgba=np.ones((n,n,4),dtype='f')
        rgba[:,:,:3]=np.stack((.46+.50*hot,.08+.75*hot,.96+.04*hot),axis=-1)
        alpha=np.clip(plume*1.65+hot*.5,0,1);alpha[[0,-1],:]=0;alpha[:,[0,-1]]=0
        rgba[:,:,3]=alpha
        name='CoronaFace' if end_on else 'CoronaJet'
        png=dest/'Sources'/(name+'.png');map_tools.save_png(rgba,png,True)
        dds=map_tools.dds(png,dest,'BC7_UNORM_SRGB')
        mat=bpy.data.materials.new(name);mat.use_nodes=True;mat.fo4_weapon_bgsm=ns+'/'+name+'.bgsm'
        (data/'Materials'/mat.fo4_weapon_bgsm).write_bytes(fo4_material.encode({'diffuse':ns+'/'+dds.name,'glow':ns+'/'+dds.name},'BLEND',two_sided=True,emittance=4))
        nodes=mat.node_tree.nodes;shader=nodes.get('Principled BSDF');tex=nodes.new('ShaderNodeTexImage')
        tex.image=bpy.data.images.load(str(png));tex.image.pack()
        for output,input in [('Color','Emission Color'),('Color','Base Color'),('Alpha','Alpha')]:
            mat.node_tree.links.new(tex.outputs[output],shader.inputs[input])
        shader.inputs['Emission Strength'].default_value=4
        for direction in (range(1) if end_on else range(2)):
            if end_on:
                verts=[(-2.9,.45,-2.9),(2.9,.45,-2.9),(2.9,.45,2.9),(-2.9,.45,2.9)]
            else:
                angle=.31+direction*math.pi/2
                verts=[(r*math.cos(angle),length,r*math.sin(angle)) for length,r in [(0,-3.1),(8.2,-3.1),(8.2,3.1),(0,3.1)]]
            mesh=bpy.data.meshes.new(name);mesh.from_pydata(verts,[],[(0,1,2,3)])
            uv=mesh.uv_layers.new()
            for loop,coord in zip(mesh.loops,[(0,0),(1,0),(1,1),(0,1)]):uv.data[loop.index].uv=coord
            ob=bpy.data.objects.new(name,mesh);coll.objects.link(ob);mesh.materials.append(mat)

def additive(doc,shape):
    from nifgen.formats.nif import classes
    name='CoronaFace' if shape.name.startswith('CoronaFace') else 'CoronaJet'
    shader=classes.BSEffectShaderProperty(doc);shader.name=''
    shader.source_texture='Textures\\Weapons\\Meridian64\\'+name+'.dds'
    shader.base_color.r=shader.base_color.g=shader.base_color.b=shader.base_color.a=1
    shader.base_color_scale=3.4
    shader.shader_flags_1=1<<31
    shader.shader_flags_2=1<<4  # Double-sided.
    shader.texture_clamp_mode=0
    shape.shader_property=shader
    alpha=classes.NiAlphaProperty(doc);alpha.flags=13;shape.alpha_property=alpha
