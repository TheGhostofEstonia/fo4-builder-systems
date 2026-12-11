"""Per-object diffuse, normal, specular and glow controls.

Values live on each object (Object.tw_map_controls), so one shared material can be
adjusted differently per object. A shared node group reads them with Object Attribute
nodes and sits directly in front of every Principled BSDF the object's materials use,
painted-layer groups included. A switched-off channel passes its input through exactly,
so viewport, Cycles bakes and Fallout export (_d, _n, _s, _g) all see the same values.
See MAP_CONTROLS.md for what each colour value does.
"""
import bpy
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty, PointerProperty, StringProperty

NEUTRAL = 128 / 255          # data controls: 128 leaves the value unchanged
VERSION = 1                  # bump to rebuild the node groups in existing files
LOGIC, PROVIDER, LEVEL = 'TW Map Controls', 'TW Object Map Controls', 'TW Map Level'
CONTROL_PREFIX = 'TW Control · '
# Principled input -> logic socket. Every one passes through the controls node.
SOURCES = (('Base Color', 'Base Color'), ('Normal', 'Normal'), ('Specular IOR Level', 'Specular'),
           ('Roughness', 'Roughness'), ('Emission Color', 'Emission Color'), ('Emission Strength', 'Emission Strength'))
# Property -> logic socket, kind.
CONTROLS = (('diffuse_enabled', 'Diffuse on', 'BOOL'), ('diffuse_tint', 'Diffuse tint', 'COLOR'),
            ('normal_enabled', 'Normal on', 'BOOL'), ('normal_scale', 'Normal scale', 'COLOR'),
            ('specular_enabled', 'Specular on', 'BOOL'), ('specular_control', 'Specular control', 'COLOR'),
            ('glow_enabled', 'Glow on', 'BOOL'), ('glow_color', 'Glow colour', 'COLOR'),
            ('glow_strength', 'Glow strength', 'FLOAT'), ('glow_replace', 'Glow replace', 'BOOL'))
TOGGLES = ('diffuse_enabled', 'normal_enabled', 'specular_enabled', 'glow_enabled')
DEFAULTS = {'diffuse_enabled': False, 'diffuse_tint': (1.0, 1.0, 1.0), 'normal_enabled': False,
            'normal_scale': (NEUTRAL,) * 3, 'specular_enabled': False, 'specular_control': (NEUTRAL,) * 3,
            'glow_enabled': False, 'glow_color': (0.0, 0.0, 0.0), 'glow_strength': 1.0, 'glow_replace': False}
_quiet = False               # suppresses update callbacks during programmatic copies


def srgb_to_linear(c):
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def hex_color(text):
    """'#RRGGBB' as shown in Blender's Hex field -> linear RGB for COLOR properties."""
    text = text.lstrip('#')
    return tuple(srgb_to_linear(int(text[i:i + 2], 16) / 255) for i in (0, 2, 4))


def data_color(r, g, b=128):
    """0-255 values for COLOR_GAMMA (data) properties, stored exactly as shown."""
    return (r / 255, g / 255, b / 255)


# --- values -------------------------------------------------------------------------------

def _changed(self, context):
    if _quiet:
        return
    owner = self.id_data
    if isinstance(owner, bpy.types.Object):
        if enabled(owner):
            ensure_object(owner)
        owner.update_tag()
    elif isinstance(owner, bpy.types.Material):
        sync_swatch(owner)


