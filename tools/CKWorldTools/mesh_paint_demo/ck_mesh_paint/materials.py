"""Paint channels and source-material preservation on owned material copies."""
import bpy


def source_shader(material):
    if not material:
        return None
    if not material.use_nodes:
        if material.metallic or material.diffuse_color[3] < 1:
            raise ValueError('Source must be opaque and nonmetallic: ' + material.name)
        return None
    outputs = [n for n in material.node_tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output]
    if len(outputs) != 1 or not outputs[0].inputs['Surface'].is_linked:
        raise ValueError('Source material needs one connected Material Output: ' + material.name)
    output = outputs[0]
    shader = output.inputs['Surface'].links[0].from_node
    if shader.type != 'BSDF_PRINCIPLED':
        raise ValueError('Source must use an opaque Principled BSDF directly at Material Output: ' + material.name)
    if any(node.type == 'GROUP' for node in material.node_tree.nodes):
        raise ValueError('Bake source node groups to images first: ' + material.name)
    expected = {'Weight': 1, 'Metallic': 0, 'Alpha': 1, 'Transmission Weight': 0, 'Coat Weight': 0,
                'Sheen Weight': 0, 'Subsurface Weight': 0, 'Anisotropic IOR Level': 0,
                'Diffuse Roughness': 0, 'Thin Film Thickness': 0}
    for name, value in expected.items():
        socket = shader.inputs.get(name)
        if socket and (socket.is_linked or abs(socket.default_value - value) > 1e-6):
            raise ValueError('Source material uses unsupported ' + name + ': ' + material.name)
    tint = shader.inputs.get('Specular Tint')
    if tint and (tint.is_linked or any(abs(value - 1) > 1e-6 for value in tint.default_value[:3])):
        raise ValueError('Source needs neutral specular tint: ' + material.name)
    emission = shader.inputs['Emission Color']
    strength = shader.inputs['Emission Strength']
    if (strength.is_linked or strength.default_value != 0) and (emission.is_linked or any(emission.default_value[:3])):
        raise ValueError('Emissive source materials need a separate export: ' + material.name)
    for name in ('IOR', 'Specular IOR Level'):
        if shader.inputs[name].is_linked:
            raise ValueError('Source needs constant ' + name + ': ' + material.name)
    if output.inputs['Volume'].is_linked or output.inputs['Displacement'].is_linked:
        raise ValueError('Bake source volume/displacement separately: ' + material.name)
    return shader


def pin_uvs(material, uv_name):
    """Keep source sampling independent of the new export atlas UV."""
    nodes, links = material.node_tree.nodes, material.node_tree.links
    uv = nodes.new('ShaderNodeUVMap')
    uv.uv_map = uv_name
    for node in list(nodes):
        if node.type == 'TEX_IMAGE' and not node.inputs['Vector'].is_linked:
            links.new(uv.outputs[0], node.inputs['Vector'])
        if node.type == 'TEX_COORD':
            for link in list(node.outputs['UV'].links):
                links.new(uv.outputs[0], link.to_socket)
        if node.type == 'NORMAL_MAP' and not node.uv_map:
            node.uv_map = uv_name


