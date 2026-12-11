"""Build two continuous stream-aligned Fresnel/current passes above the placed native water."""
import io
import json
import math
from pathlib import Path
import sys

here=Path(__file__).resolve().parent
project=here.parent
game=project.parents[2]
sys.path.insert(0,str(game/'Tools/BlenderEffectWorkshop/fo4_effect_workshop'))
import native
codec=native.dependencies(game)
from nifgen.formats.nif import classes as N
from ba2_assets import read_asset
from garden import UNITS,WATER,west_x,east_x,south_y,fork_y,ground,water_tiles

STREAMS=(('West',west_x,True,-61.,61.),('East',east_x,True,-61.,61.),('South',south_y,False,-17.,17.),('Fork',fork_y,False,-23.,23.))
PASSES=(('River current mirror','WaterRipple','MirrorBase','MirrorMask',8.,.37),
        ('River current glints','CapillaryNormal','CapillaryCrest','CapillaryMask',5.,.27))

def ramp(a,b,x):
    n=min(1.,max(0.,(x-a)/(b-a)));return n*n*(3-2*n)

def strip(name,curve,vertical,lo,hi):
    rows=round((hi-lo)/.42)+1;cols=23
    arc=0.;last=None;points=[];faces=[]
    for i in range(rows):
        s=lo+i*(hi-lo)/(rows-1)
        center=(curve(s),s) if vertical else (s,curve(s))
        if last:arc+=math.dist(center,last)
        last=center
        slope=(curve(s+.01)-curve(s-.01))/.02
        dx,dy=(slope,1.) if vertical else (1.,slope)
        norm=math.hypot(dx,dy);dx/=norm;dy/=norm
        width={'West':2.65+.54*math.cos(.12*s),'East':3.55+.72*math.sin(.1*s),'South':1.08,'Fork':1.38}[name]
        width=width*1.72/norm
        for j in range(cols):
            v=2.*j/(cols-1)-1.;lane=width*v
            x,y=center[0]-dy*lane,center[1]+dx*lane
            depth=WATER-ground(x,y)
            alpha=ramp(-.04,.24,depth)*(1-ramp(.86,1.,abs(v)))
            if not vertical:
                # The primary reach supplies the reflection at a confluence. Fade in
                # the tributary laterally so intersecting charts never make a hard V.
                distance=min(abs(x-west_x(y))/(2.65+.54*math.cos(.12*y)),abs(x-east_x(y))/(3.55+.72*math.sin(.1*y)))
                alpha*=ramp(.38,.99,distance)
            points.append((x,y,dx,dy,arc,lane,v,alpha,vertical))
            if i and j:
                d=i*cols+j;a=d-cols-1;b=d-1;c=d-cols
                # +s points along the actual stream; +lane is its left normal.
                faces.extend(((a,b,d),(a,d,c)))
    return points,faces

