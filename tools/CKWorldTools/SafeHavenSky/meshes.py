"""Build the native FO4 cloud shell and the weather's independently animated curtains."""
import io
import math
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
GAME=HERE.parents[2]
sys.path.insert(0,str(GAME/'Tools/BlenderEffectWorkshop/fo4_effect_workshop'))
import native
codec=native.dependencies(GAME)
from ba2_assets import read_asset
from nifgen.formats.nif import classes as C

OUT=HERE/'stage/Data/Meshes/SafeHavenSky'


def load(name):
    asset=read_asset(GAME/'Data/Fallout4 - Meshes.ba2',f'meshes/sky/{name}.nif')
    return codec.from_stream(io.BytesIO(asset))


def write(doc,name):
    OUT.mkdir(parents=True,exist_ok=True)
    file=OUT/f'{name}.nif'
    with file.open('wb') as stream: codec.to_stream(doc,stream)
    with file.open('rb') as stream: decoded=codec.from_stream(stream)
    assert len(decoded.roots)==1 and len(decoded.roots[0].children)==len(doc.roots[0].children)


def surface(shape,cols,rows,point):
    stride=(shape.data_size-int(shape.num_triangles)*6)//int(shape.num_vertices)
    shape.rotation.set_identity()
    shape.translation.x=shape.translation.y=shape.translation.z=0
    shape.scale=1
    shape.num_vertices=(cols+1)*(rows+1)
    shape.num_triangles=2*cols*rows
    shape.data_size=stride*shape.num_vertices+6*shape.num_triangles
    shape.reset_field('vertex_data')
    shape.reset_field('triangles')
    bound=0.
    for j in range(rows+1):
        for i in range(cols+1):
            u,v=i/cols,j/rows
            heading,elevation,r,tu,tv,a=point(u,v)
            x=math.cos(elevation)*math.sin(heading)
            y=math.cos(elevation)*math.cos(heading)
            z=math.sin(elevation)
            q=shape.vertex_data[j*(cols+1)+i]
            q.vertex.x,q.vertex.y,q.vertex.z=r*x,r*y,r*z
            q.uv.u,q.uv.v=tu,tv
            q.vertex_colors.r=q.vertex_colors.g=q.vertex_colors.b=255
            q.vertex_colors.a=round(255*min(1,max(0,a)))
            q.normal.x,q.normal.y,q.normal.z=-x,-y,-z
            q.tangent.x,q.tangent.y,q.tangent.z=math.cos(heading),-math.sin(heading),0
            bound=max(bound,r)
    for j in range(rows):
        for i in range(cols):
            k=j*(cols+1)+i
            for n,ids in enumerate(((k,k+cols+1,k+1),(k+1,k+cols+1,k+cols+2))):
                tri=shape.triangles[2*(j*cols+i)+n]
                tri.v_1,tri.v_2,tri.v_3=ids
    shape.bounding_sphere.center.x=shape.bounding_sphere.center.y=shape.bounding_sphere.center.z=0
    shape.bounding_sphere.radius=bound+.2


def curve(doc,shader,variable,points):
    control=C.BSEffectShaderPropertyFloatController(doc)
    control.target=shader
    control.controlled_variable=getattr(C.EffectShaderControlledVariable,variable)
    control.flags=72
    control.frequency=1
    control.start_time=0
    control.stop_time=points[-1][0]
    control.next_controller=shader.controller
    shader.controller=control
    control.interpolator=C.NiFloatInterpolator(doc)
    control.interpolator.value=points[0][1]
    control.interpolator.data=C.NiFloatData(doc)
    group=control.interpolator.data.data
    group.num_keys=len(points)
    group.interpolation=C.KeyType.LINEAR_KEY
    group.reset_field('keys')
    for key,(t,value) in zip(group.keys,points):
        key.time,key.value=t,value