def build_materials(obj):
    cfg = obj.ckmp
    bases = [item.material for item in cfg.base_materials] or [None]
    # Validate before replacing any of the object's materials.
    for base in bases:
        source_shader(base)
    for layer in cfg.layers:
        if layer.normal_image and layer.mapping != 'UV':
            raise ValueError('Normal textures need UV mapping; use Height for box-projected layers')
        if layer.mapping == 'UV' and not cfg.source_uv:
            raise ValueError('UV-mapped layers need a source UV map')
        for image in (layer.roughness_image, layer.height_image, layer.normal_image):
            if image and image.colorspace_settings.name != 'Non-Color':
                raise ValueError('Set data texture to Non-Color in Blender: ' + image.name)
    made = []
    try:
        for slot, base in enumerate(bases):
            material = base.copy() if base else bpy.data.materials.new(obj.name + ' Paint')
            made.append(material)
            material.name = obj.name + ' Paint ' + str(slot)
            material['ckmp_owner'] = obj.name
            material.use_nodes = True
            original = source_shader(material) if base and base.use_nodes else None
            nodes, links = material.node_tree.nodes, material.node_tree.links
            if not original:
                nodes.clear()
            else:
                pin_uvs(material, cfg.source_uv)
                # Reserve generated names even if the source was previously painted.
                for node in nodes:
                    if node.name.startswith('CKMP_'):
                        node.name = 'Source ' + node.name

            def new(kind, name=None):
                node = nodes.new(kind)
                if name:
                    node.name = name
                return node

            def feed(value, socket):
                if isinstance(value, bpy.types.NodeSocket):
                    links.new(value, socket)
                else:
                    socket.default_value = value

            def scalar(op, a, b):
                node = new('ShaderNodeMath')
                node.operation = op
                feed(a, node.inputs[0]); feed(b, node.inputs[1])
                return node.outputs[0]

            def vector(op, a, b):
                node = new('ShaderNodeVectorMath')
                node.operation = op
                feed(a, node.inputs[0])
                feed(b, node.inputs['Scale'] if op == 'SCALE' else node.inputs[1])
                return node.outputs[0]

            def input_value(name):
                socket = original.inputs[name]
                return socket.links[0].from_socket if socket.is_linked else socket.default_value

            coords = new('ShaderNodeTexCoord')
            uv = new('ShaderNodeUVMap'); uv.uv_map = cfg.source_uv
            geometry = new('ShaderNodeNewGeometry')
            totals = {}
            for i, layer in enumerate(cfg.layers):
                weight = new('ShaderNodeAttribute'); weight.attribute_name = 'CKMP_' + str(i)
                weight = weight.outputs['Fac']
                if i == 0 and cfg.base_materials:
                    color = input_value('Base Color') if original else (base.diffuse_color if base else (.8, .8, .8, 1))
                    rough = input_value('Roughness') if original else (base.roughness if base else .5)
                    normal = input_value('Normal') if original and original.inputs['Normal'].is_linked else geometry.outputs['Normal']
                    ior = original.inputs['IOR'].default_value if original else 1.5
                    level = original.inputs['Specular IOR Level'].default_value if original else .5
                    spec = ((ior - 1) / (ior + 1)) ** 2 * 2 * level
                else:
                    stretch = (1, 7, 1) if layer.kind == 'GRASS' and not layer.image else (1, 1, 1)
                    mapped = vector('MULTIPLY', uv.outputs[0] if layer.mapping == 'UV' else coords.outputs['Object'],
                                    tuple(v * layer.scale for v in stretch))
                    def texture(image):
                        node = new('ShaderNodeTexImage'); node.image = image
                        if layer.mapping == 'BOX':
                            node.projection = 'BOX'; node.projection_blend = .2
                        links.new(mapped, node.inputs['Vector'])
                        return node.outputs['Color']
                    noise = new('ShaderNodeTexNoise')
                    links.new(mapped, noise.inputs['Vector'])
                    noise.inputs['Scale'].default_value = 9 if layer.kind == 'ROCK' else 22
                    noise.inputs['Detail'].default_value = 3
                    if layer.image:
                        color = vector('MULTIPLY', texture(layer.image), layer.color[:3])
                    else:
                        ramp = new('ShaderNodeValToRGB')
                        ramp.color_ramp.elements[0].position = .24
                        ramp.color_ramp.elements[1].position = .78
                        ramp.color_ramp.elements[0].color = tuple(v * .45 for v in layer.color[:3]) + (1,)
                        ramp.color_ramp.elements[1].color = tuple(min(1, v * 1.5) for v in layer.color[:3]) + (1,)
                        links.new(noise.outputs['Fac'], ramp.inputs[0]); color = ramp.outputs['Color']
                    rough = scalar('MULTIPLY', texture(layer.roughness_image), layer.roughness) if layer.roughness_image else layer.roughness
                    spec = layer.specular
                    normal = geometry.outputs['Normal']
                    if layer.normal_image:
                        normal_map = new('ShaderNodeNormalMap'); normal_map.uv_map = cfg.source_uv
                        normal_color = texture(layer.normal_image)
                        if layer.normal_directx:
                            separate = new('ShaderNodeSeparateXYZ')
                            links.new(normal_color, separate.inputs[0])
                            combine = new('ShaderNodeCombineXYZ')
                            links.new(separate.outputs['X'], combine.inputs['X'])
                            links.new(scalar('SUBTRACT', 1, separate.outputs['Y']), combine.inputs['Y'])
                            links.new(separate.outputs['Z'], combine.inputs['Z'])
                            normal_color = combine.outputs[0]
                        links.new(normal_color, normal_map.inputs['Color'])
                        normal_map.inputs['Strength'].default_value = layer.detail_strength
                        normal = normal_map.outputs[0]
                    elif layer.detail_strength:
                        bump = new('ShaderNodeBump')
                        bump.inputs['Strength'].default_value = layer.detail_strength
                        bump.inputs['Distance'].default_value = .018
                        links.new(texture(layer.height_image) if layer.height_image else noise.outputs['Fac'], bump.inputs['Height'])
                        normal = bump.outputs[0]
                for key, value in (('Color', color), ('Rough', rough), ('Spec', spec), ('Normal', normal)):
                    # VectorMath has a 3-component input; color defaults carry alpha.
                    if key == 'Color' and not isinstance(value, bpy.types.NodeSocket):
                        value = tuple(value)[:3]
                    weighted = vector('SCALE', value, weight) if key in ('Color', 'Normal') else scalar('MULTIPLY', value, weight)
                    if key in totals:
                        weighted = vector('ADD', totals[key], weighted) if key in ('Color', 'Normal') else scalar('ADD', totals[key], weighted)
                    totals[key] = weighted
            normalized = new('ShaderNodeVectorMath'); normalized.operation = 'NORMALIZE'
            links.new(totals['Normal'], normalized.inputs[0])
            shader = new('ShaderNodeBsdfPrincipled', 'CKMP_Shader')
            links.new(totals['Color'], shader.inputs['Base Color'])
            links.new(totals['Rough'], shader.inputs['Roughness'])
            links.new(normalized.outputs[0], shader.inputs['Normal'])
            links.new(scalar('DIVIDE', totals['Spec'], .08), shader.inputs['Specular IOR Level'])
            for key in ('Color', 'Rough', 'Spec'):
                route = new('NodeReroute', 'CKMP_' + key); links.new(totals[key], route.inputs[0])
            for node in list(nodes):
                if node.type == 'OUTPUT_MATERIAL':
                    nodes.remove(node)
            output = new('ShaderNodeOutputMaterial', 'CKMP_Output')
            links.new(shader.outputs[0], output.inputs['Surface'])
    except Exception:
        for material in made:
            bpy.data.materials.remove(material)
        raise
    old = list(obj.data.materials)
    indices = [polygon.material_index for polygon in obj.data.polygons]
    obj.data.materials.clear()
    for material in made:
        obj.data.materials.append(material)
    for polygon, index in zip(obj.data.polygons, indices):
        polygon.material_index = min(index, len(made) - 1)
    for material in old:
        if material and material.users == 0 and material.get('ckmp_owner'):
            bpy.data.materials.remove(material)
    return made[0]
