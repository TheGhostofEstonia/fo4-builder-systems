"""Run in Blender. Build the editable four-scene FX library and render its native sprite atlases."""
import json
import math
import random
import sys
from pathlib import Path
import bpy
from mathutils import Vector

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import fo4_effect_workshop as fx
GAME=HERE.parents[1]
OUT=HERE/'Examples'
OUT.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
if not hasattr(bpy.types.Scene,'fo4fx'): fx.register()
bpy.context.preferences.filepaths.save_version=0


def obj(scene,name,data):
    ob=bpy.data.objects.new(name,data)
    scene.collection.objects.link(ob)
    return ob


def material(name):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    m.node_tree.nodes.clear()
    return m,m.node_tree.nodes,m.node_tree.links


def ball(scene,name,location,scale,mat):
    import bmesh
    bm=bmesh.new()
    bmesh.ops.create_icosphere(bm,subdivisions=2,radius=1)
    mesh=bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons: poly.use_smooth=True
    body=obj(scene,name,mesh)
    body.location=location
    body.scale=scale
    mesh.materials.append(mat)
    return body


def flame_card(scene):
    m,n,l=material('Flame front and incandescent core')
    def calc(op,a,b):
        node=n.new('ShaderNodeMath')
        node.operation=op
        for i,k in enumerate((a,b)):
            if isinstance(k,(int,float)): node.inputs[i].default_value=k
            else: l.new(k,node.inputs[i])
        return node.outputs[0]
    tc=n.new('ShaderNodeTexCoord').outputs['Generated']
    split=n.new('ShaderNodeSeparateXYZ')
    l.new(tc,split.inputs[0])
    x=calc('SUBTRACT',split.outputs['X'],.5)
    z=split.outputs['Z']
    noise=n.new('ShaderNodeTexNoise')
    noise.noise_dimensions='4D'
    vec=n.new('ShaderNodeVectorMath')
    vec.operation='MULTIPLY'
    l.new(tc,vec.inputs[0])
    vec.inputs[1].default_value=(2.8,1,1)
    l.new(vec.outputs[0],noise.inputs['Vector'])
    for k,v in [('Scale',3.3),('Detail',4),('Roughness',.56),('Distortion',.9)]: noise.inputs[k].default_value=v
    for frame,value in [(1,.17),(30,1.7)]:
        noise.inputs['W'].default_value=value
        noise.inputs['W'].keyframe_insert('default_value',frame=frame)
    warp=calc('MULTIPLY',calc('SUBTRACT',noise.outputs[0],.5),calc('ADD',.13,calc('MULTIPLY',z,.86)))
    dx=calc('ABSOLUTE',calc('ADD',x,warp),0)
    width=calc('MULTIPLY',calc('SUBTRACT',1,z),.42)
    contour=calc('ADD',calc('SUBTRACT',width,dx),calc('MULTIPLY',calc('SUBTRACT',noise.outputs[0],.54),.70))
    base=calc('MINIMUM',1,calc('MULTIPLY',calc('MAXIMUM',0,calc('SUBTRACT',z,.02)),13))
    heat=calc('MULTIPLY',calc('MAXIMUM',0,contour),base)
    ramp=n.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color=(.27,.006,.0003,1)
    ramp.color_ramp.elements[1].position=.39
    ramp.color_ramp.elements[1].color=(1,.94,.58,1)
    ramp.color_ramp.elements.new(.12).color=(1,.17,.008,1)
    ramp.color_ramp.elements.new(.25).color=(1,.54,.045,1)
    l.new(heat,ramp.inputs[0])
    glow=n.new('ShaderNodeEmission')
    l.new(ramp.outputs[0],glow.inputs[0])
    glow.inputs[1].default_value=2.4
    mix=n.new('ShaderNodeMixShader')
    alpha=calc('MINIMUM',1,calc('MULTIPLY',heat,11))
    l.new(alpha,mix.inputs[0])
    l.new(n.new('ShaderNodeBsdfTransparent').outputs[0],mix.inputs[1])
    l.new(glow.outputs[0],mix.inputs[2])
    l.new(mix.outputs[0],n.new('ShaderNodeOutputMaterial').inputs['Surface'])
    mesh=bpy.data.meshes.new('Flame card')
    mesh.from_pydata([(-.89,0,-1),(.89,0,-1),(.89,0,1),(-.89,0,1)],[],[(0,1,2,3)])
    mesh.materials.append(m)
    obj(scene,'Animated flame front',mesh)


