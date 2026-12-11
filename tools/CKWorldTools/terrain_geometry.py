"""Small dependency-free mesh partitioner. Coordinates and recipe dimensions are meters.

Every source triangle is clipped against tile planes. Attributes are interpolated
with the cuts, so a large triangle is not duplicated whole into adjacent tiles.
"""
import math
import re

EPS=1e-9

def finite(value,label='value'):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):raise ValueError(label+' must be finite')
    return float(value)

def vector(value,count=3,label='vector'):
    if not isinstance(value,(list,tuple)) or len(value)!=count:raise ValueError(label+' needs '+str(count)+' components')
    return tuple(finite(v,label) for v in value)

def validate_recipe(raw):
    """Validate bounded build work before Blender creates any geometry."""
    config=dict(raw)
    if config.get('version',1)!=1:raise ValueError('Unsupported terrain recipe version')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}',config.get('id','')):raise ValueError('Terrain id must begin with a letter and contain letters, digits or underscores (48 max)')
    units=finite(config.get('units_per_meter',70),'units_per_meter');tile=finite(config.get('tile_size_m',16),'tile_size_m')
    if not .001<=units<=100000 or not .1<=tile<=10000:raise ValueError('Scale or tile size is outside supported bounds')
    limit=config.get('section_triangle_limit',50000)
    if isinstance(limit,bool) or not isinstance(limit,int) or not 16<=limit<=200000:raise ValueError('section_triangle_limit must be 16 to 200000')
    base=dict(config.get('base',{}));kind=base.get('kind','grid')
    if kind not in ('grid','mesh','heightmap'):raise ValueError('Base must be grid, heightmap or mesh')
    if kind in ('grid','heightmap'):
        size=vector(base.get('size_m',[32,32]),2,'base size');resolution=base.get('resolution',[32,32])
        if any(v<=0 or v>100000 for v in size):raise ValueError('Base dimensions must be positive and bounded')
        if len(resolution)!=2 or any(isinstance(v,bool) or not isinstance(v,int) or not 1<=v<=512 for v in resolution):raise ValueError('Grid resolution must be 1 to 512 quads per axis')
        if (resolution[0]+1)*(resolution[1]+1)>270000:raise ValueError('Base grid exceeds vertex limit')
        thickness=finite(base.get('thickness_m',2),'thickness_m')
        if thickness<=0:raise ValueError('Base thickness must be positive for solid boolean terrain')
        finite(base.get('height_m',0),'height_m')
        heights=vector(base.get('height_range_m',[0,10]),2,'height range')
        if any(abs(v)>100000 for v in heights):raise ValueError('Height range exceeds supported world dimensions')
        if kind=='heightmap' and not (base.get('path') or base.get('heightmap')):raise ValueError('Heightmap base needs an image path')
    else:
        if not isinstance(base.get('path'),str) or not base['path']:raise ValueError('Imported mesh needs a path')
        if finite(base.get('source_units_per_meter',1),'source_units_per_meter')<=0:raise ValueError('Imported mesh units must be positive')
    modifiers=config.get('modifiers',[])
    if not isinstance(modifiers,list) or len(modifiers)>64:raise ValueError('Use at most 64 modifiers')
    for mod in modifiers:
        if mod.get('kind') not in ('volume','noise','paint','boundary_blend'):raise ValueError('Modifier kind must be volume, noise, paint or boundary_blend')
        if mod['kind']=='volume':
            if mod.get('operation','ADD') not in ('ADD','SUBTRACT','INTERSECT'):raise ValueError('Volume operation must be ADD, SUBTRACT or INTERSECT')
            if mod.get('shape','BOX') not in ('BOX','SPHERE','CYLINDER'):raise ValueError('Unknown volume shape')
            if any(v<=0 for v in vector(mod.get('size_m',[1,1,1]),label='volume size')):raise ValueError('Volume dimensions must be positive')
            vector(mod.get('center_m',[0,0,0]));vector(mod.get('rotation_degrees',[0,0,0]))
        elif mod['kind']=='noise':
            finite(mod.get('strength_m',1));scale=finite(mod.get('scale_m',4))
            if scale<=0:raise ValueError('Noise scale must be positive')
        elif mod['kind']=='paint':
            vector(mod.get('center_m',[0,0,0]));radius=finite(mod.get('radius_m',2))
            if radius<=0 or not 0<=finite(mod.get('strength',1))<=1:raise ValueError('Paint radius/strength is invalid')
        elif mod['kind']=='boundary_blend':
            if finite(mod.get('width_m',3))<=0 or mod.get('target','plane') not in ('plane','heightmap'):raise ValueError('Boundary blend needs positive width and plane/heightmap target')
            finite(mod.get('height_m',0))
            if mod.get('target')=='heightmap' and not mod.get('heightmap'):raise ValueError('Boundary target heightmap needs a path')
            vector(mod.get('height_range_m',[0,10]),2,'boundary height range')
    materials=config.get('materials',[{'name':'Terrain','color':[.32,.28,.22,1]}])
    if not isinstance(materials,list) or not 1<=len(materials)<=16:raise ValueError('Use 1 to 16 materials')
    for mat in materials:
        if any(not 0<=v<=1 for v in vector(mat.get('color',[.32,.28,.22,1]),4,'material color')):raise ValueError('Material color components must be 0 to 1')
        if finite(mat.get('uv_scale_m',2))<=0:raise ValueError('UV scale must be positive')
        bgsm=mat.get('bgsm','')
        if bgsm and (not isinstance(bgsm,str) or '..' in bgsm.replace('\\','/').split('/') or ':' in bgsm or bgsm.startswith(('/','\\'))):raise ValueError('BGSM must be a game-relative path')
    for mod in modifiers:
        if mod['kind']=='paint' and (isinstance(mod.get('material',0),bool) or not isinstance(mod.get('material',0),int) or not 0<=mod.get('material',0)<len(materials)):raise ValueError('Paint material index is invalid')
    config.update(version=1,base=base,modifiers=modifiers,materials=materials,units_per_meter=units,tile_size_m=tile,section_triangle_limit=limit)
    return config

