"""Run pure tests with Python; run Blender checks with --blender-integration."""
from pathlib import Path
import json,math,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from terrain_geometry import partition_triangles,triangle_area,validate_recipe,paint_at

class PartitionTests(unittest.TestCase):
    def test_large_triangle_is_clipped_without_area_duplication(self):
        corners=[(-2,-2,0,0),(2,-2,0,1),(-2,2,0,0)]
        sections,report=partition_triangles([{'corners':corners,'material':2}],1)
        self.assertGreater(len(sections),1);self.assertAlmostEqual(report['source_area_m2'],8);self.assertAlmostEqual(report['partition_area_m2'],8)
        for (x,y),triangles in sections.items():
            for tri in triangles:
                self.assertEqual(tri['material'],2)
                for p in tri['corners']:
                    self.assertTrue(x-1e-8<=p[0]<=x+1+1e-8);self.assertTrue(y-1e-8<=p[1]<=y+1+1e-8)
                    self.assertAlmostEqual(p[3],(p[0]+2)/4)
    def test_boundary_plane_is_not_duplicated_into_both_tiles(self):
        sections,report=partition_triangles([{'corners':[(0,0,0),(0,1,0),(0,0,1)]}],1)
        self.assertEqual(set(sections),{(0,0)});self.assertAlmostEqual(report['partition_area_m2'],.5)
    def test_seam_intersections_agree(self):
        sections,_=partition_triangles([{'corners':[(-1,0,0,0),(1,0,2,1),(0,2,1,.5)]}],1)
        left={tuple(round(v,8) for v in p) for (x,y),tris in sections.items() if x==-1 for t in tris for p in t['corners'] if abs(p[0])<1e-8}
        right={tuple(round(v,8) for v in p) for (x,y),tris in sections.items() if x==0 for t in tris for p in t['corners'] if abs(p[0])<1e-8}
        self.assertEqual(left,right)
    def test_work_limits_fail_closed(self):
        tri={'corners':[(0,0,0),(100,0,0),(0,100,0)]}
        with self.assertRaisesRegex(ValueError,'too many'):partition_triangles([tri],1,max_sections=4)
        with self.assertRaisesRegex(ValueError,'triangle limit'):partition_triangles([tri,tri],100,triangle_limit=1)
    def test_paint_weights_are_normalized_at_shared_points(self):
        materials=[{'color':[.3,.2,.1,1]},{'color':[.1,.8,.1,1]}];mods=[{'kind':'paint','material':1,'center_m':[0,0,0],'radius_m':3,'strength':.8}]
        color,weights=paint_at((0,0,0),materials,mods);self.assertAlmostEqual(sum(weights),1);self.assertAlmostEqual(weights[1],.8)
        self.assertEqual(paint_at((4,0,0),materials,mods)[1],[1,0])
    def test_invalid_recipe_rejected(self):
        for bad in ({'id':'../bad'},{'id':'Good','units_per_meter':float('nan')},{'id':'Good','base':{'resolution':[9999,9999]}},{'id':'Good','modifiers':[{'kind':'boundary_blend','width_m':0}]}):
            with self.assertRaises(ValueError):validate_recipe(bad)