def volume(scene,flame):
    m,n,l=material('Hot gas' if flame else 'Soot and incandescent gas')
    out=n.new('ShaderNodeOutputMaterial')
    p=n.new('ShaderNodeVolumePrincipled')
    l.new(p.outputs['Volume'],out.inputs['Volume'])
    tc=n.new('ShaderNodeTexCoord')
    def mathnode(op,left,right):
        v=n.new('ShaderNodeMath')
        v.operation=op
        for i,k in enumerate((left,right)):
            if isinstance(k,(int,float)): v.inputs[i].default_value=k
            else: l.new(k,v.inputs[i])
        return v.outputs[0]
    subtract=n.new('ShaderNodeVectorMath')
    subtract.operation='SUBTRACT'
    l.new(tc.outputs['Generated'],subtract.inputs[0])
    subtract.inputs[1].default_value=(.5,.5,.5)
    length=n.new('ShaderNodeVectorMath')
    length.operation='LENGTH'
    l.new(subtract.outputs[0],length.inputs[0])
    noise=n.new('ShaderNodeTexNoise')
    noise.noise_dimensions='4D'
    for k,v in [('Scale',4 if flame else 5.4),('Detail',4),('Roughness',.64),('Distortion',.65)]:
        noise.inputs[k].default_value=v
    l.new(tc.outputs['Generated'],noise.inputs['Vector'])
    for f,v in [(1,.1),(30,1.4)]:
        noise.inputs['W'].default_value=v
        noise.inputs['W'].keyframe_insert('default_value',frame=f)
    edge=mathnode('SUBTRACT',.43,length.outputs['Value'])
    texture=mathnode('MULTIPLY',mathnode('SUBTRACT',noise.outputs['Fac'],.52),1.4)
    shape=mathnode('MAXIMUM',0,mathnode('ADD',edge,texture))
    l.new(mathnode('MULTIPLY',shape,9 if flame else 16),p.inputs['Density'])
    p.inputs['Color'].default_value=(.37,.19,.075,1) if flame else (.15,.14,.12,1)
    ramp=n.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position=.045
    ramp.color_ramp.elements[0].color=(.26,.012,.001,1) if flame else (.002,.001,.0005,1)
    ramp.color_ramp.elements[1].position=.53
    ramp.color_ramp.elements[1].color=(1,.76,.35,1)
    ramp.color_ramp.elements.new(.29).color=(1,.24,.018,1) if flame else (.95,.12,.006,1)
    l.new(shape,ramp.inputs[0])
    l.new(ramp.outputs[0],p.inputs['Emission Color'])
    l.new(mathnode('MULTIPLY',shape,10 if flame else 9),p.inputs['Emission Strength'])
    ball(scene,'Turbulent volume',(0,0,0),(.62,.54,1.04) if flame else (.92,.84,.88),m)


def scatter(scene,sparks):
    rng=random.Random(219 if sparks else 292)
    m,n,l=material('Incandescent metal' if sparks else 'Backlit water')
    out=n.new('ShaderNodeOutputMaterial')
    p=n.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value=(1,.62,.21,1) if sparks else (.69,.82,.86,1)
    p.inputs['Roughness'].default_value=.22 if sparks else .12
    if sparks:
        p.inputs['Emission Color'].default_value=(1,.64,.22,1)
        p.inputs['Emission Strength'].default_value=3
    else:
        p.inputs['IOR'].default_value=1.333
        p.inputs['Transmission Weight'].default_value=.4
    l.new(p.outputs[0],out.inputs['Surface'])
    for i in range(10 if sparks else 110):
        x=rng.gauss(0,.17 if sparks else .33)
        z=rng.gauss(0,.32)
        radius=rng.uniform(.004,.015) if sparks else rng.triangular(.004,.045,.009)
        stretch=rng.uniform(6,23) if sparks else rng.uniform(1,2.4)
        ob=ball(scene,'Ember' if sparks else 'Droplet',(x,rng.uniform(-.25,.25),z),(radius,radius,radius*stretch),m)
        ob.rotation_euler.y=.20+x*1.6
        ob.keyframe_insert('location',frame=1)
        ob.location.x+=rng.uniform(-.15,.15)
        ob.location.z+=rng.uniform(-.32,.1)
        ob.keyframe_insert('location',frame=30)


