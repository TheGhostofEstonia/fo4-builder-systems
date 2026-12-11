"""Author a small, moonlit capillary ring at each native petal's water contact."""
import math
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from river_petals import GAME, N, STAGE, UNITS

TEXTURE = r'Textures\MoonGarden\PetalTouchdown.dds'
CONTACT_KEY = 'MoonGardenTouchdown'
LIFETIME = 1.45
SURFACE_OFFSET = -.06
MAX_RADIUS = 12.5


def paint_ripple():
    size = 256
    y, x = np.indices((size, size), dtype=np.float32)
    x = (x + .5) * 2 / size - 1
    y = (y + .5) * 2 / size - 1
    theta = np.arctan2(y, x)
    # A small wave crossing a moving surface loses circular symmetry. Rotate the
    # ripple slightly toward the local current and interrupt its moon reflection.
    cross = 11.7*x-7.9*y+.63*np.sin(5.2*y)
    crest_line = (.793 + .017*np.sin(2*theta+.7) + .009*np.cos(3*theta-.38)
                  + .004*np.sin(7*theta) + .0045*np.sin(cross))
    distance = np.hypot(x, y) - crest_line
    facing = np.maximum(0, .5+.5*np.cos(theta+1.12))**2.5
    broken = np.clip(.55 + .31*np.sin(cross) + .21*np.cos(8*theta-.6), .06, 1)
    def arc(angle, width):
        delta = np.arctan2(np.sin(theta-angle), np.cos(theta-angle))
        return np.exp(-.5*(delta/width)**2)
    # The crest has a soft directional reflection with two short glints on its
    # steepest facets. The unlit half gets only a faint displaced-water edge.
    glints = .48*arc(-1.32,.19) + .30*arc(-.54,.12) + .15*arc(2.40,.17)
    strength = .055 + .64*facing*broken + glints
    width = .009 + .008*broken + .003*arc(-1.2,.3)
    crest = np.exp(-(distance/width)**2) * strength
    shoulder = .13*np.exp(-((distance+.013)/.032)**2) * (.16+facing*broken)
    trough = np.exp(-((distance+.042)/(.020+.010*broken))**2) * (.045+.32*facing)
    # Only three fragments of the weaker trailing crest catch moonlight. Its
    # spacing changes where the two wavefronts meet the capillary cross-ripples.
    lag = .133+.027*np.sin(2*theta-.63)+.010*np.sin(5*theta+.20)
    rear_arcs = .12*arc(-1.75,.28) + .09*arc(-.46,.17) + .035*arc(2.58,.15)
    secondary = np.exp(-((distance+lag)/(.010+.007*broken))**2) * rear_arcs * (.35+.65*broken)
    weight = crest + shoulder + trough + secondary
    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for channel,(high,soft,low,inner) in enumerate(((179,82,16,136),(202,108,33,160),(205,117,43,168))):
        rgb[..., channel] = (crest*high+shoulder*soft+trough*low+secondary*inner)/np.maximum(weight,.00001)
    alpha = np.clip(weight*.82, 0, .86)
    pixels = np.dstack((rgb[:,:,2], rgb[:,:,1], rgb[:,:,0], alpha*255)).clip(0,255).astype(np.uint8)
    folder = STAGE / 'Textures/MoonGarden'
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'PetalTouchdown.tga'
        header = struct.pack('<BBBHHBHHHHBB',0,0,2,0,0,0,0,0,size,size,32,0x28)
        path.write_bytes(header + pixels.tobytes())
        subprocess.run([str(GAME/'Tools/TextureWorkshop/materials49/tools/texconv.exe'), '-nologo','-y',
                        '-f','BC7_UNORM_SRGB','-o',str(folder),str(path)],check=True,stdout=subprocess.DEVNULL)
    return folder / 'PetalTouchdown.dds'