class TW_MapControls(bpy.types.PropertyGroup):
    diffuse_enabled: BoolProperty(name='Diffuse', description='Tint the diffuse colour (_d map)', update=_changed)
    diffuse_tint: FloatVectorProperty(name='Tint', subtype='COLOR', size=3, min=0, soft_max=1, max=4, default=DEFAULTS['diffuse_tint'],
                                      description='Multiplies the diffuse colour. White leaves it unchanged', update=_changed)
    normal_enabled: BoolProperty(name='Normal', description='Scale the normal-map bumps (_n map)', update=_changed)
    normal_scale: FloatVectorProperty(name='Bump scale', subtype='COLOR_GAMMA', size=3, min=0, max=1,
                                      default=DEFAULTS['normal_scale'], update=_changed,
                                      description='Red scales horizontal (X) bumps, green vertical (Y). 128 unchanged, 0 flat, 255 about double. Blue is ignored')
    specular_enabled: BoolProperty(name='Specular', description='Adjust specular and smoothness (_s map)', update=_changed)
    specular_control: FloatVectorProperty(name='Spec / smooth', subtype='COLOR_GAMMA', size=3, min=0, max=1,
                                          default=DEFAULTS['specular_control'], update=_changed,
                                          description='Red: specular, green: smoothness. 0 forces off, 128 unchanged, 255 forces full. Blue is ignored')
    glow_enabled: BoolProperty(name='Glow', description='Add or replace glow (_g map)', update=_changed)
    glow_color: FloatVectorProperty(name='Glow colour', subtype='COLOR', size=3, min=0, soft_max=1, max=100, default=DEFAULTS['glow_color'],
                                    description='Colour of the added glow. Black adds none', update=_changed)
    glow_strength: FloatProperty(name='Glow strength', min=0, soft_max=10, max=1000, default=DEFAULTS['glow_strength'], update=_changed,
                                 description='Multiplies the added glow colour')
    glow_replace: BoolProperty(name='Replace existing glow', update=_changed,
                               description='Discard glow already in the material instead of adding to it')


def enabled(obj):
    c = getattr(obj, 'tw_map_controls', None)
    return bool(c) and any(getattr(c, k) for k in TOGGLES)


def values(owner):
    c = owner.tw_map_controls
    return {prop: (tuple(getattr(c, prop)) if kind == 'COLOR' else getattr(c, prop)) for prop, _, kind in CONTROLS}


def assign(owner, data):
    """Write values without firing one update per property; the caller refreshes."""
    global _quiet
    _quiet = True
    try:
        for prop, value in data.items():
            setattr(owner.tw_map_controls, prop, value)
    finally:
        _quiet = False


def copy(source, target):
    assign(target, values(source))


def reset(obj):
    assign(obj, DEFAULTS)


# --- node groups ---------------------------------------------------------------------------

class _Builder:
    def __init__(self, tree):
        self.tree, self.x = tree, 0

    def node(self, kind, **attrs):
        n = self.tree.nodes.new(kind)
        for key, value in attrs.items():
            setattr(n, key, value)
        n.location = (self.x, 0)
        self.x += 180
        return n

    def feed(self, socket, value):
        if hasattr(value, 'node'):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, op, a, b=0.0):
        n = self.node('ShaderNodeMath', operation=op)
        self.feed(n.inputs[0], a); self.feed(n.inputs[1], b)
        return n.outputs[0]

    def vec(self, op, a, b=None, scale=None):
        n = self.node('ShaderNodeVectorMath', operation=op)
        self.feed(n.inputs[0], a)
        if b is not None:
            self.feed(n.inputs[1], b)
        if scale is not None:
            self.feed(n.inputs['Scale'], scale)
        return n.outputs['Value' if op in {'DOT_PRODUCT', 'LENGTH'} else 'Vector']

    def mix(self, kind, factor, a, b, blend='MIX'):
        n = self.node('ShaderNodeMix', data_type=kind, blend_type=blend, clamp_result=False)
        suffix = {'FLOAT': 'Float', 'VECTOR': 'Vector', 'RGBA': 'Color'}[kind]
        sockets = {s.identifier: s for s in n.inputs}
        self.feed(sockets['Factor_Float'], factor)
        self.feed(sockets['A_' + suffix], a); self.feed(sockets['B_' + suffix], b)
        return next(s for s in n.outputs if s.identifier == 'Result_' + suffix)

    def level(self, value, control):
        n = self.node('ShaderNodeGroup'); n.node_tree = level_group()
        self.feed(n.inputs['Value'], value); self.feed(n.inputs['Control'], control)
        return n.outputs['Value']


def _group(name):
    """Return (group, needs_build). Existing groups are rebuilt in place to keep their users."""
    group = bpy.data.node_groups.get(name)
    if group and group.get('tw_version') == VERSION and group.library is None:
        return group, False
    if group is None or group.library is not None:
        group = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    group.nodes.clear(); group.interface.clear()
    group['tw_version'] = VERSION
    return group, True


def _socket(group, name, in_out, kind, default=None, **extra):
    item = group.interface.new_socket(name=name, in_out=in_out, socket_type='NodeSocket' + kind)
    if default is not None:
        item.default_value = default
    for key, value in extra.items():
        setattr(item, key, value)
    return item


