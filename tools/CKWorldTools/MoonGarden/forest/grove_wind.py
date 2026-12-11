"""Export root-weighted variants of the northern garden undergrowth using Blender/PyNifly."""
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
MESHES = PROJECT / 'stage/Data/Meshes'
sys.path.insert(0, str(HERE))
from forest_layout import UNITS, STEP, ground
from wind_layout import NORTH
from flowers import SPECIES

# Vertex elevations must follow the actual terrain triangles on the steeper banks.
HEIGHTS = np.array([[ground(-64 + i*STEP, -64 + j*STEP) for i in range(145)] for j in range(145)])


def terrain(x, y):
    u, v = (x + 64)/STEP, (y + 64)/STEP
    i, j = np.clip(np.floor(u).astype(int), 0, 143), np.clip(np.floor(v).astype(int), 0, 143)
    a, b = np.clip(u-i, 0, 1), np.clip(v-j, 0, 1)
    sw, ne = HEIGHTS[j, i], HEIGHTS[j+1, i+1]
    return np.where(b <= a, (1-a)*sw + (a-b)*HEIGHTS[j,i+1] + b*ne,
                    (1-b)*sw + (b-a)*HEIGHTS[j+1,i] + a*ne)


def paint(lib, row, source_file=None):
    src = source_file or MESHES / row['sourceMesh']
    dst = MESHES / row['mesh']
    dst.parent.mkdir(parents=True, exist_ok=True)
    mesh = lib.NifFile(str(src))
    mesh.filepath = str(dst)
    bone = 'WindGrass01' if row['role']=='grass' else 'WindFlower01'
    ident = lib.TransformBuf()
    ident.set_identity()
    shape_info = []
    bounds = np.array(row['sourceBounds'])
    for shape in mesh.shapes:
        xyz = np.asarray(shape.verts)
        if not np.allclose(shape.transform.translation, 0) or not np.isclose(shape.transform.scale, 1):
            raise ValueError(f'Unexpected shape origin in {src}: {shape.name}')
        if 'origin' in row:
            world = xyz + row['origin']
            h = world[:,2] - UNITS*terrain(world[:,0]/UNITS, world[:,1]/UNITS)
            # Low lawn tips barely stir. Long blades bend farther than the short blades.
            weight = np.clip((h-1.6)/26, 0, 1)**1.4
            weight *= np.clip((world[:,1]-NORTH)/40, 0, 1)
        else:
            # Basal leaves and stem collars remain seated even on sloping terrain.
            weight = np.clip((xyz[:,2]-1)/max(4., bounds[5]-1), 0, 1)**1.4
            weight *= np.clip(bounds[5]/24, .24, 1)
        if not np.any(weight>0):
            continue
        shape.skin()
        for name in ('GroveRoot', bone):
            shape.add_bone(name)
        for name, values in [('GroveRoot', 1-weight), (bone, weight)]:
            shape.set_skin_to_bone_xform(name, ident)
            idx = np.flatnonzero(values > 0)
            shape.setShapeWeights(name, list(zip(idx.tolist(), values[idx].tolist())))
        shape.shader.properties.Shader_Flags_1 |= int(lib.ShaderFlags1FO4.SKINNED)
        shape.save_shader_attributes()
        shape_info.append((shape.name,len(xyz),len(shape.tris),float(weight.max())))
    if not shape_info:
        return False
    mesh.save()
    decoded = lib.NifFile(str(dst))
    shapes = {s.name:s for s in decoded.shapes}
    for name, count, tris, peak in shape_info:
        s = shapes[name]
        assert len(s.verts)==count and len(s.tris)==tris and s.shader.properties.Shader_Flags_1 & 2
        weights = s.bone_weights
        assert set(weights)=={'GroveRoot',bone} and abs(max(v for _,v in weights[bone])-peak)<.002
        sums = np.zeros(count)
        for pairs in weights.values():
            idx, val = zip(*pairs)
            sums[list(idx)] += val
        assert np.allclose(sums, 1, atol=.001), (dst, name)
    row['weightedShapes'] = len(shape_info)
    return True


def build():
    sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
    from texture_workshop.nif_export import _library
    lib = _library()
    rows = []
    read = lambda path:json.loads((PROJECT/path).read_bytes())
    def add(source, local, name, mesh, bounds, role, origin=None, source_file=None):
        if origin is not None and origin[1]+bounds[4] <= NORTH:
            return
        expanded = [int(q+d) for q,d in zip(bounds, (-8,-8,-2,8,8,2))]
        row = dict(source=source, local=local, id=name, sourceMesh=mesh,
                   mesh=f'MoonGarden\\Wind\\{name}.nif', bounds=expanded, sourceBounds=bounds, role=role)
        if origin is not None:
            row['origin'] = origin
        if source_file:
            row['master'] = True
        if paint(lib, row, source_file):
            rows.append(row)
    for m in read('forest/placements.json'):
        source = m['local']
        if m['id'] in ('Moonbell','StarRosette'):
            add(source, 0x7202+source-0x3223, m['id'], m['mesh'], m['bounds'], 'flower')
        elif m['id'].startswith('WoodGrass'):
            add(source, 0x7250+source-0x3280, m['id'], m['mesh'], m['bounds'], 'grass', m['refs'][0]['pos'])
    for i,m in enumerate(read('landscape/understory-layout.json')):
        add(0xD00+i, 0x7290+i, m['id'], m['mesh'], m['bounds'], 'grass', m['pos'])
    woodland = read('flora/woodland/manifest.json')
    meadow = read('flora/meadow/export-report.json')
    for i,(species,*_) in enumerate(SPECIES):
        for offset, name in [(0,species),(32,species+'B')]:
            if name in woodland:
                bounds = np.array(woodland[name]['bounds'])
            elif name in meadow:
                bounds = np.array(meadow[name]['bounds_metres'])*UNITS
            else:
                continue
            box = np.r_[np.floor(bounds[0]),np.ceil(bounds[1])].astype(int).tolist()
            add(0x1000+i+offset, 0x7210+i+offset, name, f'MoonGarden\\Flora\\{name}.nif', box, 'flower')
    game = PROJECT.parents[2]
    sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
    from ba2_assets import read_asset
    with tempfile.TemporaryDirectory() as tmp:
        for i,(base,rel) in enumerate([(0x1aae16,'Grass/PreWarGrassClump01'),(0x1aae17,'Grass/PreWarGrassClump02'),
                                       (0x133872,'Plants/TreeFern01'),(0x133875,'Plants/TreeFern02')]):
            mesh = 'Landscape/'+rel+'.nif'
            name = Path(mesh).stem
            src = Path(tmp)/(name+'.nif')
            src.write_bytes(read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/'+mesh.lower()))
            native = lib.NifFile(str(src))
            xyz = np.concatenate([s.verts for s in native.shapes])
            box = np.r_[np.floor(xyz.min(axis=0)),np.ceil(xyz.max(axis=0))].astype(int).tolist()
            add(base,0x72c0+i,name,mesh,box,'grass',source_file=src)
    assert len({r['local'] for r in rows})==len(rows)
    (HERE/'wind-models.json').write_text(json.dumps(rows,indent=2))
    print('Verified', len(rows), 'wind meshes', flush=True)


if __name__=='__main__':
    build()