def setup(scene,preset,i):
    scene.name=preset.title()
    cfg=scene.fo4fx
    cfg.game=str(GAME)
    cfg.preset=preset
    cfg.bundle='EffectGallery'
    fx.read_layers(scene)
    cfg.form_id=2048+i
    cfg.tile='256'
    cfg.start,cfg.end=1,30
    scene.frame_start,scene.frame_end=1,30
    scene.render.engine='CYCLES'
    scene.cycles.samples=48 if preset=='EXPLOSION' else 16
    scene.cycles.use_denoising=True
    scene.render.film_transparent=True
    scene.render.resolution_x=scene.render.resolution_y=256
    scene.render.resolution_percentage=100
    cam=obj(scene,'Atlas camera',bpy.data.cameras.new('Atlas camera'))
    cam.location=(0,-5,0)
    cam.rotation_euler=(math.pi/2,0,0)
    cam.data.type='ORTHO'
    cam.data.ortho_scale=2.35
    scene.camera=cam
    for pos,power,size in [((-2,-3,3),400,3),((2,1,1.5),600,2)]:
        light=bpy.data.lights.new('Softbox','AREA')
        light.energy=power
        light.shape='DISK'
        light.size=size
        ob=obj(scene,'Softbox',light)
        ob.location=pos
        ob.rotation_euler=(-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    if preset=='FIRE': flame_card(scene)
    elif preset=='EXPLOSION': volume(scene,False)
    else: scatter(scene,preset=='SPARKS')
    cfg.layers[0].size={'FIRE':1.08,'EXPLOSION':1.04,'SPARKS':1.15,'WATERFALL':1.08}[preset]
    scene.frame_set(1)
    return cfg


scenes=[]
for i,preset in enumerate(fx.native.PRESETS):
    scene=bpy.context.scene if i==0 else bpy.data.scenes.new(preset.title())
    cfg=setup(scene,preset,i)
    _,doc=fx.native.load(GAME,preset)
    layer=cfg.layers[0]
    uv=fx.native.tiles(fx.native.layers(doc)[0])
    atlas=fx.atlas.bake(scene,uv,int(cfg.tile),OUT/'FXAtlases',GAME/'Tools/Elric/texconv.exe',cfg.start,cfg.end)
    layer.dds='//FXAtlases/'+atlas.name
    scenes.append(scene)
    print('Baked',preset,atlas,flush=True)
# Lay out the editable shader graphs from inputs to outputs.
for mat in bpy.data.materials:
    tree=mat.node_tree
    if not tree: continue
    levels={}
    def place(node,depth):
        if levels.get(node,-1)>=depth: return
        levels[node]=depth
        for socket in node.inputs:
            for link in socket.links: place(link.from_node,depth+1)
    for node in tree.nodes:
        if node.type=='OUTPUT_MATERIAL': place(node,0)
    for depth in set(levels.values()):
        y=0
        for node,level in levels.items():
            if level==depth:
                node.location=(-depth*235,y)
                y-=650 if node.type in ('BSDF_PRINCIPLED','PRINCIPLED_VOLUME','TEX_NOISE') else 260
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D': area.spaces.active.region_3d.view_perspective='CAMERA'
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'EffectGallery.blend'),relative_remap=False)
print(json.dumps(fx.publish.export(GAME,GAME/'Data','EffectGallery',scenes),indent=2))