def triangle_area(a,b,c):
    x=[b[i]-a[i] for i in range(3)];y=[c[i]-a[i] for i in range(3)]
    return .5*math.sqrt(sum(v*v for v in (x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0])))

def _clip(poly,axis,bound,greater):
    if not poly:return []
    output=[];previous=poly[-1];inside=lambda v:v[axis]>=bound-EPS if greater else v[axis]<=bound+EPS
    previous_in=inside(previous)
    for current in poly:
        current_in=inside(current)
        if current_in!=previous_in:
            t=(bound-previous[axis])/(current[axis]-previous[axis]);cut=[a+(b-a)*t for a,b in zip(previous,current)];cut[axis]=bound;output.append(tuple(cut))
        if current_in:output.append(current)
        previous,previous_in=current,current_in
    return output

def partition_triangles(triangles,tile_size,triangle_limit=50000,max_sections=1024):
    """Triangles: dictionaries with corners [XYZ + interpolated attributes], material.

    Returns tile keys -> triangle dictionaries with global coordinates. Payloads
    after XYZ can include UV, normal, RGBA and material weights in a fixed order.
    """
    tile_size=finite(tile_size,'tile_size')
    if tile_size<=0:raise ValueError('Tile size must be positive')
    sections={};source_area=0.;output_area=0.
    for tri in triangles:
        points=tri['corners']
        if len(points)!=3 or len({len(p) for p in points})!=1 or len(points[0])<3:raise ValueError('Every triangle needs three equally sized corner records')
        if any(not math.isfinite(v) for p in points for v in p):raise ValueError('Nonfinite mesh payload')
        area=triangle_area(*points)
        if area<EPS:continue
        source_area+=area;ranges=[]
        for axis in (0,1):
            lo=min(p[axis] for p in points);hi=max(p[axis] for p in points)
            first=math.floor(lo/tile_size);last=math.floor(hi/tile_size) if hi-lo<EPS else math.ceil(hi/tile_size-EPS)-1
            ranges.append(range(first,max(first,last)+1))
        if len(ranges[0])*len(ranges[1])>max_sections:raise ValueError('One triangle spans too many sections; reduce terrain extent or increase tile size')
        for ix in ranges[0]:
            for iy in ranges[1]:
                poly=list(points)
                for axis,bound,greater in ((0,ix*tile_size,True),(0,(ix+1)*tile_size,False),(1,iy*tile_size,True),(1,(iy+1)*tile_size,False)):poly=_clip(poly,axis,bound,greater)
                for j in range(1,len(poly)-1):
                    corners=[poly[0],poly[j],poly[j+1]];clipped_area=triangle_area(*corners)
                    if clipped_area<EPS:continue
                    key=(ix,iy)
                    if key not in sections:
                        if len(sections)>=max_sections:raise ValueError('Terrain exceeds maximum section count')
                        sections[key]=[]
                    sections[key].append({'corners':corners,'material':tri.get('material',0),'smooth':tri.get('smooth',False)})
                    if len(sections[key])>triangle_limit:raise ValueError('Section '+str(key)+' exceeds triangle limit; reduce detail or tile size')
                    output_area+=clipped_area
    if abs(source_area-output_area)>max(1e-6,source_area*1e-7):raise ValueError('Partition area coverage changed')
    return sections,{'source_area_m2':source_area,'partition_area_m2':output_area,'section_count':len(sections)}

def paint_at(point,materials,modifiers,base_color=(1,1,1,1)):
    """Recipe paint weights are deterministic at shared tile boundary positions."""
    weights=[1.]+[0.]*(len(materials)-1);color=list(materials[0].get('color',base_color))
    for mod in modifiers:
        if mod.get('kind')!='paint' or mod.get('enabled',True) is False:continue
        distance=math.dist(point,mod.get('center_m',[0,0,0]));radius=mod.get('radius_m',2)
        if distance>=radius:continue
        value=(1-distance/radius)**max(.01,mod.get('falloff',1))*mod.get('strength',1);index=mod.get('material',0)
        weights=[w*(1-value) for w in weights];weights[index]+=value
        target=materials[index].get('color',[1,1,1,1]);color=[a*(1-value)+b*value for a,b in zip(color,target)]
    return tuple(color),weights