def level_group():
    """0 -> 0, 128 -> unchanged, 255 -> 1, linear in between; exact identity at 128."""
    group, build = _group(LEVEL)
    if not build:
        return group
    _socket(group, 'Value', 'INPUT', 'Float', .5)
    _socket(group, 'Control', 'INPUT', 'Float', NEUTRAL)
    _socket(group, 'Value', 'OUTPUT', 'Float')
    b = _Builder(group)
    gi, go = b.node('NodeGroupInput'), b.node('NodeGroupOutput')
    v, c = gi.outputs['Value'], gi.outputs['Control']
    low = b.math('MULTIPLY', v, b.math('MINIMUM', b.math('DIVIDE', c, NEUTRAL), 1.0))
    raise_by = b.math('MAXIMUM', b.math('DIVIDE', b.math('SUBTRACT', c, NEUTRAL), 1 - NEUTRAL), 0.0)
    out = b.math('ADD', low, b.math('MULTIPLY', b.math('SUBTRACT', 1.0, low), raise_by))
    group.links.new(out, go.inputs['Value'])
    return group


def logic_group():
    group, build = _group(LOGIC)
    if not build:
        return group
    level_group()
    for name, kind, default in (('Base Color', 'Color', (.8, .8, .8, 1)), ('Normal', 'Vector', None),
                                ('Specular', 'Float', .5), ('Roughness', 'Float', .5),
                                ('Emission Color', 'Color', (1, 1, 1, 1)), ('Emission Strength', 'Float', 0.0)):
        _socket(group, name, 'INPUT', kind, default, **({'hide_value': True} if name == 'Normal' else {}))
    for prop, name, kind in CONTROLS:
        default = {'Diffuse tint': (1, 1, 1, 1), 'Glow colour': (0, 0, 0, 1), 'Glow strength': 1.0}.get(
            name, (NEUTRAL, NEUTRAL, NEUTRAL, 1) if kind == 'COLOR' else 0.0)
        _socket(group, name, 'INPUT', 'Color' if kind == 'COLOR' else 'Float', default)
    for name, kind in (('Base Color', 'Color'), ('Normal', 'Vector'), ('Specular', 'Float'), ('Roughness', 'Float'),
                       ('Emission Color', 'Color'), ('Emission Strength', 'Float'), ('Metal specular control', 'Float')):
        _socket(group, name, 'OUTPUT', kind)
    b = _Builder(group)
    gi, go = b.node('NodeGroupInput'), b.node('NodeGroupOutput')
    I, O = gi.outputs, go.inputs
    link = group.links.new

    # Diffuse: multiply by the tint.
    link(b.mix('RGBA', I['Diffuse on'], I['Base Color'], I['Diffuse tint'], 'MULTIPLY'), O['Base Color'])

    # Normal: an unlinked Principled normal means the shading normal.
    shading = b.node('ShaderNodeNewGeometry').outputs['Normal']
    given = b.math('GREATER_THAN', b.vec('LENGTH', I['Normal']), .5)
    normal = b.mix('VECTOR', given, shading, I['Normal'])
    tangent = b.node('ShaderNodeTangent', direction_type='UV_MAP').outputs['Tangent']
    tangent = b.vec('NORMALIZE', b.vec('SUBTRACT', tangent, b.vec('SCALE', shading, scale=b.vec('DOT_PRODUCT', tangent, shading))))
    bitangent = b.vec('CROSS_PRODUCT', shading, tangent)
    scale = b.node('ShaderNodeSeparateColor'); link(I['Normal scale'], scale.inputs[0])
    x = b.math('MULTIPLY', b.vec('DOT_PRODUCT', normal, tangent), b.math('DIVIDE', scale.outputs['Red'], NEUTRAL))
    y = b.math('MULTIPLY', b.vec('DOT_PRODUCT', normal, bitangent), b.math('DIVIDE', scale.outputs['Green'], NEUTRAL))
    z = b.vec('DOT_PRODUCT', normal, shading)
    scaled = b.vec('ADD', b.vec('ADD', b.vec('SCALE', tangent, scale=x), b.vec('SCALE', bitangent, scale=y)),
                   b.vec('SCALE', shading, scale=z))
    link(b.mix('VECTOR', I['Normal on'], normal, b.vec('NORMALIZE', scaled)), O['Normal'])

    # Specular (_s red) and smoothness (_s green = 1 - roughness).
    spec = b.node('ShaderNodeSeparateColor'); link(I['Specular control'], spec.inputs[0])
    link(b.mix('FLOAT', I['Specular on'], I['Specular'], b.level(I['Specular'], spec.outputs['Red'])), O['Specular'])
    smooth = b.level(b.math('SUBTRACT', 1.0, I['Roughness']), spec.outputs['Green'])
    link(b.mix('FLOAT', I['Specular on'], I['Roughness'], b.math('SUBTRACT', 1.0, smooth)), O['Roughness'])
    link(b.mix('FLOAT', I['Specular on'], NEUTRAL, spec.outputs['Red']), O['Metal specular control'])

    # Glow: existing emission (colour x strength), optionally discarded, plus the added colour.
    existing = b.vec('SCALE', I['Emission Color'], scale=I['Emission Strength'])
    kept = b.vec('SCALE', existing, scale=b.math('SUBTRACT', 1.0, I['Glow replace']))
    total = b.vec('ADD', kept, b.vec('SCALE', I['Glow colour'], scale=I['Glow strength']))
    link(b.mix('RGBA', I['Glow on'], I['Emission Color'], total), O['Emission Color'])
    link(b.mix('FLOAT', I['Glow on'], I['Emission Strength'], 1.0), O['Emission Strength'])
    return group


