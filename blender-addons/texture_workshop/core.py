"""Material and image ownership. Source files are read-only; edits stay in .blend."""
from pathlib import Path
import json
import bpy
import numpy as np
from mathutils import Vector
from .image_io import readable_path
from . import attributes

PREFIX = 'TW | '
ROLES = ('color', 'roughness', 'normal', 'height', 'opacity', 'metallic', 'emissive', 'smoothspec', 'normal_dx', 'orm', 'rma')
# Channels of packed PBR maps. AO has no Principled input and stays unused.
PACKED = {'orm': {'roughness': 'Green', 'metallic': 'Blue'}, 'rma': {'roughness': 'Red', 'metallic': 'Green'}}

def read_array(collection, attribute, dtype, width=1):
    """collection.foreach_get into a new array, shaped (n, width) when width > 1."""
    values = np.empty(len(collection)*width, dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


def transform_points(matrix, points):
    """matrix @ vector for many float32 vectors, bit-identical to mathutils
    (float products accumulated in double, stored as float32)."""
    m = np.array(matrix, np.float32)
    out = np.empty((len(points), 3), np.float32)
    for row in range(3):
        total = np.zeros(len(points), np.float64)
        for column in range(m.shape[1]):
            total += (m[row, column]*points[:, column]) if column < 3 else np.float64(m[row, column])
        out[:, row] = total
    return out


def normalized_vectors(vectors):
    """Vector.normalized() for many vectors, bit-identical: squares summed in double,
    float32 square root and reciprocal; tiny vectors become zero."""
    wide = vectors.astype(np.float64)
    length = np.zeros(len(vectors), np.float64)
    for column in range(3):
        length += wide[:, column]*wide[:, column]
    keep = length > 1e-35
    scale = np.ones(len(vectors), np.float32)
    scale[keep] = np.float32(1)/np.sqrt(length[keep]).astype(np.float32)
    return np.where(keep[:, None], vectors*scale[:, None], np.float32(0))


def selected_mesh(context):
    obj = context.active_object
    if obj is None or obj.type != 'MESH' or obj.library or obj.data.library:
        raise ValueError('Select a local, editable mesh object first.')
    if context.mode not in {'OBJECT', 'PAINT_TEXTURE'}:
        raise ValueError('Switch to Object Mode or Texture Paint first.')
    return obj

def image_size(image):
    # Reading size forces Blender's lazy image decoder before checking has_data.
    width, height = image.size
    if width <= 0 or height <= 0 or not image.has_data or len(image.pixels) != width*height*4:
        source = image.get('tw_source') or image.filepath or image.name
        raise ValueError('Blender cannot read pixels from texture: ' + source + '. Choose a readable image file.')
    return width, height

def read_image(path, data=False, reload=False):
    path = Path(path)
    if not path.is_file():
        raise ValueError('Texture not found: '+str(path))
    # Own a separate image so changing its color space never changes a user's image.
    canonical = str(Path(path).resolve())
    stat=path.stat(); signature=json.dumps((stat.st_size,stat.st_mtime_ns))
    failed = []; cached=[]
    for im in bpy.data.images:
        if im.get('tw_source') == canonical and im.get('tw_data') == data:
            try:
                image_size(im)
            except ValueError:
                if im.get('tw_owned'): failed.append(im)
                continue  # An earlier failed load must not poison future attempts.
            if im.get('tw_source_stat')==signature: return im
            cached.append(im)
    if cached and not reload: return cached[-1]
    im = bpy.data.images.load(str(readable_path(path)), check_existing=False)
    try:
        im.colorspace_settings.name = 'Non-Color' if data else 'sRGB'
        image_size(im)
        im.pack()
        image_size(im)
    except (ValueError, RuntimeError, OSError) as error:
        bpy.data.images.remove(im)
        raise ValueError('Unable to load texture ' + canonical + ': ' + str(error)) from error
    im.name = PREFIX+Path(path).name
    im['tw_source'] = canonical
    im['tw_source_stat'] = signature
    im['tw_data'] = data
    im['tw_owned'] = True
    # Repair references left by earlier failed loads, including pink base materials.
    # Valid images (and their edits) are never replaced.
    for old in failed: old.user_remap(im)
    return im

def load_maps(item, reload=False):
    paths = {r: getattr(item, r) for r in ROLES if getattr(item, r, '')}
    if not paths:
        raise ValueError('Scan a folder and choose a texture, or set a file override.')
    for path in paths.values():
        if not Path(bpy.path.abspath(path)).is_file():
            raise ValueError('Texture not found: '+path)
    if paths.get('normal') and paths.get('normal_dx'):
        raise ValueError('Choose either an OpenGL or a DirectX normal map, not both.')
    if paths.get('orm') and paths.get('rma'):
        raise ValueError('Choose either a packed ORM/ARM or an RMA map, not both.')
    return {r: read_image(bpy.path.abspath(p), r not in {'color','emissive'}, reload=reload) for r,p in paths.items()}

def pixels(image):
    width, height = image_size(image)
    arr = np.empty(width*height*4, np.float32)
    image.pixels.foreach_get(arr)
    return arr.reshape(height,width,4)

def resize(arr, width, height):
    # Nearest sampling preserves masks and avoids a third-party dependency.
    yy=np.minimum((np.arange(height)*arr.shape[0]/height).astype(int),arr.shape[0]-1)
    xx=np.minimum((np.arange(width)*arr.shape[1]/width).astype(int),arr.shape[1]-1)
    return arr[yy[:,None],xx[None,:]]

def coverage_mode(maps, mode):
    for image in maps.values(): image_size(image)
    if mode=='MASK' and 'opacity' not in maps: raise ValueError('Choose an Opacity file for Mask coverage.')
    if mode=='ALPHA' and 'color' not in maps: raise ValueError('Choose a Color file for Image alpha coverage.')
    if not (maps.get('color') or maps.get('opacity')): raise ValueError('Choose a Color or Opacity image for a decal.')
    if mode != 'AUTO': return mode
    if 'opacity' in maps: return 'MASK'
    im=maps.get('color')
    if im:
        # One buffer read: every indexed im.pixels[i] copies the whole image.
        alpha=pixels(im)[:,:,3].ravel()
        if (alpha[::max(1,alpha.size//257)]<.99).any():
            return 'ALPHA'
    raise ValueError('This image has no detected transparency. Choose Dark pixels or Light pixels for coverage, or supply an Opacity file.')

def make_stencil(maps, mode, name, tint=(1,1,1)):
    mode=coverage_mode(maps,mode)
    key=json.dumps(([ (r,im.name) for r,im in sorted(maps.items())],mode,list(tint)))
    for existing in bpy.data.images:
        if existing.get('tw_stencil_key')==key:
            try: image_size(existing)
            except ValueError: continue
            return existing
    source=maps.get('color') or maps.get('opacity')
    if source is None: raise ValueError('A color image or opacity mask is needed.')
    w,h=image_size(source)
    # Working stencils are capped at 2K; source maps remain at full resolution.
    scale=min(1,2048/max(w,h)); w=max(1,int(w*scale)); h=max(1,int(h*scale))
    sampled=resize(pixels(source),w,h)
    rgba=sampled.copy()
    if 'color' not in maps: rgba[:,:,:3]=tint
    if mode=='MASK':
        if 'opacity' not in maps: raise ValueError('Choose an Opacity file for Mask coverage.')
        alpha=resize(pixels(maps['opacity']),w,h)[:,:,:3].mean(axis=2)
    elif mode=='ALPHA': alpha=rgba[:,:,3].copy()
    else:
        luminance=sampled[:,:,:3].mean(axis=2)
        alpha=1-luminance if mode=='DARK' else luminance
        rgba[:,:,:3]=tint
    rgba[:,:,3]=np.clip(alpha,0,1)
    im=bpy.data.images.new(PREFIX+name+' stencil',width=w,height=h,alpha=True)
    im['tw_owned']=True; im['tw_stencil_key']=key; im.alpha_mode='STRAIGHT'
    im.pixels.foreach_set(np.ascontiguousarray(rgba).ravel()); im.update(); im.pack()
    return im

def ensure_uv(context,obj):
    if obj.data.uv_layers: return obj.data.uv_layers.active.name
    from . import paint_uv
    return paint_uv.prepare(context,obj)

def owned_material(obj):
    mat=obj.active_material
    if mat is None:
        if obj.data.users>1: obj.data=obj.data.copy()
        mat=bpy.data.materials.new(PREFIX+obj.name)
        mat.use_nodes=True
        if obj.material_slots: obj.material_slots[obj.active_material_index].material=mat
        else: obj.data.materials.append(mat)
    elif mat.users>1 or mat.library or (obj.data.users>1 and obj.material_slots[obj.active_material_index].link!='OBJECT'):
        # Slot links belong to object when a mesh is shared.
        obj.material_slots[obj.active_material_index].link='OBJECT'
        mat=mat.copy(); obj.active_material=mat
    mat.use_nodes=True
    return mat

def make_node(nt,kind,name,xy):
    n=nt.nodes.new(kind); n.name=name; n.label=name; n.location=xy
    return n


def mask_transition(nt, mask, detail, node, amount=0):
    """Perturb only a mask's transition. Exact black/white stay exact."""
    def math(name, operation, a, b, xy):
        n=node('ShaderNodeMath',name,xy); n.operation=operation
        for i,value in enumerate((a,b)):
            if isinstance(value,(int,float)): n.inputs[i].default_value=value
            else: nt.links.new(value,n.inputs[i])
        return n
    inverse=math('Mask inverse','SUBTRACT',1,mask,(-1000,1000))
    edge=math('Transition only','MULTIPLY',mask,inverse.outputs[0],(-800,1000))
    centered=math('Centered edge texture','SUBTRACT',detail,.5,(-800,1300))
    gain=math('Blend edge detail','MULTIPLY',centered.outputs[0],amount,(-600,1300))
    modulation=math('Edge modulation','MULTIPLY',gain.outputs[0],edge.outputs[0],(-400,1100))
    combined=math('Detailed mask','ADD',mask,modulation.outputs[0],(-200,900))
    combined.use_clamp=True
    return combined.outputs[0],gain.inputs[1]

def directx_normal(nt, texture):
    """Rebuild positive Z from RG (including BC5) and invert Y for Blender."""
    def math(name, operation, a, b=0):
        n=make_node(nt,'ShaderNodeMath',name,(-450,-400)); n.operation=operation
        for i,value in enumerate((a,b)):
            if isinstance(value,(int,float)): n.inputs[i].default_value=value
            else: nt.links.new(value,n.inputs[i])
        return n.outputs[0]
    split=make_node(nt,'ShaderNodeSeparateColor','DirectX RG',(-650,-400))
    nt.links.new(texture.outputs['Color'],split.inputs[0])
    x=math('Normal X','SUBTRACT',math('Decode X','MULTIPLY',split.outputs['Red'],2),1)
    y=math('Normal Y','SUBTRACT',math('Decode Y','MULTIPLY',split.outputs['Green'],2),1)
    radius=math('XY squared','ADD',math('X squared','MULTIPLY',x,x),math('Y squared','MULTIPLY',y,y))
    z=math('Normal Z','SQRT',math('Safe Z squared','MAXIMUM',math('Z squared','SUBTRACT',1,radius),0))
    combine=make_node(nt,'ShaderNodeCombineColor','Reconstructed OpenGL normal',(-250,-400))
    nt.links.new(split.outputs['Red'],combine.inputs['Red'])
    nt.links.new(math('DirectX green flip','SUBTRACT',1,split.outputs['Green']),combine.inputs['Green'])
    nt.links.new(math('Encode Z','ADD',math('Half Z','MULTIPLY',z,.5),.5),combine.inputs['Blue'])
    return combine.outputs[0]


def channel_sockets(nt,textures,node=None):
    """Roughness/metallic outputs. Separate maps take precedence over a packed ORM/ARM/RMA map."""
    node=node or (lambda kind,name,xy: make_node(nt,kind,name,xy))
    sockets={r:textures[r].outputs['Color'] for r in ('roughness','metallic') if r in textures}
    for role,layout in PACKED.items():
        if role in textures and set(layout)-set(sockets):
            split=node('ShaderNodeSeparateColor','Packed '+role.upper()+' channels',(-400,900))
            nt.links.new(textures[role].outputs['Color'],split.inputs[0])
            for channel,output in layout.items(): sockets.setdefault(channel,split.outputs[output])
    return sockets


def pbr_nodes(nt,maps,uv_name='',extension='REPEAT'):
    """One PBR wiring path for base materials, decals and painted materials."""
    shader=make_node(nt,'ShaderNodeBsdfPrincipled','Surface',(300,180))
    nodes={}
    for i,(role,image) in enumerate(maps.items()):
        n=make_node(nt,'ShaderNodeTexImage',role.title(),(-650,360-i*250)); n.image=image
        n.extension=extension; nodes[role]=n
    if 'color' in nodes: nt.links.new(nodes['color'].outputs['Color'],shader.inputs['Base Color'])
    for role,socket in channel_sockets(nt,nodes).items():
        nt.links.new(socket,shader.inputs[role.title()])
    if 'emissive' in nodes:
        nt.links.new(nodes['emissive'].outputs['Color'],shader.inputs['Emission Color'])
        shader.inputs['Emission Strength'].default_value=1
    if 'smoothspec' in nodes:
        split=make_node(nt,'ShaderNodeSeparateColor','Fallout specular smoothness',(-400,650))
        nt.links.new(nodes['smoothspec'].outputs['Color'],split.inputs[0])
        # Principled is an authoring approximation, not Fallout's lighting model.
        nt.links.new(split.outputs['Red'],shader.inputs['Specular IOR Level'])
        if not shader.inputs['Roughness'].is_linked:
            inverse=make_node(nt,'ShaderNodeMath','Smoothness to roughness',(-150,650))
            inverse.operation='SUBTRACT'; inverse.inputs[0].default_value=1
            nt.links.new(split.outputs['Green'],inverse.inputs[1])
            nt.links.new(inverse.outputs[0],shader.inputs['Roughness'])
    normal=None
    if 'normal' in nodes or 'normal_dx' in nodes:
        normal=make_node(nt,'ShaderNodeNormalMap','OpenGL normal',(-130,-180))
        normal.uv_map=uv_name
        color=directx_normal(nt,nodes['normal_dx']) if 'normal_dx' in nodes else nodes['normal'].outputs['Color']
        nt.links.new(color,normal.inputs['Color'])
    if 'height' in nodes:
        bump=make_node(nt,'ShaderNodeBump','Fine height', (90,-250))
        bump.inputs['Distance'].default_value=.025
        nt.links.new(nodes['height'].outputs['Color'],bump.inputs['Height'])
        if normal: nt.links.new(normal.outputs['Normal'],bump.inputs['Normal'])
        normal=bump
    if normal: nt.links.new(normal.outputs['Normal'],shader.inputs['Normal'])
    return shader,nodes


def pbr_material(maps,name,decal=False,coverage='AUTO',tint=(1,1,1),uv_name=''):
    mode=coverage_mode(maps,coverage) if decal else None
    mat=bpy.data.materials.new(PREFIX+name); mat.use_nodes=True
    nt=mat.node_tree; nt.nodes.clear()
    shader,nodes=pbr_nodes(nt,maps,uv_name=uv_name,extension='EXTEND' if decal else 'REPEAT')
    output=make_node(nt,'ShaderNodeOutputMaterial','Output',(880,180))
    if decal:
        if mode in {'MASK','ALPHA'}:
            alpha=nodes['opacity'].outputs['Color'] if mode=='MASK' else nodes['color'].outputs['Alpha']
        else:
            source=nodes.get('color') or nodes.get('opacity')
            bw=make_node(nt,'ShaderNodeRGBToBW','Mask brightness',(-350,500))
            nt.links.new(source.outputs['Color'],bw.inputs[0]); alpha=bw.outputs[0]
            if mode=='DARK':
                inv=make_node(nt,'ShaderNodeMath','Invert dark mask',(-120,500)); inv.operation='SUBTRACT'; inv.inputs[0].default_value=1
                nt.links.new(alpha,inv.inputs[1]); alpha=inv.outputs[0]
        if mode in {'DARK','LIGHT'} or 'color' not in nodes:
            for edge in list(shader.inputs['Base Color'].links): nt.links.remove(edge)
            shader.inputs['Base Color'].default_value=(*tint,1)
        transparent=make_node(nt,'ShaderNodeBsdfTransparent','Outside decal',(300,520))
        mix=make_node(nt,'ShaderNodeMixShader','Alpha coverage',(630,200))
        nt.links.new(alpha,mix.inputs[0]); nt.links.new(transparent.outputs[0],mix.inputs[1]); nt.links.new(shader.outputs[0],mix.inputs[2]); nt.links.new(mix.outputs[0],output.inputs['Surface'])
        mat.surface_render_method='DITHERED'
    else: nt.links.new(shader.outputs[0],output.inputs['Surface'])
    return mat

def paint_layer(context,category,resolution):
    obj=selected_mesh(context)
    # Copies shared materials before adding nodes; preserves the existing shader.
    uvname=ensure_uv(context,obj); mat=owned_material(obj); nt=mat.node_tree
    attributes.prepare(obj,mat)
    if not any(control.category==category for control in mat.tw_layers):
        control=mat.tw_layers.add(); control.category=category
    for n in nt.nodes:
        if n.get('tw_layer')==category and n.type=='TEX_IMAGE' and n.image:
            return mat,n
    output=next((n for n in nt.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output),None)
    if output is None: output=make_node(nt,'ShaderNodeOutputMaterial','Material Output',(400,0))
    # All painted categories share ONE surface shader. Colors accumulate in
    # premultiplied form, then divide by combined alpha at the final shader.
    # This avoids multiplying closures on already complex materials.
    shared=next((n for n in nt.nodes if n.get('tw_composite')=='mix'),None)
    if shared is None:
        previous=output.inputs['Surface'].links[0].from_socket if output.inputs['Surface'].links else None
        if previous is None:
            previous=make_node(nt,'ShaderNodeBsdfPrincipled','Original base',(-100,200)).outputs[0]
        shared=make_node(nt,'ShaderNodeMixShader',PREFIX+'All painted decals',(output.location.x+600,output.location.y))
        shared['tw_composite']='mix'
        surface=make_node(nt,'ShaderNodeBsdfDiffuse',PREFIX+'Shared decal surface',(shared.location.x-240,shared.location.y-200))
        surface.inputs['Roughness'].default_value=.8
        unpremul=make_node(nt,'ShaderNodeVectorMath',PREFIX+'Unpremultiply paint',(surface.location.x-240,surface.location.y))
        unpremul.operation='DIVIDE'; unpremul['tw_composite']='color'
        nt.links.new(unpremul.outputs['Vector'],surface.inputs['Color'])
        nt.links.new(previous,shared.inputs[1]); nt.links.new(surface.outputs[0],shared.inputs[2]); nt.links.new(shared.outputs[0],output.inputs['Surface'])
        shared.inputs[0].default_value=0
        output.location.x+=850
    unpremul=next(n for n in nt.nodes if n.get('tw_composite')=='color')
    old_color=unpremul.inputs[0].links[0].from_socket if unpremul.inputs[0].links else None
    old_alpha=shared.inputs[0].links[0].from_socket if shared.inputs[0].links else None
    frame=make_node(nt,'NodeFrame',PREFIX+category+' paint layer',(output.location.x,output.location.y-450))
    frame.label=PREFIX+category+' | RGBA paint + opacity'
    image=bpy.data.images.new(PREFIX+obj.name+' '+category,width=resolution,height=resolution,alpha=True)
    image.generated_color=(0,0,0,0); image['tw_owned']=True; image['tw_canvas']=True
    # Generated images are lazy: materialize pixels before packing.
    image.pixels[0:4]=(0,0,0,0); image.update(); image.pack()
    texture=make_node(nt,'ShaderNodeTexImage',PREFIX+category+' canvas',(0,0)); texture.image=image
    texture['tw_layer']=category; texture.extension='EXTEND'
    uv=make_node(nt,'ShaderNodeUVMap',PREFIX+category+' UV',(-220,0)); uv.uv_map=uvname
    amount=make_node(nt,'ShaderNodeMath',PREFIX+category+' opacity',(320,300)); amount.operation='MULTIPLY'; amount.inputs[1].default_value=1
    amount.use_clamp=True
    amount['tw_opacity']=category
    color=make_node(nt,'ShaderNodeMixRGB',PREFIX+category+' color over',(620,0)); color.inputs[1].default_value=(0,0,0,1)
    inv=make_node(nt,'ShaderNodeMath',PREFIX+category+' inverse alpha',(580,300)); inv.operation='SUBTRACT'; inv.inputs[0].default_value=1
    alpha=make_node(nt,'ShaderNodeMath',PREFIX+category+' alpha over',(820,300)); alpha.operation='MULTIPLY_ADD'; alpha.inputs[1].default_value=0
    for n in (texture,uv,amount,color,inv,alpha): n.parent=frame
    nt.links.new(uv.outputs['UV'],texture.inputs['Vector'])
    nt.links.new(texture.outputs['Alpha'],amount.inputs[0])
    nt.links.new(amount.outputs[0],color.inputs[0]); nt.links.new(texture.outputs['Color'],color.inputs[2])
    if old_color: nt.links.new(old_color,color.inputs[1])
    nt.links.new(amount.outputs[0],inv.inputs[1]); nt.links.new(inv.outputs[0],alpha.inputs[0])
    if old_alpha: nt.links.new(old_alpha,alpha.inputs[1])
    nt.links.new(amount.outputs[0],alpha.inputs[2])
    nt.links.new(color.outputs[0],unpremul.inputs[0]); nt.links.new(alpha.outputs[0],unpremul.inputs[1]); nt.links.new(alpha.outputs[0],shared.inputs[0])
    return mat,texture

def activate_paint(context,mat,node,stencil=None,erase=False,mask_mode=False):
    for n in mat.node_tree.nodes: n.select=False
    node.select=True; mat.node_tree.nodes.active=node
    obj=selected_mesh(context)
    if context.mode!='PAINT_TEXTURE': bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    paint=context.scene.tool_settings.image_paint
    paint.mode='IMAGE' if mask_mode else 'MATERIAL'; paint.use_stencil_layer=False
    # Paint the surface under the brush regardless of its normal or face selection.
    # Occlusion remains on unless the user deliberately chooses Paint through.
    paint.use_normal_falloff=False;paint.use_backface_culling=False
    paint.use_occlude=not context.scene.tw_settings.paint_through
    if obj.data.users>1:obj.data=obj.data.copy()
    obj.data.use_paint_mask=False;obj.data.use_paint_mask_vertex=False
    for collection in (obj.data.vertices,obj.data.edges,obj.data.polygons):
        for element in collection:element.hide=False
    if mask_mode: paint.canvas=node.image
    for i,img in enumerate(mat.texture_paint_images):
        if img==node.image: mat.paint_active_slot=i; break
    name=PREFIX+(('Erase material' if erase else 'Paint material') if mask_mode else ('Erase decals' if erase else 'Stencil paint'))
    brush=bpy.data.brushes.get(name)
    if brush is None:
        brush=bpy.data.brushes.new(name,mode='TEXTURE_PAINT')
        brush.strength=1; brush.size=65; brush.spacing=8
    brush.use_paint_image=True; brush.image_brush_type='DRAW'
    brush.use_frontface=False;brush.use_frontface_falloff=False
    brush.blend='ERASE_ALPHA' if erase and not mask_mode else 'MIX'
    brush.color=(0,0,0) if mask_mode and erase else (1,1,1)
    brush.secondary_color=(1,1,1) if mask_mode and erase else (0,0,0)
    brush.use_alpha=not mask_mode
    if mask_mode:
        brush.color_type='COLOR'
    brush.use_fake_user=True
    if stencil:
        texture=bpy.data.textures.get(PREFIX+'Active stencil') or bpy.data.textures.new(PREFIX+'Active stencil',type='IMAGE')
        texture.image=stencil; brush.texture=texture; brush.texture_slot.map_mode='STENCIL'
        aspect=stencil.size[0]/max(1,stencil.size[1]); brush.stencil_dimension=(200*aspect,200)
        area=context.area
        brush.stencil_pos=((area.width if area else 1000)*.45,(area.height if area else 700)*.5)
    else: brush.texture=None
    if not brush.asset_data: brush.asset_mark()
    if context.area and context.area.type=='VIEW_3D': bpy.ops.wm.tool_set_by_id(name='builtin.brush')
    bpy.ops.brush.asset_activate(asset_library_type='LOCAL',relative_asset_identifier='Brush/'+brush.name)
    # Unified settings can otherwise silently override white tint/opacity.
    unified=paint.unified_paint_settings
    unified.use_unified_color=False; unified.use_unified_strength=False; unified.use_unified_size=False
    if context.area and context.area.type=='VIEW_3D': context.space_data.shading.type='MATERIAL'
    return brush

def place_decal(context,maps,settings,position,normal,target):
    material=pbr_material(maps,settings.category.title()+' decal',True,settings.coverage,settings.tint)
    source=maps.get('color') or maps.get('opacity')
    aspect=source.size[0]/max(1,source.size[1])
    width=settings.decal_size; height=width/aspect
    n=12; verts=[]; faces=[]
    for j in range(n+1):
        for i in range(n+1): verts.append(((i/n-.5)*width,(j/n-.5)*height,0))
    for j in range(n):
        for i in range(n):
            k=j*(n+1)+i; faces.append((k,k+1,k+n+2,k+n+1))
    mesh=bpy.data.meshes.new(PREFIX+'Decal grid'); mesh.from_pydata(verts,[],faces); mesh.update()
    uv=mesh.uv_layers.new(name='Decal UV')
    for p in mesh.polygons:
        for li in p.loop_indices:
            vi=mesh.loops[li].vertex_index; uv.data[li].uv=(vi%(n+1)/n,vi//(n+1)/n)
    ob=bpy.data.objects.new(PREFIX+settings.category.title()+' decal',mesh)
    context.collection.objects.link(ob); ob.data.materials.append(material)
    ob.location=Vector(position)+Vector(normal)*settings.offset
    ob.rotation_euler=Vector(normal).to_track_quat('Z','Y').to_euler()
    if target:
        # Parent while preserving world transform so the decal follows its host.
        context.view_layer.update(); matrix=ob.matrix_world.copy()
        ob.parent=target; ob.matrix_world=matrix
        mod=ob.modifiers.new('Surface fit - editable','SHRINKWRAP'); mod.target=target
        mod.wrap_method='PROJECT'; mod.use_project_z=True; mod.use_negative_direction=True
        mod.use_positive_direction=False; mod.project_limit=width; mod.offset=settings.offset
    ob['tw_decal']=True
    bpy.ops.object.select_all(action='DESELECT'); ob.select_set(True); context.view_layer.objects.active=ob
    return ob

def pack_workshop_images():
    count=0
    for image in bpy.data.images:
        # Include the original painting lab canvases when used in that scene.
        if image.has_data and (image.get('tw_owned') or image.name.startswith(('PAINT -','BLANK -'))):
            # Re-encoding an unchanged packed image only costs time.
            if image.packed_file and not image.is_dirty: continue
            image.pack(); count+=1
    return count