def contact(trajectory, loop):
    # Track exporters may provide separate touchdown and visual-arrival times.
    # Sample the original trajectory at the precise contact, including its world XY.
    t = trajectory.fall if loop else trajectory.touch
    clock = (t-trajectory.offset) % trajectory.period if loop else t
    return clock, trajectory.state(t)[0]


def add_ripple(doc, descriptor, petal_node, trajectory, origin, *, loop):
    clock, point = contact(trajectory, loop)
    node = N.NiNode(doc)
    node.name = petal_node.name + ' ripple'
    # Register a bounded renderable on load. The runtime hides the independently
    # cloned material until this blade touches water.
    node.flags = 14
    node.scale = 9
    node.translation.x, node.translation.y, node.translation.z = [UNITS*(a-b) for a,b in zip(point, origin)]
    node.translation.z += SURFACE_OFFSET
    data = N.NiFloatExtraData(doc)
    data.name, data.float_data = CONTACT_KEY, clock
    node.add_extra_data(data)

    shape = N.BSTriShape(doc)
    shape.name = node.name + ' surface'
    shape.flags = 14
    shape.vertex_desc = descriptor
    material = N.BSEffectShaderProperty(doc)
    material.source_texture = TEXTURE
    material.shader_flags_1 = 1 << 31  # Depth test against the bank and the petal.
    material.shader_flags_2 = (1 << 5) | (1 << 4)  # Double-sided, vertex colour, no depth write.
    material.base_color.r = material.base_color.g = material.base_color.b = material.base_color.a = 1
    material.base_color_scale = 1
    material.texture_clamp_mode = 0
    material.lighting_influence = 0
    shape.shader_property = material
    alpha = N.NiAlphaProperty(doc)
    alpha.flags = 4845  # Source alpha / destination inverse source alpha, as on the river surface.
    alpha.threshold = 0
    shape.alpha_property = alpha

    shape.num_vertices, shape.num_triangles, shape.data_size = 4, 2, 4*24 + 2*6
    shape.reset_field('vertex_data')
    shape.reset_field('triangles')
    # The painted crest is at UV radius .8; a scale of N therefore gives a crest radius of N.
    for i, (x, y) in enumerate(((-1,-1),(1,-1),(1,1),(-1,1))):
        vertex = shape.vertex_data[i]
        vertex.vertex.x, vertex.vertex.y, vertex.vertex.z = 1.25*x, 1.25*y, 0
        vertex.normal.x, vertex.normal.y, vertex.normal.z = 0, 0, 1
        vertex.tangent.x, vertex.tangent.y, vertex.tangent.z = 1, 0, 0
        vertex.bitangent_x, vertex.bitangent_y, vertex.bitangent_z = 0, 1, 0
        vertex.uv.u, vertex.uv.v = (x+1)*.5, (y+1)*.5
        vertex.vertex_colors.r = vertex.vertex_colors.g = vertex.vertex_colors.b = vertex.vertex_colors.a = 255
    for tri, indices in zip(shape.triangles, ((0,1,2),(0,2,3))):
        tri.v_1, tri.v_2, tri.v_3 = indices
    shape.bounding_sphere.radius = 1.77
    node.num_children = 1
    node.reset_field('children')
    node.children[0] = shape
    return node