def blender_integration(output):
    import bpy,importlib
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    import blender_terrain
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    recipe={'version':1,'id':'GeometryTest','base':{'kind':'grid','size_m':[8,8],'resolution':[8,8],'thickness_m':6},'tile_size_m':4,'units_per_meter':70,'section_triangle_limit':50000,
        'materials':[{'name':'Soil','color':[.35,.3,.2,1],'bgsm':'Materials/Landscape/DirtCliffs/DirtCliffSoil01.bgsm'},{'name':'Grass','color':[.15,.4,.1,1],'bgsm':'Materials/Landscape/DirtCliffs/DirtCliffSoil01.bgsm'}],
        'modifiers':[{'kind':'volume','operation':'ADD','shape':'BOX','center_m':[0,0,.25],'size_m':[12,2,1.5]},
                     {'kind':'volume','operation':'SUBTRACT','shape':'BOX','center_m':[0,0,-3],'size_m':[2,12,2]},
                     {'kind':'paint','center_m':[0,0,0],'radius_m':6,'material':1}]}
    path=output/'recipe.json';path.write_text(json.dumps(recipe));manifest=blender_terrain.export(path,output/'build');assert manifest['sections']
    from io_scene_nifly.pyn.pynifly import NifFile
    from io_scene_nifly.pyn.bhk_autounpack import parse_bytes
    world_verts=[];world_faces=[];max_color_count=0
    for section in manifest['sections']:
        assert section['collision_validated'];assert section['triangles']<=50000
        with NifFile(section['file']) as nif:
            max_color_count=max(max_color_count,max(len(shape.colors) for shape in nif.shapes))
            nodes={n.id:n for n in list(nif.nodes.values())+list(nif.shapes)};collision=next(n.collision_object for n in nodes.values() if n.collision_object)
            for shape in parse_bytes(collision.physics_system.data):
                offset=len(world_verts);world_verts.extend(tuple(v[i]*69.99125+section['position'][i] for i in range(3)) for v in shape.verts)
                world_faces.extend(tuple(offset+i for i in face) for face in shape.faces)
    bvh=BVHTree.FromPolygons(world_verts,world_faces,all_triangles=True)
    assert bvh.ray_cast(Vector((0,-700,-210)),Vector((0,1,0)),1400)[0] is None,'Subtracted tunnel must remain open in decoded collision'
    assert bvh.ray_cast(Vector((175,-700,-210)),Vector((0,1,0)),1400)[0] is not None,'Terrain beside the tunnel must remain solid'
    assert bvh.ray_cast(Vector((350,0,350)),Vector((0,0,-1)),700)[0] is not None,'Union overhang must have collision beyond the base footprint'
    assert max_color_count>0,'Exported render shapes must retain vertex colors'
    bpy.ops.wm.open_mainfile(filepath=manifest['source_blend']);source=bpy.data.objects['TerrainSource'];assert len(source.modifiers)==2
    assert 'CKWT_Weight_0' in source.data.attributes;assert source['ckwt_recipe']
    from heightmap import save_png16,load
    image=save_png16(output/'asymmetric-height.png',2,2,[0,.25,.5,1]);field=load(image)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    height_config=validate_recipe({'id':'HeightTest','base':{'kind':'heightmap','path':str(image.resolve()),'size_m':[8,8],'resolution':[4,4],'height_range_m':[-4,36],'thickness_m':2},'modifiers':[]})
    source=blender_terrain.base_mesh(height_config,path)
    for index,u,v in ((0,0,0),(4,1,0),(20,0,1),(24,1,1)):
        assert abs(source.data.vertices[index].co.z-(-4+40*field.sample(u,v)))<.001,'Heightmap lower-left mapping must match the shared native LAND sampler'
    assert abs(source.data.vertices[0].co.z+4)<.001 and abs(source.data.vertices[24].co.z-36)<.001
    # Conform only the outer envelope; do not let interior topology define a mask.
    blend_config=validate_recipe({'id':'BlendTest','base':{'kind':'grid','size_m':[8,8],'resolution':[8,8],'height_m':3,'thickness_m':2},'modifiers':[{'kind':'boundary_blend','width_m':2,'target':'heightmap','heightmap':str(image.resolve()),'height_range_m':[-4,36]}]})
    source=blender_terrain.base_mesh(blend_config,path);blender_terrain.modifier_stack(source,blend_config,path);bpy.context.view_layer.update()
    deps=bpy.context.evaluated_depsgraph_get();evaluated=source.evaluated_get(deps);mesh=evaluated.to_mesh()
    for index,u,v in ((0,0,0),(8,1,0),(72,0,1),(80,1,1)):
        assert abs(mesh.vertices[index].co.z-(-4+40*field.sample(u,v)))<.001,'Outer boundary must conform to the target native heightmap'
    assert abs(mesh.vertices[40].co.z-3)<.001,'Interior surface must not flatten to the boundary target'
    assert source.data.attributes['CKWT_BoundaryWeight_0'].data[40].value==0,'Internal hole position must not receive an edge mask'
    evaluated.to_mesh_clear();source.modifiers[0].show_viewport=False;bpy.context.view_layer.update();evaluated=source.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=evaluated.to_mesh();assert abs(mesh.vertices[0].co.z-3)<.001,'Boundary blend must be toggleable without changing the source';evaluated.to_mesh_clear()
    bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.mesh.primitive_cube_add();cube=bpy.context.object;cube.name='ImportedTerrain';cube.scale=(2,3,4)
    cube.data.uv_layers.active.data[0].uv=(.125,.75);fixture=output/'import-uv.blend';bpy.ops.wm.save_as_mainfile(filepath=str(fixture.resolve()));before=fixture.read_bytes()
    bpy.ops.wm.read_factory_settings(use_empty=True);import_config=validate_recipe({'id':'ImportTest','base':{'kind':'mesh','path':str(fixture.resolve()),'object':'ImportedTerrain','source_units_per_meter':1}})
    imported=blender_terrain.base_mesh(import_config,path);assert abs(imported.data.uv_layers.active.data[0].uv.x-.125)<1e-6;assert abs(imported.data.uv_layers.active.data[0].uv.y-.75)<1e-6
    assert abs(max(v.co.x for v in imported.data.vertices)-2)<1e-6;assert abs(max(v.co.z for v in imported.data.vertices)-4)<1e-6;assert fixture.read_bytes()==before
    report={'sections':len(manifest['sections']),'tunnel_ray_open':True,'adjacent_ray_blocked':True,'overhang_collision':True,'vertex_colors':True,'source_modifier_stack_preserved':True,'shared_heightmap_alignment':True,'outer_boundary_conforms':True,'interior_preserved':True,'boundary_blend_toggleable':True,'import_uv_transform_preserved':True,'external_source_unchanged':True}
    (output/'integration-report.json').write_text(json.dumps(report,indent=2));print(report)

if __name__=='__main__':
    if '--blender-integration' in sys.argv:blender_integration(sys.argv[sys.argv.index('--blender-integration')+1])
    else:unittest.main()