def coating(doc,template,stride,points,faces,n):
    label,normal,base,mask,period,_=PASSES[n]
    shape=N.BSTriShape(doc);shape.name=label;shape.flags=14;shape.vertex_desc=template.vertex_desc
    sh=N.BSEffectShaderProperty(doc);shape.shader_property=sh
    sh.shader_flags_1=(1<<31)|(1<<7)|(1<<6)|(1<<3);sh.shader_flags_2=1<<5
    prefix='Textures\\MoonGarden\\'
    sh.source_texture=prefix+base+'.dds';sh.normal_texture=prefix+normal+'.dds'
    sh.env_map_texture=prefix+'StreamMirror.dds';sh.env_mask_texture=prefix+mask+'.dds'
    sh.environment_map_scale=(1.12,.66)[n];sh.texture_clamp_mode=3;sh.lighting_influence=0
    sh.base_color.r=sh.base_color.g=sh.base_color.b=sh.base_color.a=1;sh.base_color_scale=1.
    sh.falloff_start_angle=.97;sh.falloff_stop_angle=.03
    sh.falloff_start_opacity=(.35,.27)[n];sh.falloff_stop_opacity=(.85,.64)[n]
    alpha=N.NiAlphaProperty(doc);alpha.flags=4845;alpha.threshold=0;shape.alpha_property=alpha
    shape.num_vertices=len(points);shape.num_triangles=len(faces)
    shape.data_size=len(points)*stride+len(faces)*6;shape.reset_field('vertex_data');shape.reset_field('triangles')
    for vertex,(x,y,dx,dy,arc,lane,v,opacity,vertical) in zip(shape.vertex_data,points):
        vertex.vertex.x=x*UNITS;vertex.vertex.y=y*UNITS;vertex.vertex.z=.08*n+(0 if vertical else .045)
        vertex.normal.x=vertex.normal.y=0;vertex.normal.z=1
        vertex.tangent.x=dx;vertex.tangent.y=dy;vertex.tangent.z=0
        vertex.bitangent_x=-dy;vertex.bitangent_y=dx;vertex.bitangent_z=0
        # Bend the crests toward each bank and slow their travel in tributaries.
        longitudinal=arc*(1 if vertical else 1.5)/period+.18*v*v*math.sin(arc*.17)+.11*v
        vertex.uv.u=longitudinal+(0.37 if n else 0.)
        vertex.uv.v=lane/(3.8 if n else 5.3)+.19*math.sin(arc*.16)+(.4 if n else 0.)
        vertex.vertex_colors.r=vertex.vertex_colors.g=vertex.vertex_colors.b=255
        vertex.vertex_colors.a=round(255*opacity)
    for tri,(a,b,c) in zip(shape.triangles,faces):tri.v_1,tri.v_2,tri.v_3=a,b,c
    xs=[p[0]*UNITS for p in points];ys=[p[1]*UNITS for p in points]
    mx=(min(xs)+max(xs))*.5;my=(min(ys)+max(ys))*.5
    shape.bounding_sphere.center.x=mx;shape.bounding_sphere.center.y=my
    shape.bounding_sphere.radius=math.ceil(max(math.hypot(x-mx,y-my) for x,y in zip(xs,ys)))
    return shape

def build():
    raw=read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/effects/laserbeamloopred.nif')
    doc=codec.from_stream(io.BytesIO(raw));template=next(b for b in doc.blocks if type(b).__name__=='BSTriShape')
    stride=(template.data_size-int(template.num_triangles)*6)//int(template.num_vertices)
    root=N.NiNode(doc);root.name='Stream specular surface';root.flags=14;doc.roots=[root]
    root.num_children=len(PASSES);root.reset_field('children')
    bsx=N.BSXFlags(doc);bsx.name='BSX';bsx.integer_data=1;root.add_extra_data(bsx)
    points=[];faces=[];reports=[]
    tiles=set(water_tiles())
    for stream in STREAMS:
        v,indices=strip(*stream)
        ids={};count=0
        for tri in indices:
            if max(v[k][7] for k in tri)<.006:continue
            # The native water is authoritative even at the edge of its placed tiles.
            if not all((math.floor((v[k][0]*UNITS+512)/1024)*1024,math.floor((v[k][1]*UNITS+512)/1024)*1024) in tiles for k in tri):continue
            for k in tri:
                if k not in ids:ids[k]=len(points);points.append(v[k])
            faces.append(tuple(ids[k] for k in tri));count+=1
        reports.append({'channel':stream[0],'triangles':count})
    for n in range(len(PASSES)):root.children[n]=coating(doc,template,stride,points,faces,n)
    out=project/'stage/Data/Meshes/MoonGarden/StreamReflection.nif'
    with out.open('wb') as f:codec.to_stream(doc,f)
    with out.open('rb') as f:test=codec.from_stream(f)
    for s,spec in zip(test.roots[0].children,PASSES):
        assert s.name==spec[0] and s.shader_property.normal_texture.endswith('\\'+spec[1]+'.dds')
        assert s.num_triangles==len(faces) and s.num_vertices==len(points)
        assert max(p.vertex.z for p in s.vertex_data)<.15 and max(p.uv.u for p in s.vertex_data)>4
        assert not s.controller and not s.shader_property.controller
        assert all((project/'stage/Data'/path).is_file() for path in (s.shader_property.source_texture,s.shader_property.env_map_texture,s.shader_property.env_mask_texture,s.shader_property.normal_texture))
    result={'nativeWater':'MoonGardenStreamWater (0802) / Water1024 activators (0803)','reference':'0B83','channels':reports,
            'surfaceVerticesPerPass':len(points),'trianglesPerPass':len(faces),'passes':[{'shape':s[0],'periodMetres':s[4],'speedMetresPerSecond':s[5]} for s in PASSES]}
    (here/'water-surface.json').write_text(json.dumps(result,indent=2));print(result)

if __name__=='__main__':build()