def provider_group():
    group, build = _group(PROVIDER)
    if not build:
        return group
    b = _Builder(group)
    go = b.node('NodeGroupOutput')
    for prop, name, kind in CONTROLS:
        _socket(group, name, 'OUTPUT', 'Color' if kind == 'COLOR' else 'Float')
        attribute = b.node('ShaderNodeAttribute', attribute_type='OBJECT', attribute_name='tw_map_controls.' + prop)
        group.links.new(attribute.outputs['Color' if kind == 'COLOR' else 'Fac'], go.inputs[name])
    return group


# --- material wiring -----------------------------------------------------------------------

def _trees(tree, seen=None):
    """The tree and every editable node group nested in it, excluding TW's own groups."""
    seen = set() if seen is None else seen
    if tree is None or tree.as_pointer() in seen or tree.library is not None:
        return
    seen.add(tree.as_pointer())
    yield tree
    for node in tree.nodes:
        if node.type == 'GROUP' and node.node_tree and not node.get('tw_map_controls'):
            yield from _trees(node.node_tree, seen)


def _shaders(material):
    if not material or not material.use_nodes or material.get('tw_control_material'):
        return []
    return [(tree, n) for tree in _trees(material.node_tree) for n in tree.nodes if n.type == 'BSDF_PRINCIPLED']


class _Index:
    """One pass over a tree: first link into each input socket, controls node per shader.
    (Socket.links scans every link of the tree on each access.)"""
    def __init__(self, tree):
        self.incoming = {}
        for link in tree.links:
            self.incoming.setdefault(link.to_socket.as_pointer(), link)
        self.logic = {}
        for node in tree.nodes:
            if node.get('tw_map_controls') == 'logic':
                self.logic.setdefault(node.get('tw_for'), node)

    def wired(self, shader):
        logic = self.logic.get(shader.name)
        if logic is None:
            return False
        for shader_input, socket in SOURCES:
            link = self.incoming.get(shader.inputs[shader_input].as_pointer())
            if link is None or link.from_node != logic or link.from_socket.name != socket:
                return False
        return True


def _give(tree, source, target):
    """Feed target from a socket, or from a value when the source was unlinked."""
    for link in list(target.links):
        tree.links.remove(link)
    if hasattr(source, 'node'):
        tree.links.new(source, target)
    elif source is not None:
        try:
            target.default_value = source
        except (TypeError, ValueError, AttributeError):
            pass


def _source(socket):
    if socket.is_linked:
        return socket.links[0].from_socket
    if socket.type == 'VECTOR' and socket.hide_value:
        return None  # an unlinked normal means "shading normal": keep it unlinked
    value = socket.default_value
    return tuple(value) if hasattr(value, '__len__') else value


def splice_out(tree, logic):
    """Remove one controls node, reconnecting what it fed to what fed it."""
    for _, name in SOURCES:
        source = _source(logic.inputs[name])
        for link in list(logic.outputs[name].links):
            _give(tree, source, link.to_socket)
    provider = next((l.from_node for s in logic.inputs for l in s.links if l.from_node.get('tw_map_controls') == 'provider'), None)
    tree.nodes.remove(logic)
    if provider and not any(l for s in provider.outputs for l in s.links):
        tree.nodes.remove(provider)