def verify_ripple(ripple_node, petal_node, trajectory, origin, *, loop):
    expected_clock, point = contact(trajectory, loop)
    marker = next(e for e in ripple_node.extra_data_list if e.name == CONTACT_KEY)
    shape = ripple_node.children[0]
    assert ripple_node.name == petal_node.name + ' ripple'
    assert len(ripple_node.children) == 1 and ripple_node.controller is None
    assert int(ripple_node.flags) & 1 == 0 and ripple_node.scale == 9 and int(shape.flags) & 1 == 0
    assert shape.num_vertices == 4 and shape.num_triangles == 2
    assert shape.shader_property.source_texture == TEXTURE and int(shape.alpha_property.flags) & 1
    assert abs(marker.float_data - expected_clock) < .00001
    centre = [a + b*UNITS for a,b in zip(ripple_node.translation, origin)]
    target = [a*UNITS for a in point]
    target[2] += SURFACE_OFFSET
    assert math.dist(centre,target) < .01
    # Verify against the serialized *petal* key, independently of the companion's static placement.
    keys = petal_node.controller.interpolator.data.translations.keys
    sample = min(keys, key=lambda k: abs(k.time-expected_clock))
    assert abs(sample.time-expected_clock) < .0001
    local_target = list(sample.value)
    local_target[2] += SURFACE_OFFSET
    assert math.dist(ripple_node.translation, local_target) < .015
    return dict(petal=petal_node.name, node=ripple_node.name, centre=[round(v,3) for v in centre],
                contactClock=round(expected_clock,5), lifetime=LIFETIME, maximumRadius=MAX_RADIUS,
                authoredRadius=9, idleOpacity=0, clockSource='petal native interpolator')


def crest_shape(doc, descriptor, *, blend):
    """Model the raised ridge itself for macro views and the shallow-water depth pass."""
    shape = N.BSTriShape(doc)
    shape.name = 'Capillary crest'
    shape.flags = 14
    shape.vertex_desc = descriptor
    shader = N.BSEffectShaderProperty(doc)
    shader.source_texture = r'Textures\MoonGarden\RiverPetal.dds'
    shader.shader_flags_1 = 1 << 31
    shader.shader_flags_2 = (1 << 5) | (1 << 4) | 1
    shader.base_color.r = shader.base_color.g = shader.base_color.b = shader.base_color.a = 1
    shader.base_color_scale = 1.15
    shader.texture_clamp_mode = 0
    shader.lighting_influence = 0
    shape.shader_property = shader
    if blend:
        alpha = N.NiAlphaProperty(doc)
        alpha.flags, alpha.threshold = 4845, 1
        shape.alpha_property = alpha

    segments = 48
    profile = ((.865,.002,.22),(.94,.032,.57),(1.0,.078,1.),(1.055,.006,.42))
    columns = len(profile)
    shape.num_vertices = segments * columns
    shape.num_triangles = 2 * segments * (columns - 1)
    shape.data_size = shape.num_vertices*24 + shape.num_triangles*6
    shape.reset_field('vertex_data')
    shape.reset_field('triangles')
    for i in range(segments):
        angle = math.tau*i/segments
        cs, sn = math.cos(angle), math.sin(angle)
        variation = 1 + .014*math.sin(3*angle+.6) + .008*math.sin(5*angle)
        light = .70 + .30*math.cos(angle-1)
        for j,(radius,height,brightness) in enumerate(profile):
            v=shape.vertex_data[i*columns+j]
            v.vertex.x, v.vertex.y, v.vertex.z = radius*cs*variation, radius*sn*variation, height
            v.normal.x, v.normal.y, v.normal.z = 0, 0, 1
            v.tangent.x, v.tangent.y, v.tangent.z = 1, 0, 0
            v.bitangent_x,v.bitangent_y,v.bitangent_z = 0,1,0
            # A bright, opaque texel from the visible petal's material. The blue-green
            # vertex reflectance below compensates for that texel's pale pink bias.
            v.uv.u, v.uv.v = .53,.80
            v.vertex_colors.r,v.vertex_colors.g,v.vertex_colors.b = [round(c*brightness*light) for c in (177,254,248)]
            v.vertex_colors.a = 255
            if j<columns-1:
                a=i*columns+j;b=((i+1)%segments)*columns+j
                for off,ids in enumerate(((a,a+1,b+1),(a,b+1,b))):
                    tri=shape.triangles[2*(i*(columns-1)+j)+off]
                    tri.v_1,tri.v_2,tri.v_3=ids
    shape.bounding_sphere.radius = 1.10
    return shape
