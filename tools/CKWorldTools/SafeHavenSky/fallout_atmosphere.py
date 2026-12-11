"""Bake world-space mist, falling luminous flakes and illuminated haze at a strike."""
import math
import random
from meshes import C,load,write,curve

def shape(doc,layout,name,texture,tint,gain,vertices,triangles,additive=False):
    s=C.BSTriShape(doc);s.name=name;s.flags=14;s.rotation.set_identity();s.scale=1
    s.vertex_desc=layout
    s.alpha_property=C.NiAlphaProperty(doc)
    s.alpha_property.flags=4109 if additive else 4333
    sh=C.BSEffectShaderProperty(doc);s.shader_property=sh
    sh.shader_flags_1=(1<<31)|(1<<3)
    sh.shader_flags_2=(1<<4)|(1<<5)
    sh.source_texture='textures\\SafeHavenSky\\'+texture+'.dds'
    sh.texture_clamp_mode=0
    sh.base_color.r,sh.base_color.g,sh.base_color.b,sh.base_color.a=tint
    sh.base_color_scale=gain
    s.num_vertices=len(vertices);s.num_triangles=len(triangles)
    s.data_size=len(vertices)*layout.vertex_data_size*4+len(triangles)*6
    s.reset_field('vertex_data');s.reset_field('triangles')
    for v,(x,y,z,u,t) in zip(s.vertex_data,vertices):
        v.vertex.x,v.vertex.y,v.vertex.z=x,y,z
        v.uv.u,v.uv.v=u,t;v.normal.z=1;v.tangent.x=1
        v.vertex_colors.r=v.vertex_colors.g=v.vertex_colors.b=v.vertex_colors.a=255
    for tri,ids in zip(s.triangles,triangles):tri.v_1,tri.v_2,tri.v_3=ids
    s.bounding_sphere.radius=max(math.sqrt(x*x+y*y+z*z) for x,y,z,_,_ in vertices)+4
    return s

def card(verts,tris,center,right,up):
    start=len(verts)
    for a,b in ((-1,-1),(1,-1),(1,1),(-1,1)):
        verts.append((*[center[i]+a*right[i]+b*up[i] for i in range(3)],(a+1)*.5,(1-b)*.5))
    tris.extend(((start,start+1,start+2),(start,start+2,start+3)))

def children(root,items):
    bsx=next((x for x in root.extra_data_list if type(x).__name__=='BSXFlags'),None)
    if bsx is None:
        bsx=C.BSXFlags(root.context);bsx.name='BSX';root.add_extra_data(bsx)
    bsx.integer_data=1
    root.num_children=len(items);root.reset_field('children')
    for i,item in enumerate(items):root.children[i]=item

def ground_scatter(doc,layout,tint):
    # Low atmospheric return at the impact point supplements the actual point light
    # at terrain LOD distance. No upright emissive card is needed in the cloud deck.
    verts=[];tris=[]
    card(verts,tris,(0,0,3.8),(1560,0,0),(0,1560,0))
    return shape(doc,layout,'Impact scatter in ground haze','CloudCharge',(*tint,.62),.65,verts,tris,True)

def motion(doc,node,keys):
    ctl=C.NiTransformController(doc);ctl.flags=72;ctl.frequency=1;ctl.start_time=0;ctl.stop_time=keys[-1][0]
    ctl.target=node;node.controller=ctl
    ip=C.NiTransformInterpolator(doc);data=C.NiTransformData(doc);ctl.interpolator=ip;ip.data=data
    g=data.translations;g.num_keys=len(keys);g.interpolation=1;g.reset_field('keys')
    for k,(t,x,y,z) in zip(g.keys,keys):k.time=t;k.value.x,k.value.y,k.value.z=x,y,z
    _,node.translation.x,node.translation.y,node.translation.z=keys[0]