def weather_model(phase):
    doc=load('underwateraurora')
    root=doc.roots[0]
    root.name='Safe Haven '+phase
    shapes=[]
    donor=root.children[0]
    def effect(name,texture):
        shape=C.BSTriShape(doc)
        shape.name=name
        shape.flags=donor.flags
        shape.vertex_desc=donor.vertex_desc
        shape.data_size,shape.num_vertices,shape.num_triangles=donor.data_size,donor.num_vertices,donor.num_triangles
        shape.alpha_property=C.NiAlphaProperty(doc)
        shape.alpha_property.flags=4109
        shader=C.BSEffectShaderProperty(doc)
        shape.shader_property=shader
        shader.source_texture='textures\\SafeHavenSky\\'+texture+'.dds'
        shader.shader_flags_1=(1<<31)|(1<<3)
        shader.shader_flags_2=(1<<4)|(1<<5)
        shader.lighting_influence=0
        shader.texture_clamp_mode=2
        shader.base_color.r=shader.base_color.g=shader.base_color.b=shader.base_color.a=1
        shader.base_color_scale=1
        shapes.append(shape)
        return shape
    phases=('Night','Dawn','Day','Dusk','Squall','Afterglow') if phase=='Cycle' else (phase,)
    for i,art in enumerate(phases):
        panel=effect(art+' panorama',art)
        panel.alpha_property.flags=4109 if art=='Night' else 4333
        opacity={'Night':.88,'Dawn':.66,'Day':.55,'Dusk':.74,'Squall':.95,'Afterglow':.92}[art]
        panel.shader_property.base_color.a=opacity if phase!='Cycle' or art=='Day' else 0
        panel.shader_property.base_color_scale={'Night':.80,'Dawn':.85,'Day':.82,'Dusk':.92,'Squall':.75,'Afterglow':.73}[art]
        def dome(u,v):
            deg=90-100*v
            return 2*math.pi*u,math.radians(deg),25-i*.3,u,min(.9998,max(.0002,1-deg/90)),min(1,max(0,(deg+10)/9))
        surface(panel,96,26,dome)
    for layer in range(2):
        mist=effect('Drifting mist '+str(layer+1),'Mist')
        shader=mist.shader_property
        mist.alpha_property.flags=4333
        density={'Cycle':.1,'Night':.15,'Dawn':.41,'Day':.035,'Dusk':.10,'Squall':.35,'Afterglow':.27}[phase]*(1-.33*layer)
        shader.base_color.a=density
        def fog(u,v):
            az=2*math.pi*u
            deg=-2+(1-v)*(11-3*layer)+1.4*math.sin(3*az+layer)
            return az,math.radians(deg),20-layer*.5,u,1-v,math.sin(math.pi*v)**.65
        surface(mist,72,8,fog)
        period=(823,1133)[layer]
        curve(doc,shader,'U_OFFSET',[(0,0),(period,(-1,1)[layer])])
        curve(doc,shader,'V_SCALE',[(0,1.35),(period*.31,.81),(period*.55,.95),(period*.77,1.43),(period,1.35)])
    for layer in range(2 if phase in ('Night','Cycle') else 0):
        shape=effect('Aurora','Curtain')
        shape.name=('Polar arc','Outer folded veil')[layer]
        def point(u,v):
            t=2*math.pi*u
            h=math.radians(-100+215*u+18*layer+7*math.sin(2*t+.8*layer))
            low=7+6*layer+3.1*math.sin(1.7*t+.6*layer)+1.9*math.sin(4*t+layer)
            elev=low+(1-v)*(26+6*math.sin(2.5*t+layer))
            fade=math.sin(math.pi*u)**1.35 * min(1,v*6,(1-v)*14)
            return h,math.radians(elev),18.6-.7*layer,1.3*u+.37*layer,1-v,fade
        surface(shape,104,14,point)
        shader=shape.shader_property
        shader.source_texture=r'textures\SafeHavenSky\Curtain.dds'
        shader.shader_flags_1=(1<<31)|(1<<3)
        shader.shader_flags_2=(1<<4)|(1<<5)
        shader.lighting_influence=0
        shader.uv_offset.u=shader.uv_offset.v=0
        shader.controller=None
        shader.base_color_scale=1
        shader.texture_clamp_mode=2
        shader.base_color.r=shader.base_color.g=shader.base_color.b=1
        shader.base_color.a=(.70,.41)[layer]
        # Distinct unbroken phases. Texture scroll repeats at a whole UV unit.
        period=(196,283)[layer]
        curve(doc,shader,'U_OFFSET',[(0,0),(period,(-1,1)[layer])])
        growth,peak,end=((870,1650,5730),(1350,2660,7030))[layer]
        curve(doc,shader,'V_SCALE',[(0,1.60),(growth,1.29),(peak,.72),(peak+620,.89),(end,1.60)])
        curve(doc,shader,'EMISSIVE_MULTIPLE',[(0,.71),(growth,.84),(peak,1.38),(peak+390,1.04),(end,.71)])
    if phase in ('Cycle','Squall','Afterglow'):
        for i in range(2):
            low=effect('Low scud '+str(i+1),'Scud' if i else 'Shelf')
            low.alpha_property.flags=4333
            sh=low.shader_property
            sh.base_color.a=0 if phase=='Cycle' else .32
            def deck(u,v):
                az=2*math.pi*u
                if i==0:
                    elevation=90-92*v
                    return az,math.radians(elevation),16.7,u+.19,min(1,max(0,1-elevation/90)),min(1,max(0,(elevation+2)/4))
                deg=4+3*i+(1-v)*(41+8*math.sin(az*2+i))+3*math.sin(az*3+i)
                return az,math.radians(deg),16.7-.4*i,1.5*u+.38*i,v,math.sin(math.pi*v)**.8
            surface(low,84,12,deck)
            period=(1133,433)[i]
            curve(doc,sh,'U_OFFSET',[(0,0),(period,(1,-1)[i])])
            curve(doc,sh,'V_SCALE',[(0,1),(period*.45,.96 if i==0 else .81),(period,1)])
    if phase=='Cycle':
        # Each lobe samples the same hemisphere coordinates as the cloud layer.
        # Only the neighbouring lobes at the strike bearing and elevation are drawn.
        for art in ('Squall','Afterglow'):
            for high in (0,1):
                for sector in range(8):
                    sh=effect(f'{art} charge {high} {sector}',art)
                    sh.shader_property.base_color.a=0
                    def lobe(u,v):
                        angle=(sector*45+(u-.5)*122)/360
                        elev=(57 if high else 26)+(v-.5)*78
                        fall=(math.sin(u*math.pi)*math.sin(v*math.pi))**1.55
                        fade=min(1,max(0,(elev+1)/7),max(0,(91-elev)/5))
                        return 2*math.pi*angle,math.radians(elev),15.8,angle,max(.0002,min(.9998,1-elev/90)),fall*fade
                    surface(sh,22,14,lobe)
    root.num_children=len(shapes)
    root.reset_field('children')
    for i,shape in enumerate(shapes):root.children[i]=shape
    write(doc,phase)


if __name__=='__main__':
    for phase in ('Dawn','Day','Dusk','Night','Cycle','Squall','Afterglow'):
        weather_model(phase)