def ensure_shader(tree, shader, index=None):
    """Exactly one controls node, directly in front of this Principled BSDF."""
    index = index or _Index(tree)
    if index.wired(shader):
        return False
    logic = index.logic.get(shader.name)
    if logic:
        splice_out(tree, logic)
    logic = tree.nodes.new('ShaderNodeGroup'); logic.node_tree = logic_group()
    logic['tw_map_controls'] = 'logic'; logic['tw_for'] = shader.name
    logic.label = 'Map controls'; logic.location = (shader.location.x - 260, shader.location.y)
    provider = tree.nodes.new('ShaderNodeGroup'); provider.node_tree = provider_group()
    provider['tw_map_controls'] = 'provider'; provider.label = 'Object map controls'
    provider.location = (shader.location.x - 480, shader.location.y - 260)
    for _, name, _ in CONTROLS:
        tree.links.new(provider.outputs[name], logic.inputs[name])
    for shader_input, name in SOURCES:
        _give(tree, _source(shader.inputs[shader_input]), logic.inputs[name])
        _give(tree, logic.outputs[name], shader.inputs[shader_input])
    return True


def ensure_material(material):
    """Returns (surfaces, newly wired). Indexes each tree once; rebuilds it only after a change."""
    shaders = _shaders(material); changed = 0; indexes = {}
    for tree, shader in shaders:
        key = tree.as_pointer()
        if key not in indexes:
            indexes[key] = _Index(tree)
        if ensure_shader(tree, shader, indexes[key]):
            changed += 1; indexes.pop(key)
    return len(shaders), changed


def ensure_object(obj):
    changed = 0
    for slot in obj.material_slots:
        changed += ensure_material(slot.material)[1]
    return changed


def remove_material(material):
    removed = 0
    if material and material.use_nodes:
        for tree in _trees(material.node_tree):
            for logic in [n for n in tree.nodes if n.get('tw_map_controls') == 'logic']:
                splice_out(tree, logic); removed += 1
    return removed


def status(obj):
    """(Principled surfaces, surfaces with controls directly in front)."""
    total = wired = 0; indexes = {}
    for slot in obj.material_slots:
        for tree, shader in _shaders(slot.material):
            index = indexes.get(tree.as_pointer()) or indexes.setdefault(tree.as_pointer(), _Index(tree))
            total += 1; wired += index.wired(shader)
    return total, wired


def metal_specular(tree, shader, specular):
    """Apply the specular control to the Metalness-to-reflectance bake as well."""
    links = shader.inputs['Specular IOR Level'].links
    if not links or links[0].from_node.get('tw_map_controls') != 'logic':
        return specular
    level = tree.nodes.new('ShaderNodeGroup'); level.node_tree = level_group()
    _give(tree, specular, level.inputs['Value'])
    tree.links.new(links[0].from_node.outputs['Metal specular control'], level.inputs['Control'])
    return level.outputs['Value']


# --- control materials ---------------------------------------------------------------------

def _preset(**changes):
    return {**DEFAULTS, **changes}


PRESETS = {
    'Neutral': _preset(),
    'Rusted': _preset(diffuse_enabled=True, diffuse_tint=hex_color('#C08060'), normal_enabled=True,
                      normal_scale=data_color(170, 170), specular_enabled=True, specular_control=data_color(60, 40)),
    'Wet': _preset(diffuse_enabled=True, diffuse_tint=hex_color('#A8A8A8'), specular_enabled=True,
                   specular_control=data_color(200, 230)),
    'Dusty matte': _preset(diffuse_enabled=True, diffuse_tint=hex_color('#E0D8C8'), normal_enabled=True,
                           normal_scale=data_color(100, 100), specular_enabled=True, specular_control=data_color(40, 30)),
    'Polished': _preset(specular_enabled=True, specular_control=data_color(230, 220)),
    'Scorched': _preset(diffuse_enabled=True, diffuse_tint=hex_color('#4A4038'), normal_enabled=True,
                        normal_scale=data_color(180, 180), specular_enabled=True, specular_control=data_color(30, 20)),
    'Flat': _preset(normal_enabled=True, normal_scale=data_color(0, 0, 0)),
    'Deep relief': _preset(normal_enabled=True, normal_scale=data_color(255, 255, 255)),
    'Red neon': _preset(glow_enabled=True, glow_color=hex_color('#FF2010'), glow_strength=4.0),
    'Warm lamp': _preset(glow_enabled=True, glow_color=hex_color('#FFB060'), glow_strength=2.0),
    'Terminal green': _preset(glow_enabled=True, glow_color=hex_color('#40FF60'), glow_strength=3.0),
    'No glow': _preset(glow_enabled=True, glow_replace=True),
}


