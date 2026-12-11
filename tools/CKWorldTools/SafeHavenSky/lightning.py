"""Build three world-space forked discharges with a narrow core and colored corona."""
import math
import random
from meshes import load, write, C
from fallout_atmosphere import ground_scatter

BOLTS={'Ice':(53,(.23,.62,1.)), 'Violet':(107,(.73,.26,1.)), 'Amber':(173,(1.,.51,.19))}


def channels(seed):
    rng=random.Random(seed)
    top=(rng.uniform(-330,330),rng.uniform(-380,380),rng.uniform(4900,6100))
    def path(a,b,n,noise):
        pts=[a]
        for j in range(1,n):
            u=j/n
            amp=noise*math.sin(math.pi*u)**.45
            pts.append(tuple(a[k]+(b[k]-a[k])*u+rng.uniform(-amp,amp)*(1 if k!=2 else .23) for k in range(3)))
        return [*pts,b]
    # Nested displacement produces a crooked trunk at both cloud and spark scale.
    coarse=path(top,(0,0,-80),10,340)
    main=[]
    for a,b in zip(coarse,coarse[1:]):main.extend(path(a,b,5,85)[:-1])
    main.append(coarse[-1])
    streams=[(main,1.)]
    for j in (3,7,12,16,22,27,34):
        a=main[j]
        angle=rng.uniform(0,math.tau)
        reach=rng.uniform(490,1200)
        end=(a[0]+math.cos(angle)*reach,a[1]+math.sin(angle)*reach,max(120,a[2]-rng.uniform(450,1630)))
        twig=path(a,end,12,110)
        streams.append((twig,.42))
        for index in (3,7):
            p=twig[index]
            dest=(p[0]+rng.uniform(-460,460),p[1]+rng.uniform(-370,370),p[2]-rng.uniform(100,480))
            streams.append((path(p,dest,6,40),.20))
    return streams


def build(name,seed,tint):
    doc=load('underwateraurora')
    root=doc.roots[0]
    root.name='Safe Haven '+name+' discharge'
    donor=root.children[0]
    shapes=[]
    for corona in (True,False):
        shape=C.BSTriShape(doc)
        shape.name='Colored corona' if corona else 'Return stroke'
        shape.flags=14
        shape.vertex_desc=donor.vertex_desc
        shape.alpha_property=C.NiAlphaProperty(doc)
        shape.alpha_property.flags=4109
        shader=C.BSEffectShaderProperty(doc)
        shape.shader_property=shader
        shader.shader_flags_1=(1<<31)|(1<<3)
        shader.shader_flags_2=(1<<4)|(1<<5)
        shader.source_texture=r'textures\SafeHavenSky\Discharge.dds'
        shader.base_color.r,shader.base_color.g,shader.base_color.b=tint if corona else tuple(.84+.16*c for c in tint)
        shader.base_color.a=1
        shader.base_color_scale=1.65 if corona else 3.0
        verts=[];tris=[]
        for path,thickness in channels(seed):
            for plane in range(3):
                start=len(verts)
                angle=math.pi*plane/3
                for j,p in enumerate(path):
                    u=j/(len(path)-1)
                    width=(31 if corona else 5.2)*thickness*(1-.66*u if thickness<1 else 1-.22*u)
                    for side in (-1,1):
                        verts.append((p[0]+side*math.cos(angle)*width,p[1]+side*math.sin(angle)*width,p[2],(side+1)/2,u))
                for j in range(len(path)-1):
                    k=start+2*j
                    tris.extend(((k,k+1,k+2),(k+1,k+3,k+2)))
        stride=donor.vertex_desc.vertex_data_size*4
        shape.num_vertices,shape.num_triangles=len(verts),len(tris)
        shape.data_size=stride*len(verts)+6*len(tris)
        shape.reset_field('vertex_data');shape.reset_field('triangles')
        for q,(x,y,z,u,v) in zip(shape.vertex_data,verts):
            q.vertex.x,q.vertex.y,q.vertex.z=x,y,z
            q.uv.u,q.uv.v=u,v
            q.vertex_colors.r=q.vertex_colors.g=q.vertex_colors.b=q.vertex_colors.a=255
            q.normal.y=1
            q.tangent.x=1
        for tri,ids in zip(shape.triangles,tris):tri.v_1,tri.v_2,tri.v_3=ids
        shape.bounding_sphere.center.z=2800
        shape.bounding_sphere.radius=max(math.dist((x,y,z),(0,0,2800)) for x,y,z,_,_ in verts)+4
        shapes.append(shape)
    shapes.append(ground_scatter(doc,donor.vertex_desc,tint))
    root.num_children=len(shapes);root.reset_field('children')
    for i,shape in enumerate(shapes):root.children[i]=shape
    write(doc,'Bolt'+name)


if __name__=='__main__':
    for name,(seed,tint) in BOLTS.items():build(name,seed,tint)

