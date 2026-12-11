"""Localized contact art for Aurora pulses. Distances are Fallout units, time is in seconds."""
import io
import math
import numpy as np
from ba2_assets import read_asset
from nifgen.formats.nif import classes

def build(game,codec,meshdir,publish,save):
    y,x=(np.indices((512,512))+.5)/256-1
    a=np.arctan2(y,x)
    noise=np.random.default_rng(6419).normal(0,1,x.shape)
    relief=(.035*np.sin(7*a+.7*np.cos(5*a))+.024*np.sin(11*a))
    radius=np.hypot(x,y)
    r=radius*(1+relief)
    clip=lambda v:np.clip(v,0,1)
    def soft(r,bound,width):
        t=clip((bound-r)/width)
        return t*t*(3-2*t)
    def tex(name,color,alpha):
        publish(name,*color,clip(alpha))
    # A fluid weld pool has a smooth meniscus, an incandescent lip and cooler oxidation rings.
    lip=np.exp(-((r-.61)/.065)**2)
    eddies=.5+.5*np.cos(r*37+2*a+.9*np.sin(4*a+11*r))
    hot=soft(r,.65,.42)*(.64+.30*eddies)
    hot+=.13*lip*(.5+.5*np.sin(9*a+3*r))
    ripple=.5+.5*np.cos(r*65+2*np.sin(3*a))
    tex('AlloyPool',(.93,.09+.74*hot+.23*lip,.012+.29*hot**2),(.35+.57*hot+.38*lip+.12*ripple)*soft(r,.79,.19))
    iridescence=np.exp(-((r-.71)/.115)**2)
    lobe=clip((y*.62-x*.35)/np.maximum(.05,radius)+.42)
    edge=lip*lobe
    tex('AlloyScar',(.024+.26*edge+.045*iridescence,.024+.21*edge+.037*iridescence,.026+.18*edge+.050*iridescence),soft(r,.88,.18)*.98)
    pearl=np.hypot(x*1.35,(y+.09)*1.02)
    glint=np.exp(-((x+.18)/.19)**2-((y-.22)/.25)**2)
    tex('AlloyBead',(.96,.14+.69*soft(pearl,.77,.53)+.14*glint,.012+.42*glint),soft(pearl,.89,.16))
    # A brief, small contact flash followed by a dark oval sear and a wisp.
    sear=np.hypot(x*1.12,y*.94)*(1+relief+.02*np.sin(27*a))
    line=np.exp(-((sear-.48)/.12)**2)
    tex('TissueContact',(.72+.16*line,.064+.21*line,.028+.049*line),soft(sear,.66,.25)*(.54+.28*line))
    tex('TissueScar',(.047+.064*line,.018+.017*line,.015+.008*line),soft(sear,.8,.25)*.86)
    vapor=soft(radius,.97,.72)*clip(.57+.20*np.cos(7*x+1.9*np.sin(5*y))+.16*np.cos(7*y-3*x)+.07*np.sin(19*x-9*y))
    tex('ContactVapor',(.63,.61,.57),vapor*.65)
    # Aggregate breaks along a handful of irregular radial cracks with granular chips at the rim.
    rr=radius*(1+.095*np.cos(6*a)+.043*np.sin(13*a))
    cracks=np.zeros_like(x)
    for angle,length in [(.37,.84),(1.35,.76),(2.28,.92),(-2.87,.67),(-1.63,.88),(-.78,.66)]:
        u=x*np.cos(angle)+y*np.sin(angle);v=-x*np.sin(angle)+y*np.cos(angle)
        d=abs(v-.022*np.sin(u*19+angle)-.014*np.cos(u*43))
        cracks=np.maximum(cracks,soft(d,.024*(1-clip(u)),.009)*soft(u,length,.12)*(u>.16))
    grains=clip(.5+.13*noise+.21*np.sin(47*x+5*np.sin(31*y)))
    grains=grains*grains
    facets=clip(.48+.48*np.cos(5*a+2*r)*np.sin(43*r+3*a))
    rubble=soft(rr,.63,.1)
    rim=np.exp(-((rr-.52)/.13)**2)
    value=(.07+.15*grains+.16*rim*facets)*(1-.88*cracks)
    tex('MasonryScar',(value,value*.95,value*.84),np.maximum(rubble*.94,cracks*.86))
    tex('MasonryContact',(.28+.25*facets,.24+.19*facets,.18+.14*facets),rubble*(.28+grains)*.78)
    tex('AggregateDust',(.41,.37,.31),vapor*.82)
    # Tangent normals preserve the pit, raised lip and spalled edges as the scorch cools.
    for name,height in [('AlloyScar',-.69*soft(r,.61,.17)+.46*lip),('MasonryScar',(-.4+.22*grains)*rubble+.24*rim*facets-.24*cracks)]:
        dy,dx=np.gradient(height);normal=np.stack((-dx*6,-dy*6,np.ones_like(x)),axis=-1)
        normal/=np.linalg.norm(normal,axis=-1)[...,None]
        publish(name+'Normal',*(normal*.5+.5).transpose(2,0,1),np.ones_like(x),normal=True)

    def vec(v,xyz):
        v.x,v.y,v.z=xyz
    def track(obj,field,count,items):
        setattr(obj,count,len(items));obj.reset_field(field);getattr(obj,field)[:]=items
    def curve(doc,points):
        interp=classes.NiFloatInterpolator(doc);data=classes.NiFloatData(doc);interp.data=data
        keys=data.data;keys.num_keys=len(points);keys.interpolation=1;keys.reset_field('keys')
        for k,(time,value) in zip(keys.keys,points):k.time=time;k.value=value
        return interp
    def controller(doc,ctl,target,stop):
        ctl.target=target;ctl.flags=69;ctl.frequency=1;ctl.start_time=0;ctl.stop_time=stop
        return ctl
    def visibility(doc,node,keys):
        # The engine derives an impact model's life from AV-object controller
        # bounds. Keep the final native timestamp beyond the hot and drip phases.
        vis=controller(doc,classes.NiVisController(doc),node,keys[-1][0])
        node.controller=vis;interp=classes.NiBoolInterpolator(doc);vis.interpolator=interp
        interp.value=2;interp.data=classes.NiBoolData(doc)
        group=interp.data.data;group.interpolation=5;group.num_keys=len(keys);group.reset_field('keys')
        for k,(time,value) in zip(group.keys,keys):k.time=time;k.value=value
    def shader_for(shader,texture,gain,particles=False):
        shader.name='';shader.controller=None;shader.shader_flags_1=1<<31
        shader.shader_flags_2=32 if particles else 16
        shader.source_texture='Textures\\Weapons\\Meridian64\\'+texture+'.dds'
        shader.greyscale_texture='';shader.base_color.r=shader.base_color.g=shader.base_color.b=shader.base_color.a=1
        shader.base_color_scale=gain;shader.uv_scale.u=shader.uv_scale.v=1;shader.uv_offset.u=shader.uv_offset.v=0
        shader.lighting_influence=0
    template=read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/effects/MPSMetalImpactSparks.nif')
    def grains_fx(impact_doc,kind):
        doc=codec.from_stream(io.BytesIO(template))
        master=doc.roots[0];ps=master.particle_systems[0]
        
        emit=next(m for m in ps.modifiers if type(m).__name__=='NiPSysBoxEmitter')
        force=next(m for m in ps.modifiers if type(m).__name__=='NiPSysGravityModifier')
        anchor=emit.emitter_object;anchor.rotation.set_identity()
        # The MPS simulates every contact in a shared world-space system. Only
        # emission takes its transform from the struck object. Gravity stays vertical.
        force.gravity_object.rotation.set_identity();force.world_aligned=True
        amount={'Metal':(.80,1.05,2.5,1.1,2.4,65), 'Flesh':(3.0,.95,6,2.0,1.3,-30), 'Concrete':(4.0,.85,19,8,2.6,16)}[kind]
        emit.initial_radius,emit.life_span,emit.speed,emit.speed_variation,emit.width,gravity=amount
        emit.height=emit.width;emit.depth=.32;emit.radius_variation=.25*emit.initial_radius
        emit.life_span_variation=.14;emit.declination=.26;emit.declination_variation=.48;emit.planar_angle_variation=math.pi
        vec(force.gravity_axis,(0,0,-1));force.strength=gravity;force.decay=0;force.turbulence=0
        color=next(m for m in ps.modifiers if type(m).__name__=='BSPSysSimpleColorModifier')
        color.fade_in_percent=.06;color.fade_out_percent=.65
        for c,alpha in zip(color.colors,(.12,1,0)):c.r=c.g=c.b=1;c.a=alpha
        grow=next(m for m in ps.modifiers if type(m).__name__=='BSPSysScaleModifier')
        ratios={'Metal':[.35,1,1,.92,.72,.4],'Flesh':[.4,.75,1,1.4,1.9,2.3],'Concrete':[.56,1,1.5,1.9,2.4,3]}[kind]
        track(grow,'scales','num_scales',ratios)
        keep=('NiPSysAgeDeathModifier','NiPSysBoxEmitter','BSPSysSimpleColorModifier','BSPSysScaleModifier','NiPSysGravityModifier','NiPSysPositionModifier','NiPSysBoundUpdateModifier')
        mods=[m for m in ps.modifiers if type(m).__name__ in keep]
        for m in mods:
            if type(m).__name__=='NiPSysAgeDeathModifier':m.spawn_modifier=None;m.spawn_on_death=False
        track(ps,'modifiers','num_modifiers',mods)
        ps.name=kind+' contact particles';ps.world_space=True;ps.flags=14
        ps.translation.x=ps.translation.y=ps.translation.z=0;ps.rotation.set_identity();ps.scale=1
        ps.data.bs_max_vertices=124;ps.data.num_subtexture_offsets=1;ps.data.reset_field('subtexture_offsets')
        rect=ps.data.subtexture_offsets[0];rect.x,rect.y,rect.z,rect.w=(0,1,0,1)
        ctl=ps.controller
        while type(ctl).__name__!='BSPSysMultiTargetEmitterCtlr':ctl=ctl.next_controller
        ps.controller=ctl;ctl.max_emitters=12;master.max_emitter_objects=12
        rate={'Metal':20,'Flesh':14,'Concrete':62}[kind]
        ctl.interpolator.data=None;ctl.interpolator.value=rate
        # The impact's visibility track gates each individual emitter. The shared
        # particle clock can already be running when the second shot arrives.
        ctl.visibility_interpolator.data=None;ctl.visibility_interpolator.value=True
        shader_for(ps.shader_property,{'Metal':'AlloyBead','Concrete':'AggregateDust','Flesh':'ContactVapor'}[kind],1.45 if kind=='Metal' else .67,True)
        ps.alpha_property.flags=13 if kind=='Metal' else 4333
        ps.bounding_sphere.radius=80
        save(doc,'Particles'+kind)
        node=classes.BSValueNode(impact_doc);node.name='Contact emitter';node.flags=14;node.rotation.set_identity()
        node.scale=1;node.translation.z=1.1
        node.value={'Metal':1640,'Flesh':1641,'Concrete':1642}[kind]
        node.name='AddOnNode'+str(node.value)
        gate={'Metal':[(0,1),(.12,0),(.30,1),(.49,0),(.8,1),(1.04,0),(1.34,1),(1.52,0)],
              'Flesh':[(0,1),(.50,0)],'Concrete':[(0,1),(.17,0)]}[kind]
        visibility(impact_doc,node,gate+[(2 if kind=='Flesh' else 42,0)])
        return node
    for kind,texture,scale,points in [
        ('Metal','AlloyPool',2.45,[(0,.90),(.12,1),(.48,.84),(.91,.64),(1.55,.39),(2.25,.13),(3.25,0)]),
        ('Flesh','TissueContact',1.95,[(0,1.35),(.12,1.05),(.3,.68),(.7,.24),(1.0,0)]),
        ('Concrete','MasonryContact',2.22,[(0,.80),(.17,.57),(.49,.45),(1.05,0)])]:
        doc=codec.from_stream(io.BytesIO((meshdir/'Corona.nif').read_bytes()));root=doc.roots[0]
        card=next(b for b in root.children if 'Face' in b.name)
        card.name=kind+' contact patch';card.scale=scale
        for v in card.vertex_data:v.vertex.y,v.vertex.z=-v.vertex.z,v.vertex.y
        shader=card.shader_property;shader_for(shader,texture,1.8 if kind=='Metal' else .85)
        ctl=controller(doc,classes.BSEffectShaderPropertyFloatController(doc),shader,points[-1][0])
        ctl.controlled_variable=0;ctl.interpolator=curve(doc,points);shader.controller=ctl
        # A cooler, alpha-blended surface under the hot pool also works on meshes
        # without projected-decal reception. Fixed surfaces keep it until timeout.
        # Use the same centered face topology for the scar instead of the axial plume.
        other=codec.from_stream(io.BytesIO((meshdir/'Corona.nif').read_bytes()))
        under=next(b for b in other.roots[0].children if 'Face' in b.name)
        for block in other.blocks:block._context=doc
        for v in under.vertex_data:v.vertex.y,v.vertex.z=-v.vertex.z,v.vertex.y
        under.name=kind+' cooled surface';under.scale=scale*1.03;card.translation.z=.13
        under.alpha_property.flags=4333
        scar_tex={'Metal':'AlloyScar','Flesh':'TissueScar','Concrete':'MasonryScar'}[kind]
        shader_for(under.shader_property,scar_tex,.88)
        hold=2 if kind=='Flesh' else 42
        alpha=controller(doc,classes.BSEffectShaderPropertyFloatController(doc),under.shader_property,hold)
        alpha.controlled_variable=5
        alpha.interpolator=curve(doc,[(0,.0),(.12,.85),(.3,1),(hold-1,1),(hold,0)])
        under.shader_property.controller=alpha
        track(root,'children','num_children',[under,card,grains_fx(doc,kind)])
        root.name='Aurora contact - '+kind
        visibility(doc,root,[(0,1),(hold-.05,1),(hold,0)])
        flags=classes.BSXFlags(doc);flags.name='BSX';flags.integer_data=17;root.add_extra_data(flags)
        written=save(doc,'Contact'+kind)
        assert sum(type(b).__name__=='BSValueNode' for b in written.blocks)==1
