"""Keep scalar layer masks live while reducing EEVEE vertex attributes."""
import hashlib
import json
import bpy

PACKS = 'tw_scalar_attribute_packs'


def ensure_modifier(obj, plan):
    key = plan['key']
    for modifier in obj.modifiers:
        if modifier.type == 'NODES' and modifier.node_group and modifier.node_group.get(PACKS) == key:
            if not modifier.show_viewport or not modifier.show_render:
                raise ValueError('Enable the Texture Workshop layer-mask modifier first.')
            return
    group = next((g for g in bpy.data.node_groups if g.get(PACKS) == key), None)
    if group is None:
        group = bpy.data.node_groups.new('TW | Packed layer masks ' + key, 'GeometryNodeTree')
        group[PACKS] = key
        group.interface.new_socket(name='Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
        group.interface.new_socket(name='Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
        nodes, links = group.nodes, group.links
        previous = nodes.new('NodeGroupInput').outputs['Geometry']
        for pack in plan['groups']:
            combine = nodes.new('FunctionNodeCombineColor'); combine.mode = 'RGB'
            for i, name in enumerate(pack['sources']):
                source = nodes.new('GeometryNodeInputNamedAttribute'); source.data_type = 'FLOAT'
                source.inputs['Name'].default_value = name
                links.new(source.outputs['Attribute'], combine.inputs[i])
            store = nodes.new('GeometryNodeStoreNamedAttribute')
            store.data_type = 'FLOAT_COLOR'; store.domain = pack['domain']
            store.inputs['Name'].default_value = pack['name']
            links.new(previous, store.inputs['Geometry'])
            links.new(combine.outputs['Color'], store.inputs['Value'])
            previous = store.outputs['Geometry']
        links.new(previous, nodes.new('NodeGroupOutput').inputs['Geometry'])
    modifier = obj.modifiers.new('TW | Packed layer masks', 'NODES')
    modifier.node_group = group


def prepare(obj, material):
    """Pack only float masks used through Fac; keep all original data editable.

    Geometry Nodes evaluates the original attributes on every mesh update, so
    painting the source masks never leaves a stale packed copy behind.
    """
    plans = json.loads(material.get(PACKS, '[]'))
    for plan in plans:
        ensure_modifier(obj, plan)
    candidates = {}
    for node in material.node_tree.nodes:
        if node.type != 'ATTRIBUTE' or node.attribute_type != 'GEOMETRY':
            continue
        attr = obj.data.attributes.get(node.attribute_name)
        if not attr or attr.data_type != 'FLOAT' or attr.domain not in {'POINT', 'CORNER'}:
            continue
        factor = node.outputs['Fac']
        if not factor.is_linked or any(s.is_linked for s in node.outputs if s != factor):
            continue
        candidates.setdefault((attr.domain, attr.name), []).append(node)
    # Leave room for UVs, object coordinates and the paint canvas in EEVEE.
    if len(candidates) < 12:
        return
    sources = sorted(candidates)
    key = hashlib.sha256(json.dumps(sources).encode()).hexdigest()[:12]
    groups = []
    for domain in ('POINT', 'CORNER'):
        names = [name for d, name in sources if d == domain]
        for start in range(0, len(names), 4):
            name = '.TW masks ' + key + ' ' + str(len(groups))
            if obj.data.attributes.get(name):
                raise ValueError('An existing mesh attribute conflicts with the paint preview: ' + name)
            groups.append({'name': name, 'domain': domain, 'sources': names[start:start+4]})
    plan = {'key': key, 'groups': groups}
    ensure_modifier(obj, plan)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    for pack in groups:
        attr = nodes.new('ShaderNodeAttribute'); attr.attribute_name = pack['name']
        attr.label = 'TW | Live packed layer masks'
        separate = nodes.new('ShaderNodeSeparateColor'); separate.mode = 'RGB'
        links.new(attr.outputs['Color'], separate.inputs['Color'])
        for i, name in enumerate(pack['sources']):
            socket = separate.outputs[i] if i < 3 else attr.outputs['Alpha']
            for old in candidates[(pack['domain'], name)]:
                for link in list(old.outputs['Fac'].links):
                    links.new(socket, link.to_socket)
    plans.append(plan)
    material[PACKS] = json.dumps(plans)