def control_materials():
    return [m for m in bpy.data.materials if m.get('tw_control_material')]


def make_control_material(name, data):
    """A material that stores one set of control values and previews them on a neutral bumpy surface."""
    mat = bpy.data.materials.new(CONTROL_PREFIX + name)
    mat['tw_control_material'] = True; mat.use_fake_user = True; mat.use_nodes = True
    tree = mat.node_tree; tree.nodes.clear()
    output = tree.nodes.new('ShaderNodeOutputMaterial'); output.location = (600, 0)
    shader = tree.nodes.new('ShaderNodeBsdfPrincipled'); shader.location = (300, 0)
    logic = tree.nodes.new('ShaderNodeGroup'); logic.node_tree = logic_group(); logic.location = (0, 0)
    logic['tw_map_controls'] = 'swatch'; logic.label = 'Control values'
    noise = tree.nodes.new('ShaderNodeTexNoise'); noise.location = (-500, -200); noise.inputs['Scale'].default_value = 12
    bump = tree.nodes.new('ShaderNodeBump'); bump.location = (-250, -200); bump.inputs['Strength'].default_value = .4
    tree.links.new(noise.outputs['Fac'], bump.inputs['Height']); tree.links.new(bump.outputs['Normal'], logic.inputs['Normal'])
    logic.inputs['Base Color'].default_value = (.6, .6, .6, 1)
    for shader_input, socket in SOURCES:
        tree.links.new(logic.outputs[socket], shader.inputs[shader_input])
    tree.links.new(shader.outputs[0], output.inputs['Surface'])
    assign(mat, data); sync_swatch(mat)
    return mat


def sync_swatch(mat):
    logic = next((n for n in mat.node_tree.nodes if n.get('tw_map_controls') == 'swatch'), None) if mat.use_nodes else None
    if logic is None:
        return
    c = mat.tw_map_controls
    for prop, name, kind in CONTROLS:
        value = getattr(c, prop)
        logic.inputs[name].default_value = (*value, 1) if kind == 'COLOR' else float(value)
    display = (.6, .6, .6)
    if c.diffuse_enabled:
        display = tuple(.6 * t for t in c.diffuse_tint)
    if c.glow_enabled and max(c.glow_color) > 0:
        display = tuple(c.glow_color)
    mat.diffuse_color = (*display, 1)


def add_presets():
    existing = {m.name for m in bpy.data.materials}
    return [make_control_material(name, data) for name, data in PRESETS.items() if CONTROL_PREFIX + name not in existing]


def apply_material(mat, objects):
    data = values(mat)
    for obj in objects:
        assign(obj, data)
        if enabled(obj):
            ensure_object(obj)
        obj.update_tag()


# --- UI ------------------------------------------------------------------------------------

def _meshes(context):
    return [o for o in context.selected_objects if o.type == 'MESH'] or (
        [context.active_object] if context.active_object and context.active_object.type == 'MESH' else [])


class TW_OT_AddControlMaterials(bpy.types.Operator):
    bl_idname = 'tw.add_control_materials'; bl_label = 'Add preset control materials'
    bl_description = 'Create the built-in control materials (kept with a fake user). Existing ones are left unchanged'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        made = add_presets()
        if made and not context.scene.tw_control_material:
            context.scene.tw_control_material = made[0]
        self.report({'INFO'}, f'Added {len(made)} control materials.'); return {'FINISHED'}


class TW_OT_ApplyControlMaterial(bpy.types.Operator):
    bl_idname = 'tw.apply_control_material'; bl_label = 'Apply to selected'
    bl_description = "Copy the chosen control material's values onto the selected mesh objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        mat = context.scene.tw_control_material
        objects = _meshes(context)
        if not mat or not objects:
            self.report({'ERROR'}, 'Choose a control material and select mesh objects.'); return {'CANCELLED'}
        apply_material(mat, objects)
        self.report({'INFO'}, f'{mat.name} applied to {len(objects)} object(s).'); return {'FINISHED'}


