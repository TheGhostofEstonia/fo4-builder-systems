"""Design specification only; no installed add-on changes or existing asset writes."""
from pathlib import Path
import json, hashlib

OUT = Path(__file__).parent
SOURCE = Path(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop\assets\stencils\manifest.json')
stencils = json.loads(SOURCE.read_text(encoding='utf-8'))['stencils']
# name | substrate | palette | material description | roughness | scalar specular | span m | height range m
rows = [
('Spalled Shelter Concrete','aged aggregate concrete','#77746A,#B6AC92,#484A43','Brittle cement skin with irregular shallow spalls revealing angular quartz and dark basalt aggregate; dusty beige fines lodged around broken edges; no rebar.',.91,.04,.65,.009),
('Abandoned Highway Asphalt','oxidized bitumen and crushed stone','#393A36,#68695F,#9B927A','Dry gray-black asphalt with branching stress fissures, varied embedded crushed stones and a few tan dust-filled cracks; aggregate remains irregular rather than pebble circles.',.94,.035,1.6,.007),
('Peeling Institutional Plaster','mineral plaster under old mint paint','#7C8F7C,#D2C6A7,#8F826D','Worn muted institutional mint paint and thin plaster peeling into curled brittle flakes; chalky cream undercoat and warm gray porous plaster; irregular connected islands.',.83,.04,.7,.002),
('Fractured Furnace Brick','aged fired-clay masonry and lime mortar','#794B38,#A66D4B,#B6A58A','Uneven dark red and umber utility brick in running bond, pale recessed sandy mortar, fractured joints and occasional spalled brick corners; plausible masonry dimensions.',.90,.04,1.5,.007),
('Chipped Granitic Stone','weathered coarse granite','#777568,#ACA995,#474B46','Granular gray granite with differentiated quartz feldspar and dark mica, fresh irregular chips and subdued warm weathering in recesses; avoid fake polygon rock outlines.',.86,.045,.45,.004),
('Pitted Courthouse Limestone','porous weathered limestone','#B5AC91,#D1C6A8,#807D6B','Pale warm limestone with irregular rounded dissolution pits, faint fossil flecks and mineral speckle; shallow cavity rims without large unrelated cracks.',.89,.04,.5,.003),
('Split Charcoal Slate','laminated slate','#4F5751,#71766B,#918D77','Fine flat slate cleavage in slightly diagonal strata, thin overlapping fractured laminae, subtle green-gray mineral variation and sparse dusty chipped edges.',.79,.05,.8,.003),
('Sun Bleached Split Timber','unsealed weathered softwood','#8C8065,#B4A58A,#554D3F','Silvered tan timber with long continuous vertical fibers, elongated drying splits aligned with grain, dark knots and occasional exposed warmer wood; no plank borders.',.86,.04,.6,.003),
('Checked Timber Endgrain','cut weathered hardwood end grain','#998265,#B6A182,#5F5240','Cross-cut timber with off-center growth rings of uneven thickness and radial drying checks; fine pores and gray weathering; fills image as a flat wood surface.',.88,.04,.4,.003),
('Pitted Foundry Steel','oxidized carbon steel','#79462B,#B27643,#41443C','Dense oxidized steel with irregular rust pits, dark brown oxide crust, powdery orange ochre microgranules and sparse exposed graphite-gray metal flecks.',.84,.11,.3,.0012),
('Scored Machine Steel','brushed bare steel with grime','#7B7E72,#ADB0A2,#454A43','Fine consistently vertical brushing and hairline gouges in dull steel, intermittent deeper scratches, grime lodged in grooves and tiny oxidized inclusions; no white specular streaks.',.38,.55,.25,.0003),
('Hammered Salvage Steel','hand-worked oxidized sheet steel','#62685E,#8F9383,#684B35','Uneven hand-hammered steel with overlapping shallow round and polygonal dents, irregular hammer size and occasional brown oxide; broad shape variation without baked highlights.',.57,.43,.4,.0015),
('Chipped Shelter Enamel','olive enamel paint over steel','#6F7350,#B2A27B,#4B4D42','Muted military olive enamel broken into irregular chips, bone primer exposed at thin boundaries, dark steel and orange corrosion at older chips; distinct layered paint thickness.',.65,.13,.45,.0005),
('Crazed Utility Ceramic','aged ivory glazed ceramic','#D2C9AC,#A9AF98,#756F5B','Warm ivory glazed ceramic with a delicate branching glaze-craze network, gray-brown staining within hairline cracks and a few tiny glaze losses; largely intact smooth glaze.',.28,.045,.3,.00025),
('Cracked Cable Rubber','oxidized black natural rubber','#363B34,#555A4E,#7B7C68','Aged charcoal rubber with fine crosswise stress cracks and longer sparse splits, matte bloom and dusty gray wear; black areas retain surface detail.',.87,.035,.35,.0009),
('Creased Salvage Leather','worn brown leather','#604834,#907052,#382F26','Dry saddle-brown leather with natural fine pores, broad compression creases and fine intersecting wrinkles; rubbed ridges show warmer exposed fibers.',.66,.045,.3,.0008),
('Frayed Civil Defense Canvas','coarse olive woven canvas','#686D49,#999679,#B4A989','Coarse faded olive canvas with alternating warp and weft, worn fuzzy raised fibers, small frayed abrasion patches and tan exposed threads; continuous backed textile with no open holes.',.93,.035,.12,.00035),
('Compacted Wasteland Soil','dry mineral soil and clay clods','#71634A,#9D8965,#4F4D3B','Compact dry brown soil with angular friable clods, silt between clods, sparse stone grit and organic flecks; varied natural cluster sizes and occasional shrinkage cracks.',.95,.03,1.0,.006),
('Moss Reclaiming Concrete','moss colonies over rough concrete','#687347,#909363,#74766B','Irregular small green and ochre moss colonies attached to gray concrete; tiny crowded leaf structures and brown dormant patches, exposed substrate between colonies.',.91,.04,.5,.002),
('Ballistic Scarred Armor','painted steel plate with shallow impact damage','#626C58,#9A8C65,#3B4039','Faded olive heavy steel with a few irregular concave projectile impact craters, compressed pale exposed-metal rims and fractured paint; shallow impacts only, no through holes.',.65,.15,.5,.0045),
('Buckshot Scarred Enamel','cream enamel on utility steel','#BDB497,#737669,#574B39','A sparse irregular cluster of small pellet dents and pinprick paint chips in old cream enamel; dark steel exposed in concave dents with subtle oxide halos.',.62,.09,.55,.0025),
('Gouged Bunker Steel','gouged painted steel','#6C7261,#A4A48B,#59422F','Long tapered oblique shrapnel gouges in olive-gray steel paint; bright but unlit bare steel in gouges, raised torn lips and small corroded flakes along the cuts.',.64,.20,.8,.004),
('Blast Blackened Concrete','carbon soot over concrete','#858170,#3A3B33,#B1A68C','A soft irregular radial blast-soot fan over warm gray concrete, denser carbon at origin with broken wispy tapering edges; fine ash speckles and exposed substrate.',.95,.025,1.5,.0002),
('Fire Scorched Plaster','soot and heat-damaged mineral wall','#A39678,#5A4A35,#30332D','Upward branching tongues of brown-black fire scorch on ochre plaster, carbon-rich lower zones and feathered smoke residue; cooled burned surface, no flames or glow.',.94,.03,1.7,.0006),
('Rust Streaked Facility Wall','rust runoff over faded painted steel','#A3AC96,#935C35,#C0B89A','Desaturated pale green utility paint with long narrow vertical oxide drips, deep orange brown near drip origins and faded ochre tails; local fine paint checking.',.76,.05,1.0,.0003),
('Rain Washed Concrete','streaked concrete wall','#80857A,#A7A68F,#515B51','Vertical pale rain-washed channels through dark mineral dirt on gray-green concrete, uneven widths and interrupted streaks; subtle tiny pores and faint algae traces.',.88,.04,1.5,.0004),
('Workshop Oil Stained Slab','old engine oil over concrete','#76725F,#353B31,#A19375','An irregular dark olive-brown oil pool stain and scattered drips on dry gray workshop concrete; clearly dark wet centers and absorbed feathered margins, no rainbow sheen baked into color.',.58,.045,.8,.00015),
('Flood Tide Mark Plaster','water damaged plaster','#A5A38A,#747D63,#C4B79A','Uneven horizontal flood tide lines on faded cream plaster, dark damp lower patches and pale dried mineral margins; subtle green-gray biological staining near the bottom.',.83,.04,1.5,.0004),
('Efflorescent Foundation Stone','salt deposits over porous masonry','#8E8872,#D4D1B5,#AEAA92','Chalk-white branching salt efflorescence and granular crusts emerging from muted brown-gray porous masonry; clustered dendritic crystals with partially bare substrate.',.96,.035,.6,.0006),
('Scaled Boiler Corrosion','layered corroded iron','#633B29,#9C5A32,#B47C46','Thick irregular overlapping rust scales on old iron, dark purple-brown roots and powdery orange ochre flake faces; lifting brittle crust edges and rare dark bare metal.',.92,.075,.5,.0014),
('Torn Salvage Sheet','thin painted steel with ragged tear','#737765,#A5A38A,#775137','Aged gray-green thin steel sheet with a central irregular jagged tear and curled short metal edges, small rust patches and worn paint; tear reveals true transparent void.',.66,.24,.8,.0025),
('Welded Bunker Patch','patched utility steel','#5B6557,#8A8D76,#6D4C32','A hand-cut rectangular olive steel repair patch welded onto slightly different gray-green plate; uneven continuous weld outline, restrained heat discoloration and small spatter beads.',.66,.30,1.0,.002),
('Riveted Shelter Plate','riveted painted steel','#626C54,#979A7C,#785A3C','Regular but subtly imperfect industrial grid of squat round rivet heads on old olive steel plate; thin rust rings around fasteners, worn enamel on head crowns.',.64,.19,1.0,.002),
('Workshop Weld Seam','welded bare carbon steel','#60685E,#929887,#786947','A gently irregular vertical stacked-dime weld bead joining dull gray steel, tiny rounded spatter droplets and restrained straw-blue temper discoloration; no intense chrome reflections.',.53,.42,.5,.0015),
('Corroded Security Mesh','woven galvanized steel wire','#7D8578,#ABB09A,#865A36','A regular interwoven diamond wire security mesh seen exactly front-on; alternate over-under crossings, dull galvanized wire and small rust freckles; every diamond gap is transparent.',.49,.46,1.0,.001),
('Frayed Utility Cable Loom','rubber insulated copper cables on canvas backing','#3C4237,#8E6D47,#8B8B63','Close parallel vertical aged olive-black cable bundle strapped to dull canvas backing, broken insulation sections expose fine brown copper strands and a few loose fibers; no exposed background void.',.76,.14,.6,.002),
('Oxidized Corrugated Shelter','corrugated galvanized iron','#929781,#636F61,#8A5B37','Continuous evenly spaced vertical corrugation in dull galvanized sheet, pale zinc mottling, worn cream traces and rust along occasional troughs; geometry implied by physical material pattern without painted shading.',.61,.28,1.5,.004),
('Wind Sorted Dune Sand','fine dry mineral sand','#B5A078,#D0BC92,#8A7B5E','Fine wind-sorted tan dune sand with softly sinuous approximately horizontal ripple crests, sparse darker heavy-mineral grains in troughs and subtle irregular ripple spacing.',.96,.03,1.2,.003),
('Truck Tread in Mud','compacted sandy mud','#796A4E,#A0926B,#4B4D38','Repeating broad heavy truck tire tread impressions through compact sandy mud, crisp central recessed tread and softened granular edges, a little damp dark soil in deep grooves.',.88,.035,.8,.003),
('Workboot Track in Dust','fine dusty soil','#AA9772,#756D50,#C2AE83','A worn workboot sole impression with heel and broken lug tread in compact beige dust, variable pressure and fine displaced grains around footprint; surrounding continuous dust surface.',.95,.03,.5,.0018),
('Worn Factory Hazard Paint','yellow and black safety paint on steel','#B29A3E,#343C32,#777C65','Bold evenly spaced diagonal safety stripes in faded industrial mustard yellow and charcoal black, genuinely chipped paint exposing gray steel, scratches and slight reddish corrosion.',.64,.11,1.2,.0004),
('Biohazard Enamel Warning','red-orange warning paint on cream enamel','#AD673C,#CDC09C,#524E3C','One large accurate threefold biohazard warning symbol in faded burnt orange on dirty cream enamel steel; distressed printed paint with small chips and hairline scratches; no letters.',.57,.07,.6,.0003),
('Radiation Trefoil Warning','black warning paint on ochre enamel','#B7A34C,#353B31,#8A7652','One large geometrically accurate black radiation trefoil with circular center on aged mustard-yellow enamel steel, chipped perimeter paint and small oxide freckles; no text and no radioactive glow.',.58,.07,.6,.0003),
('Luminous Shelter Wayfinding','aged phosphorescent marking on enamel steel','#ABC9A0,#3F5546,#8E9C7B','Two clear broad right-pointing salvage wayfinding arrows painted in pale mint phosphorescent pigment on dark desaturated green utility enamel; distressed edges and fine dust, no text or light spill.',.62,.055,1.0,.0004),
('Scavenger Chalk Tally','chalk marking on soot stained concrete','#C8BFA1,#575D50,#8C8B72','Hand-drawn groups of five chalk tally strokes, four near-vertical strokes crossed diagonally by fifth, on worn dark concrete; dusty broken chalk coverage and irregular human pressure.',.94,.03,.5,.0002),
('Worn Industrial Diamond Plate','raised steel safety tread','#677164,#9C9E89,#7F5D3D','Repeating industrial raised diamond-lug tread in dull steel, rounded worn crowns, oxidized recesses and restrained old olive paint fragments; consistent engineered lattice.',.56,.35,.6,.0015),
('Crossed Emergency Repair Tape','cloth reinforced duct tape on steel','#A3A38A,#737D68,#4B5548','Two broad crossed strips of fraying olive-gray cloth duct tape securing a dark industrial steel surface; fine fabric scrim, wrinkles, folded torn ends and dust at adhesive edges.',.80,.05,.7,.0006),
('Broken Civic Hex Pavers','weathered hexagonal concrete paving','#9E997E,#777D6B,#BAB197','Large utilitarian hexagonal concrete pavers in faded gray-buff tones, some cracked corners, narrow dark sand-filled joints, exposed aggregate and small weathered chips.',.91,.04,1.8,.004),
('Roots Reclaiming Pavement','woody roots over cracked paving','#7E795D,#A69370,#514F39','Thin branching woody roots invading cracks across aged gray concrete, tapered organic branch junctions, bark fibers and dark accumulated soil alongside roots; restrained dead moss traces.',.90,.04,1.0,.003),
]
assert len(rows)==len(stencils)==49

base_prompt = ('Create an original hyperrealistic physically plausible game-material BASE COLOR texture, inspired by the grounded late-industrial retrofuturism and muted earthy palette of Fallout 1, not a copied game asset. Square 2048 by 2048 pixels. Orthographic straight-on planar material scan; surface fills the entire image. Diffuse color only under perfectly even flat neutral illumination. Preserve rich microstructure and believable nonuniform aging. No directional lighting, cast shadows, ambient-occlusion shading, baked specular highlights, vignette, camera perspective, border, caption, logo or UI. No stylized illustration. ')
entries=[]
for s,r in zip(stencils,rows):
    name,substrate,palette,description,rough,spec,span,height = r
    n=int(s['id'])
    cutout=n in (31,35)
    emission=n==44
    continuous=n not in (9,20,21,23,27,31,32,40,42,43,44,45,47)
    maps={'basecolor':{'encoding':'sRGB RGB; add linear alpha for cutout','dds':'BC7_UNORM_SRGB','runtime_slot':'diffuse'},
          'normal_dx':{'encoding':'linear tangent-space DirectX; +Y down','dds':'BC5_UNORM','runtime_slot':'normal'},
          'smoothspec':{'encoding':'linear R=scalar specular; G=1-roughness; B unused','dds':'BC5_UNORM','runtime_slot':'smoothspec'},
          'height':{'encoding':'linear normalized grayscale, preferably 16-bit PNG','role':'authoring only; not assigned to generic runtime displacement'},
          'roughness':{'encoding':'linear grayscale PNG','role':'authoring; converted into smoothspec G'},
          'specular':{'encoding':'linear grayscale PNG','role':'authoring; packed into smoothspec R'}}
    if cutout: maps['opacity']={'encoding':'linear grayscale; white surface, black hole','role':'packed into basecolor DDS alpha; BGSM alpha test'}
    if emission: maps['emissive']={'encoding':'sRGB RGB, black except mint arrow pigment','dds':'BC7_UNORM_SRGB','runtime_slot':'glow','intensity':1.5}
    entries.append({
        'id':s['id'],'stencil_file':s['file'],'stencil_name':s['name'],'material_key':s['material'],
        'material_name':name,'substrate':substrate,'palette':palette.split(','),'description':description,
        'resolution':[2048,2048],'texture_span_m':span,'suggested_relief_range_m':height,
        'source_stencil_relief_m':s['suggested_relief_m'],'orientation':s['orientation'],
        'surface_mode':'cutout' if cutout else 'opaque','alpha_mode':'CLIP' if cutout else 'OPAQUE',
        'alpha_threshold':128 if cutout else 0,'two_sided':cutout,
        'tiling_intent':'repeatable surface; verify edges before claiming seamless' if continuous else 'localized motif on full surface; no seamless claim',
        'roughness_base':rough,'roughness_range':[round(max(.04,rough-.17),3),round(min(.99,rough+.08),3)],
        'specular_base':spec,'specular_range':[round(max(.015,spec*.45),3),round(min(.85,spec*1.6),3)],
        'emittance_multiplier':1.5 if emission else 0,'maps':maps,
        'map_design_notes':('Separate material regions where possible. Height follows physical relief, never image brightness alone. Normal uses relief and physical span; tune subtly. Specular/roughness follow substrate and weathering, not just global grayscale. All numeric settings are artistic starting points, not measured BRDF values.'),
        'image_prompt':base_prompt+description+' Palette: '+palette+'. '+('Use perfectly transparent true voids only in the described gaps; preserve solid surface and fringe alpha. ' if cutout else 'Opaque full-coverage material; no transparent background. ')+('Arrange surface features to repeat naturally at all image boundaries; no central focal object. ' if continuous else 'The distinctive damage or graphic is readable within the material, with ordinary matching substrate reaching image edges. ')+('The mint arrow pigment is flat diffuse mint in this base color; do not bake illumination or glow bloom.' if emission else ''),
    })

# Spatial exceptions where a single mean would erase the physical distinction.
notes={
  10:'Rust is rough and weakly specular; exposed steel islands are smoother and stronger. Avoid treating orange rust as metallic.',
  11:'Fine directional normal scratches; roughness 0.25-0.5 with dirty scratches near 0.7. Brushing is geometry, not bright painted stripes.',
  13:'Intact enamel roughness about 0.5; matte primer about 0.85; exposed steel specular about 0.5; corroded chips 0.05.',
  14:'Smooth glaze roughness about 0.18-0.30; stained cracks and exposed ceramic roughness about 0.75. Normal crazing must remain very shallow.',
  17:'Backed canvas avoids introducing alpha holes that cannot be justified by the image. Weave height is submillimeter.',
  20:'Concave normal and height crater; lighter abrasion rings are not raised equally. No alpha hole for shallow dent.',
  23:'Carbon changes color and roughness; negligible soot height. Preserve low concrete relief under the stain.',
  24:'Cooled scorch is not emissive. Use extremely low ash relief over the underlying plaster.',
  25:'Dried rust streaks are mostly color and roughness, not deep grooves.',
  26:'Rain streaks change dirt coverage, not vertical concrete grooves.',
  27:'Wet oil center roughness 0.12-0.25; absorbed margin 0.55; dry concrete 0.9. Pool height nearly flat. Avoid extra geometry from dark oil color.',
  28:'Damp regions roughness 0.5-0.7, dry plaster 0.9; tide-line color is not a deep ridge.',
  29:'Salt is chalky and rough; thin crust can have slight raised relief. Do not make white salt highly specular.',
  31:'Use opacity only for the actual tear opening; clipped alpha does not create thickness. Close-up rolled edges need mesh geometry.',
  35:'Alpha holes must match wire geometry exactly. Normals describe rounded wire; a planar card cannot replace real close-up wire geometry.',
  36:'Rubber is rough and low specular; visible copper strands can use stronger scalar specular. Copper color reflectance is approximate in this generic scalar FO4 workflow.',
  37:'Corrugation height and tangent normals are periodic; do not derive folds from brighter paint. Close-up silhouette requires corrugated geometry.',
  38:'Fine normal sand grain rides over low ripple height, avoiding oversized pebble appearance.',
  41:'Yellow and black paint are both dielectric. Paint color alone does not determine specular strength.',
  42:'Warning pigment and background are opaque enamel; use stencil coverage when applying only the symbol to another material.',
  43:'Radiation symbol is paint, not a luminous radioactive substance; intentionally no glow map.',
  44:'Only mint arrow pigment emits; dirt, missing paint and background remain black in glow. BGSM emittance multiplier 1.5 is a starting value; CK lights needed to illuminate surroundings.',
  45:'Chalk sits slightly above concrete and stays rough; no emissive map.',
  46:'Raised tread crowns are smoother and more reflective than dirty recesses. Periodic profile supplies height.',
  47:'Tape is dielectric even if gray. Fine scrim and wrinkles matter more than strong specular.',
  49:'Roots are raised with branching taper; black crack/soil pixels must not be mistaken for root height.'
}
for e in entries:
    if int(e['id']) in notes:e['map_design_notes']+=' '+notes[int(e['id'])]
    e['slug']=e['id']+'_'+e['material_key']
    e['opacity_mode']='CUTOUT' if e['surface_mode']=='cutout' else 'OPAQUE'
    e['prompt']=e['image_prompt']
    e['base_roughness']=e['roughness_base']
    e['base_specular']=e['specular_base']
    e['relief_amplitude_m']=e['suggested_relief_range_m']
    e['physical_tile_size_m']=e['texture_span_m']
    n=int(e['id'])
    e['family']=('mineral' if n in (1,2,3,4,5,6,7,14,23,24,26,28,29,42,43,45,48) else 'wood' if n in (8,9) else 'rubber' if n==15 else 'leather' if n==16 else 'textile' if n in (17,47) else 'ground' if n in (18,38,39,40) else 'organic' if n in (19,49) else 'oil' if n==27 else 'metal')

catalog={
 'pack':'Wasteland Material Workshop 49','version':1,'created_date':'2026-11-20',
 'count':49,'base_resolution':[2048,2048],'destination':r'E:\000EXTRACT',
 'source_stencil_manifest':str(SOURCE),'source_stencil_manifest_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
 'authorship':'Original material designs; generated imagery plus derived authoring maps. Not measured material scans.',
 'runtime_target':'Fallout 4 BGSM version 2; final visual behavior requires game inspection',
 'map_contract':{'diffuse':'_d.dds BC7_UNORM_SRGB RGB with optional linear opacity alpha','normal':'_n.dds BC5_UNORM tangent-space DirectX','smoothspec':'_s.dds BC5_UNORM R=specular G=smoothness','glow':'_g.dds BC7_UNORM_SRGB only where justified','mips':'Full mip chain, 2048 through 1','height':'authoring only; source 16-bit PNG preferred','ao':'Do not create a fake direct BGSM AO slot. Omitted unless useful as separate authoring data.','metallic':'No direct generic BGSM metallic slot; physical material regions drive scalar specular approximation instead.'},
 'sources':[
  {'title':'Material Editor BGSM source','url':'https://github.com/ousnius/Material-Editor/blob/master/MaterialLib/BGSM.cs','supports':'BGSM v2 texture slots, emittance and material properties; distinguish later-version slots'},
  {'title':'NifSkope Fallout 4 shader','url':'https://github.com/niftools/nifskope/blob/develop/res/shaders/fo4_default.frag','supports':'Viewer implementation samples specMap.r as specular and specMap.g as smoothness; glow map multiplied by emission settings; not a guarantee of complete in-game shader equivalence'},
  {'title':'Microsoft DirectXTex','url':'https://github.com/microsoft/DirectXTex','supports':'DDS block compression and mipmap toolchain'}
 ],
 'materials':entries,
}
(OUT/'catalog.json').write_text(json.dumps(catalog,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print(f'Wrote {len(entries)} exact stencil-linked materials to {OUT / "catalog.json"}')