def flakes():
    rng=random.Random(2743);doc=load('underwateraurora');root=doc.roots[0];layout=root.children[0].vertex_desc;root.name='Groundfall';groups=[]
    for i in range(20):
        v=[];tr=[]
        for _ in range(20):
            x,y=rng.uniform(-1018,1018),rng.uniform(-1018,1018)
            size=rng.uniform(1.7,4.2);angle=rng.random()*math.tau
            # Two folded slivers retain a glint across viewing directions.
            for j in (0,1.57):
                card(v,tr,(x,y,size*.38),(size*math.cos(angle+j),size*math.sin(angle+j),.18*size),(.16*size,.20*size,size*.68))
        s=shape(doc,layout,'Spore fall '+str(i),'Flake',(.35+.24*rng.random(),1,.08+.17*rng.random(),.86),2.1,v,tr,True)
        period=rng.uniform(10.2,17.2);phase=rng.random()
        keys=[]
        stops=[j/48 for j in range(49)]+[.86,.94,.942,.948,.950]
        ticks=sorted({0.,1.,*[(k-phase)%1 for k in stops]})
        for u in ticks:
            q=(u+phase)%1
            if q>=.948:z=580
            elif q>=.942:z=-18+(q-.942)/.006*598
            elif q>.94:z=1-(q-.94)*9500
            else:z=max(.8,552*(1-q/.86))
            h=min(q,.86);a=math.tau*h
            keys.append((u*period,85*math.sin(a*2.7+i)+39*math.sin(a*5.2+.4*i),55*math.cos(a*2.2+.63*i)+h*68,z))
        motion(doc,s,keys)
        # One fast return is hidden after landing. Tint alpha is animated separately
        # so the group's positions never contract toward the tile origin.
        alphas=[]
        for u in ticks:
            q=(u+phase)%1
            opacity=max(0,min(1,q/.075,(.94-q)/.075))
            alphas.append((u*period,.86*opacity))
        curve(doc,s.shader_property,'ALPHA_TRANSPARENCY',alphas)
        groups.append(s)
    children(root,groups);write(doc,'Groundfall')

def mist():
    rng=random.Random(851);doc=load('underwateraurora');root=doc.roots[0];layout=root.children[0].vertex_desc;root.name='Safe Haven depth mist';fields=[]
    # Distinct heights and widths give nearby wisps parallax and leave sightlines through far banks.
    for band,count,width,height,opacity in [('Ground',48,1140,47,.33),('Basin',39,2450,180,.30),('Distant',32,3890,440,.30)]:
        v=[];tr=[];rad={'Ground':5800,'Basin':10000,'Distant':15700}[band]
        for j in range(count):
            angle=rng.random()*math.tau;d=rad*math.sqrt(rng.random());cx=math.sin(angle)*d;cy=math.cos(angle)*d
            a=rng.random()*math.tau;w=width*rng.uniform(.65,1.5);h=height*rng.uniform(.65,1.5)
            card(v,tr,(cx,cy,h*.65),(math.sin(a)*w,math.cos(a)*w,0),(0,0,h))
        s=shape(doc,layout,band+' mist','MistBank',(.57,.72,.56,opacity),.80,v,tr)
        prop=s.shader_property
        prop.shader_flags_1=(1<<31)|(1<<30)|(1<<6)|(1<<3)
        prop.soft_falloff_depth=64 if band=='Ground' else 150
        prop.falloff_start_angle=.96;prop.falloff_stop_angle=.16
        prop.falloff_start_opacity=1;prop.falloff_stop_opacity=0
        # The shader uses the actual face normal to fade grazing angles.
        for start in range(0,len(v),4):
            a,b=v[start],v[start+1];dx,dy=b[0]-a[0],b[1]-a[1];span=math.hypot(dx,dy)
            for k in range(start,start+4):
                vert=s.vertex_data[k];vert.normal.x,vert.normal.y,vert.normal.z=dy/span,-dx/span,0
        T={'Ground':79,'Basin':143,'Distant':219}[band]
        motion(doc,s,[(0,0,0,0),(T*.26,110,43,9),(T*.57,45,87,0),(T*.81,-92,25,-6),(T,0,0,0)])
        fields.append(s)
    children(root,fields);write(doc,'DepthMist')

if __name__=='__main__':flakes();mist()

