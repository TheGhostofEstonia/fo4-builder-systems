"""Interactive authoring coverage and provenance, with explicit runtime limits."""
import html
import json
import math
from pathlib import Path


def finite_point(value):
    if len(value) != 3 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise ValueError('Expected three finite coordinates in game units')
    return tuple(float(v) for v in value)


def active_lights(report):
    result = []
    for light in report.get('lights', []):
        if light.get('initially_disabled') or light.get('off_by_default'):
            continue
        transform = light.get('transform')
        radius = light.get('radius')
        if not transform or len(transform) < 3 or isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(radius) or radius <= 0:
            continue
        finite_point(transform[:3])
        result.append(light)
    return result


def inspect_point(report, point):
    """List candidate lights; do not invent native attenuation or GPU contribution."""
    point = finite_point(point)
    candidates = []
    for light in active_lights(report):
        distance = math.dist(point, light['transform'][:3])
        if distance > light['radius']:
            continue
        candidates.append({
            'reference': light['key'], 'base': light.get('base'),
            'editor_id': light.get('editor_id'), 'distance_units': distance,
            'radius_units': light['radius'], 'shadow': light.get('shadow', False),
            'spot': light.get('spot', False), 'rgb': light.get('rgb'),
            'source_plugin': light.get('base_plugin'), 'source_field': 'LIGH.DATA',
            'enable_parent': light.get('enable_parent'),
            'status': 'sphere-bound candidate; cone orientation unresolved' if light.get('spot') else 'sphere-bound candidate',
        })
    candidates.sort(key=lambda v: (v['distance_units'], v['reference']))
    emissive = [v for v in report.get('assets', {}).get('entries', []) if v.get('emission', {}).get('emitEnabled')]
    return {
        'point_units': point, 'candidate_lights': candidates,
        'ambient_and_fog_provenance': report.get('effective_lighting', {}),
        'image_space_weather_links': report.get('links', {}),
        'emissive_materials_in_cell': emissive,
        'unavailable': ['Runtime shadow visibility and occlusion', 'Final per-pixel light contributions',
                        'Runtime reflections and probe blends', 'Active image-space modifiers',
                        'Script changes, unsaved edits and conditional light activation'],
    }


def coverage(report, height=0, resolution=64):
    finite_point((0, 0, height))
    if isinstance(resolution, bool) or not isinstance(resolution, int) or not 8 <= resolution <= 128:
        raise ValueError('Coverage resolution must be an integer from 8 to 128')
    lights = active_lights(report)
    if len(lights) > 4096:
        raise ValueError('Coverage preview supports at most 4096 active authored lights')
    bounds = [(-1024.0, -1024.0), (1024.0, 1024.0)]
    if lights:
        bounds = [(min(v['transform'][i] - v['radius'] for v in lights) for i in (0, 1)),
                  (max(v['transform'][i] + v['radius'] for v in lights) for i in (0, 1))]
        bounds = [list(v) for v in bounds]
    low, high = bounds
    width, depth = max(high[0]-low[0], 1.0), max(high[1]-low[1], 1.0)
    counts = [[0] * resolution for _ in range(resolution)]
    shadow_counts = [[0] * resolution for _ in range(resolution)]
    for light in lights:
        x, y, z = light['transform'][:3]
        square_radius = light['radius']**2 - (z-height)**2
        if square_radius < 0:
            continue
        r = math.sqrt(square_radius)
        x0, x1 = max(0, int((x-r-low[0])/width*resolution)), min(resolution-1, int((x+r-low[0])/width*resolution))
        y0, y1 = max(0, int((y-r-low[1])/depth*resolution)), min(resolution-1, int((y+r-low[1])/depth*resolution))
        for row in range(y0, y1+1):
            py = low[1] + (row+.5)/resolution*depth
            for col in range(x0, x1+1):
                px = low[0] + (col+.5)/resolution*width
                if (px-x)**2 + (py-y)**2 <= square_radius:
                    counts[row][col] += 1
                    shadow_counts[row][col] += bool(light.get('shadow'))
    return {'bounds_units': bounds, 'height_units': height, 'resolution': resolution,
            'counts': counts, 'shadow_counts': shadow_counts,
            'metric': 'Potential authored sphere overlap; not GPU milliseconds or brightness',
            'spotlight_policy': 'Conservative bounding spheres; cone directions require native scene inspection'}


