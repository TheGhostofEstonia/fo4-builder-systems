"""The user's selected proposal numbers, preserved in order with 152 deduplicated."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
DEST = Path(r'E:\000EXTRACT\UPT_RetroWasteland58_50-107')
NAMESPACE = 'RetroWasteland58'
# proposal | key | name | family | roughness | tile metres | relief metres
ROWS = '''1|board_formed_concrete|Board-formed Concrete|mineral|.88|1.2|.006
2|ribbed_precast_concrete|Ribbed Precast Concrete|ribbed|.86|1.2|.035
3|exposed_rebar_concrete|Exposed-rebar Concrete|composite|.91|.8|.025
5|porous_cinder_block|Porous Cinder Block|mineral|.94|.9|.009
9|salt_glazed_sewer_ceramic|Salt-glazed Sewer Ceramic|ceramic|.28|.6|.001
18|ruptured_gypsum_wallboard|Ruptured Gypsum Wallboard|paper|.91|.65|.006
21|weathered_galvanized_steel|Weathered Galvanized Steel|metal|.48|.6|.0003
22|verdigris_copper|Verdigris Copper|metal|.58|.6|.0006
23|tarnished_brass|Tarnished Brass|metal|.37|.5|.0002
24|aged_architectural_bronze|Aged Architectural Bronze|metal|.50|.65|.0005
25|worn_tin_plated_steel|Worn Tin-plated Steel|metal|.39|.6|.0003
26|rough_cast_iron|Rough Cast Iron|metal|.73|.6|.0012
28|faded_anodized_aluminum|Faded Anodized Aluminum|coated_metal|.48|.6|.0003
29|stained_stainless_steel|Stained Stainless Steel|metal|.32|.6|.00015
30|blistered_chrome_plating|Blistered Chrome Plating|metal|.28|.5|.001
32|phosphated_machinery_steel|Phosphated Machinery Steel|coated_metal|.63|.5|.0003
36|brazed_copper_fittings|Brazed Copper Fittings|metal|.46|.6|.008
37|aged_solder_joints|Aged Solder Joints|metal|.54|.5|.003
43|peeling_factory_epoxy_floor|Peeling Factory Epoxy Floor|coating|.50|1.2|.002
45|neglected_parquet_flooring|Neglected Parquet Flooring|wood|.71|1.2|.007
52|railway_ballast|Railway Ballast|ground|.94|1.2|.024
54|tar_patched_road_repairs|Tar-patched Road Repairs|road|.81|1.5|.009
57|fiber_cement_roofing|Fiber-cement Roofing|ribbed|.91|1.2|.028
58|broken_clay_roof_tiles|Broken Clay Roof Tiles|ceramic|.78|1.1|.018
60|gravel_covered_flat_roofing|Gravel-covered Flat Roofing|ground|.89|.85|.009
63|yellowed_polycarbonate|Yellowed Polycarbonate|glass|.32|.6|.00035
65|weathered_fiberglass_panels|Weathered Fiberglass Panels|plastic|.69|.6|.0007
71|worn_conveyor_belt_rubber|Worn Conveyor-belt Rubber|rubber|.82|.6|.001
75|spiral_reinforced_hydraulic_hose|Spiral-reinforced Hydraulic Hose|rubber|.77|.4|.004
80|battered_polyethylene_crates|Battered Polyethylene Crates|plastic|.73|.7|.002
81|delaminated_plywood|Delaminated Plywood|wood|.88|.75|.009
86|charred_oak|Charred Oak|wood|.95|.65|.006
87|rotten_fiberboard|Rotten Fiberboard|wood|.94|.65|.004
94|burlap_storage_sacks|Burlap Storage Sacks|textile|.94|.45|.0015
98|water_warped_cardboard|Water-warped Cardboard|paper|.91|.75|.006
103|iron_rich_sandstone|Iron-rich Sandstone|mineral|.93|.8|.006
106|eroded_chalk|Eroded Chalk|mineral|.96|.7|.006
112|river_pebble_sediment|River-pebble Sediment|ground|.80|.85|.018
116|fungal_timber_growth|Fungal Timber Growth|organic|.89|.7|.009
121|nicotine_tar_film|Nicotine and Tar Film|stain|.65|.6|.0001
124|calcium_drip_trails|Calcium Drip Trails|stain|.92|.8|.0006
125|dried_blood_staining|Dried Blood Staining|stain|.77|.7|.0001
127|acid_etched_damage|Acid-etched Damage|coated_metal|.77|.6|.0006
129|copper_runoff_staining|Copper-runoff Staining|stain|.90|.85|.00015
131|fine_ash_deposition|Fine Ash Deposition|stain|.94|.65|.0004
135|adhesive_label_ghosts|Adhesive Label Ghosts|stain|.62|.6|.0001
144|ceramic_vacuum_tube_sockets|Ceramic Vacuum-tube Sockets|electronics|.54|.45|.007
152|glass_fiber_wire_insulation|Glass-fiber Wire Insulation|textile|.90|.35|.0013
151|braided_cable_shielding|Braided Cable Shielding|metal|.40|.3|.0014
161|amber_bottle_glass|Amber Bottle Glass|glass|.17|.5|.00015
166|leaded_decorative_glass|Leaded Decorative Glass|glass|.25|1.0|.002
173|milk_glass_lamp_diffusers|Milk-glass Lamp Diffusers|glass|.30|.65|.0006
174|green_crt_phosphor|Green CRT Phosphor|display|.20|.45|.00003
176|aged_red_neon_tubing|Aged Red Neon Tubing|display|.28|.85|.006
177|cyan_electroluminescent_panels|Cyan Electroluminescent Panels|display|.38|.9|.00015
178|orange_segmented_plasma_displays|Orange Segmented Plasma Displays|display|.24|.7|.00015
184|chipped_melamine_countertops|Chipped Melamine Countertops|coating|.43|.85|.0015
189|weathered_hemp_rope|Weathered Hemp Rope|textile|.93|.4|.003'''

materials = []
for i, row in enumerate(ROWS.splitlines(), 50):
    proposal, key, name, family, rough, span, relief = row.split('|')
    alpha = 'BLEND' if i in (75,99,100) else 'OPAQUE'
    emit = {102:1.2, 103:2.5, 104:1.5, 105:2.0}.get(i,0)
    materials.append(dict(id=str(i), proposal_id=int(proposal), slug=f'{i}_{key}', material_key=key,
        material_name=name, family=family, roughness_base=float(rough), specular_base=.04,
        physical_tile_size_m=float(span), relief_amplitude_m=float(relief), opacity_mode=alpha,
        two_sided=alpha=='BLEND', emittance_multiplier=emit,
        map_design_notes='Material-aware estimates from generated imagery, not measured scans or a geometry bake. Height affects tangent normals only; silhouettes require geometry.',
        tiling='Repeating composition requested; not guaranteed mathematically seamless.'))
assert len(materials)==58 and len({m['proposal_id'] for m in materials})==58
catalog=dict(pack='UPT Retro Wasteland 58 - materials 50 through 107', version=1,
    created_date='2026-11-21', count=58, base_resolution=[2048,2048], destination=str(DEST),
    runtime_namespace=NAMESPACE, selection_note='Proposal 152 appeared twice and is included once. Listed order preserved.',
    authorship='Original generated albedos plus material-aware derived PBR estimates.',
    map_contract={'diffuse':'_d.dds BC7_UNORM_SRGB; opacity in alpha where needed',
        'normal':'_n.dds BC5_UNORM; tangent-space DirectX RG',
        'smoothspec':'_s.dds BC5_UNORM; linear R=specular strength, G=smoothness',
        'glow':'_g.dds BC7_UNORM_SRGB on 102,103,104,105 only',
        'authoring':'Lossless color, normal, smoothspec, roughness, specular, 16-bit height, AO; metallic/opacity/glow where appropriate. Height, AO and metallic are not independent generic BGSM slots.'},
    materials=materials)
ROOT.mkdir(parents=True,exist_ok=True)
(ROOT/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n',encoding='utf-8')
print(f'Catalog: {len(materials)} materials, 50-107, {DEST}')
