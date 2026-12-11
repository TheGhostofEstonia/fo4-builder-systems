"""One reusable close-range fall and ripple pool. The game places each shape from its collision query."""
import math
from fallout_atmosphere import shape, children, load, write

def build():
    doc=load('underwateraurora')
    root=doc.roots[0]
    layout=root.children[0].vertex_desc
    root.name='Safe Haven surface snowfall'
    nodes=[]
    for i in range(160):
        # A fine, asymmetric folded lozenge rests almost flush against a solid surface.
        v=[(-1.35,0,0,.03,.5),(0,-.8,0,.48,.04),(1.6,.1,0,.96,.53),(0,.95,0,.52,.97),(0,0,.24,.53,.51)]
        tri=[(j,(j+1)%4,4) for j in range(4)]
        s=shape(doc,layout,'Falling fleck '+str(i),'Flake',(.39+.04*(i%4),1,.13+.04*(i%3),.93),2.6,v,tri,True)
        s.flags=15
        nodes.append(s)
    for i in range(32):
        v=[];tri=[]
        # Concentric wavelets with differing widths. Vertex alpha feathers both edges.
        for radius,width,opacity in [(1,.052,1),(.72,.035,.43)]:
            k=len(v)
            for j in range(41):
                a=j*math.tau/40
                for d in (-width,0,width):
                    r=radius+d;v.append((r*math.cos(a),r*math.sin(a),0,.5,.5))
            for j in range(40):
                for band in range(2):
                    a=k+j*3+band;tri.extend(((a,a+3,a+1),(a+1,a+3,a+4)))
        s=shape(doc,layout,'Water wave '+str(i),'Flake',(.57,.85,.82,.65),.98,v,tri,True)
        for j,vert in enumerate(s.vertex_data):
            vert.vertex_colors.a=(210 if j<123 else 92) if j%3==1 else 0
        s.flags=15;nodes.append(s)
    children(root,nodes)
    write(doc,'SurfaceFall')

if __name__=='__main__':build()