class TW_OT_SaveControlMaterial(bpy.types.Operator):
    bl_idname = 'tw.save_control_material'; bl_label = 'Save as control material'
    bl_description = "Store the active object's map control values as a reusable control material"
    bl_options = {'REGISTER', 'UNDO'}
    name: StringProperty(name='Name', default='Custom')

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != 'MESH':
            self.report({'ERROR'}, 'Select a mesh object.'); return {'CANCELLED'}
        context.scene.tw_control_material = make_control_material(self.name.strip() or 'Custom', values(obj))
        return {'FINISHED'}


class TW_OT_RefreshMapControls(bpy.types.Operator):
    bl_idname = 'tw.refresh_map_controls'; bl_label = 'Refresh map controls'
    bl_description = 'Put the map controls directly in front of every Principled BSDF on the selected objects again'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        changed = sum(ensure_object(o) for o in _meshes(context))
        self.report({'INFO'}, f'Rewired {changed} surface(s).'); return {'FINISHED'}


class TW_OT_RemoveMapControls(bpy.types.Operator):
    bl_idname = 'tw.remove_map_controls'; bl_label = 'Remove map controls'
    bl_description = 'Reset the selected objects to neutral and remove the control nodes from their materials'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        objects = _meshes(context); removed = 0
        for obj in objects:
            reset(obj)
            for slot in obj.material_slots:
                removed += remove_material(slot.material)
            obj.update_tag()
        self.report({'INFO'}, f'Removed {removed} control node(s).'); return {'FINISHED'}


def draw_values(layout, c):
    for toggle, fields in (('diffuse_enabled', ('diffuse_tint',)), ('normal_enabled', ('normal_scale',)),
                           ('specular_enabled', ('specular_control',)),
                           ('glow_enabled', ('glow_color', 'glow_strength', 'glow_replace'))):
        box = layout.box(); box.prop(c, toggle)
        column = box.column(); column.active = getattr(c, toggle)
        for field in fields:
            column.prop(c, field)


class TW_PT_MapControls(bpy.types.Panel):
    bl_label = 'Map controls (diffuse / normal / specular / glow)'; bl_parent_id = 'TW_PT_main'
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'Texture Lab'; bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout; obj = context.active_object
        if not obj or obj.type != 'MESH':
            layout.label(text='Select a mesh object.'); return
        layout.label(text='Per object; exported into _d, _n, _s and _g.', icon='INFO')
        draw_values(layout, obj.tw_map_controls)
        total, wired = status(obj)
        if enabled(obj):
            if not total:
                layout.label(text='No Principled BSDF in these materials.', icon='ERROR')
            elif wired < total:
                row = layout.row(); row.alert = True
                row.label(text=f'Controls reach {wired} of {total} surfaces.')
                row.operator('tw.refresh_map_controls', text='', icon='FILE_REFRESH')
        row = layout.row(align=True)
        row.operator('tw.refresh_map_controls', icon='FILE_REFRESH', text='Refresh')
        row.operator('tw.remove_map_controls', icon='X', text='Remove')

        box = layout.box(); box.label(text='Control materials', icon='MATERIAL')
        box.prop(context.scene, 'tw_control_material', text='')
        row = box.row(align=True)
        row.operator('tw.apply_control_material', icon='CHECKMARK')
        row.operator('tw.save_control_material', icon='ADD', text='Save')
        box.operator('tw.add_control_materials', icon='PRESET')
        mat = context.scene.tw_control_material
        if mat:
            box.label(text='Edit ' + mat.name + ' (re-apply to update objects):')
            draw_values(box, mat.tw_map_controls)


CLASSES = (TW_MapControls, TW_OT_AddControlMaterials, TW_OT_ApplyControlMaterial, TW_OT_SaveControlMaterial,
           TW_OT_RefreshMapControls, TW_OT_RemoveMapControls, TW_PT_MapControls)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.tw_map_controls = PointerProperty(type=TW_MapControls)
    bpy.types.Material.tw_map_controls = PointerProperty(type=TW_MapControls)
    bpy.types.Scene.tw_control_material = PointerProperty(
        type=bpy.types.Material, name='Control material', poll=lambda self, mat: bool(mat.get('tw_control_material')))


def unregister():
    del bpy.types.Scene.tw_control_material
    del bpy.types.Material.tw_map_controls
    del bpy.types.Object.tw_map_controls
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