def write_diagnostics(report, output, height=0):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    heatmap = coverage(report, height)
    data = {'report': report, 'coverage': heatmap}
    (output/'diagnostics.json').write_text(json.dumps(data, indent=2, allow_nan=False), encoding='utf-8')
    # No report string can terminate the script element or introduce markup.
    payload = json.dumps(data, allow_nan=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    title = html.escape(report.get('cell', {}).get('editor_id', 'Lighting coverage'))
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Lighting coverage and provenance</title><style>
body{font:16px system-ui;background:#171b22;color:#e4e9f2;margin:28px auto;max-width:1250px;padding:0 20px}button,select,input{font:inherit;padding:6px;margin:4px}canvas{width:min(100%,640px);aspect-ratio:1;border:1px solid #667;cursor:crosshair}main{display:flex;gap:24px;flex-wrap:wrap}section{flex:1;min-width:300px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#222936;padding:16px;max-height:650px;overflow:auto}label{display:inline-block}small{color:#b9c2d1}
</style><h1>''' + title + ''' — lighting coverage</h1>
<p>This view shows saved authored sphere coverage. Counts are potential overlaps, not measured GPU cost or final brightness. Spotlight cones, shadows and runtime activation can reduce coverage.</p>
<label>Map <select id="layer"><option value="counts">All potential lights</option><option value="shadow_counts">Shadow-casting candidates</option></select></label>
<p id="range"></p><main><section><canvas id="map" width="640" height="640" tabindex="0" aria-label="Top-down light coverage. Enter coordinates below for equivalent inspection."></canvas>
<p><label>X <input id="x" type="number" value="0"></label><label>Y <input id="y" type="number" value="0"></label><label>Z <input id="z" type="number" value="0"></label><button id="inspect">Inspect coordinates</button></p>
<small>Coordinates and slice height use game units. Click the map to inspect its displayed height.</small></section><section><h2>At this point</h2><pre id="result" aria-live="polite"></pre><details><summary>Ambient, fog and image-space provenance</summary><pre id="provenance"></pre></details><details><summary>Materials and emission</summary><pre id="materials"></pre></details></section></main>
<script id="data" type="application/json">''' + payload + '''</script><script>
'use strict';const data=JSON.parse(document.getElementById('data').textContent),grid=data.coverage,report=data.report,canvas=document.getElementById('map'),ctx=canvas.getContext('2d');
const element=id=>document.getElementById(id),active=(report.lights||[]).filter(l=>l.transform&&l.radius>0&&!l.initially_disabled&&!l.off_by_default);
element('z').value=grid.height_units;element('range').textContent=`Slice Z=${grid.height_units}; bounds ${JSON.stringify(grid.bounds_units)}; north is up.`;
element('provenance').textContent=JSON.stringify({lighting:report.effective_lighting,links:report.links},null,2);element('materials').textContent=JSON.stringify(report.assets||{status:'Run the asset audit to inspect materials.'},null,2);
function draw(){const cells=grid[element('layer').value],n=grid.resolution,max=Math.max(1,...cells.flat());for(let y=0;y<n;y++)for(let x=0;x<n;x++){const value=cells[y][x],t=value/max;ctx.fillStyle=value?`hsl(${220-220*t} 75% ${22+25*t}%)`:'#171b22';ctx.fillRect(x*640/n,(n-y-1)*640/n,640/n+1,640/n+1);}ctx.fillStyle='white';ctx.font='16px system-ui';ctx.fillText(`Maximum potential overlaps: ${max===1&&!cells.flat().some(Boolean)?0:max}`,10,24);}
function inspect(){const p=['x','y','z'].map(k=>Number(element(k).value));if(!p.every(Number.isFinite)){element('result').textContent='Enter finite coordinates.';return;}const candidates=active.map(l=>({reference:l.key,base:l.base,source:l.base_plugin,shadow:l.shadow,spot:l.spot,radius:l.radius,distance:Math.hypot(...p.map((v,i)=>v-l.transform[i])),conditional:l.enable_parent})).filter(l=>l.distance<=l.radius).sort((a,b)=>a.distance-b.distance);element('result').textContent=JSON.stringify({point_units:p,candidate_lights:candidates,unavailable:['Native attenuation and cone direction','Shadow/geometry occlusion','Per-pixel emission/reflection/GI contribution','Runtime script, weather and image-space changes']},null,2);}
canvas.addEventListener('click',event=>{const r=canvas.getBoundingClientRect(),u=(event.clientX-r.left)/r.width,v=1-(event.clientY-r.top)/r.height;for(let i=0;i<2;i++)element(i?'y':'x').value=(grid.bounds_units[0][i]+(i?v:u)*(grid.bounds_units[1][i]-grid.bounds_units[0][i])).toFixed(2);element('z').value=grid.height_units;inspect();});element('layer').addEventListener('change',draw);element('inspect').addEventListener('click',inspect);draw();inspect();
</script></html>'''
    path = output/'diagnostics.html'
    path.write_text(page, encoding='utf-8')
    return path
