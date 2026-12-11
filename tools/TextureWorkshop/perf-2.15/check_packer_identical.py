"""The installed bhk_autopack must write the same bytes as the warped-face repair it replaced.

Run inside Blender (needs PyNifly):  blender -b --factory-startup --python check_packer_identical.py
Compares pack_compressed_mesh / pack_mixed payloads, the section split and the
precision check on meshes that take the one-section path, the spatial split,
the precision-driven split, signed zeros and coincident vertices.
"""
import importlib, importlib.util, math, random, sys, time
from pathlib import Path

HERE = Path(__file__).parent
REFERENCE = HERE.parent / 'warped-face-bake-fix' / 'bhk_autopack.fixed.py'
new = importlib.import_module('io_scene_nifly.pyn.bhk_autopack')
unpack = importlib.import_module('io_scene_nifly.pyn.bhk_autounpack')
spec = importlib.util.spec_from_file_location('io_scene_nifly.pyn.bhk_autopack_reference', REFERENCE)
old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
ok = True
times = {}


def check(name, cond, detail=''):
    global ok; ok &= bool(cond); print(('PASS ' if cond else 'FAIL ') + name, '' if cond else detail, flush=True)


def grid(n, size=2.0, wave=lambda x, y: .05 * (x * x - y) + .01 * math.sin(9 * x)):
    verts = [(size * (i / n - .5), size * (j / n - .5), wave(size * (i / n - .5), size * (j / n - .5)))
             for j in range(n + 1) for i in range(n + 1)]
    tris = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i; b, c, d = a + 1, a + n + 1, a + n + 2
            tris += [(a, b, d), (a, d, c)]
    return verts, tris


def scaled(mesh, s):
    return [(x * s, y * s, z * s) for x, y, z in mesh[0]], mesh[1]


rng = random.Random(7)
cases = {
    'single triangle': ([(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)], [(0, 1, 2)]),
    'one-section grid': grid(6),
    'signed zeros': ([(0., 0., 0.), (-0., 1., 0.), (1., -0., 0.), (1., 1., -0.), (0., 0., 1.)],
                     [(0, 1, 2), (1, 3, 2), (0, 2, 4)]),
    'coincident vertices': ([(0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 0.), (1., 1., 0.)],
                            [(0, 1, 2), (3, 2, 4), (1, 4, 2)]),
    'medium grid (spatial split)': grid(40),
    'large havok-scale grid': scaled(grid(160), 1 / 0.0142875),
    'long thin strip (precision split)': ([(i * 3.0, (i % 2) * 1e-4, 0.) for i in range(400)],
                                          [(i, i + 1, i + 2) for i in range(398)]),
    'dense noise': ([(rng.uniform(-50, 50), rng.uniform(-50, 50), rng.uniform(-3, 3)) for _ in range(900)],
                    [tuple(rng.sample(range(900), 3)) for _ in range(1400)]),
    'clustered near-duplicates': ([(round(rng.gauss(0, 1), 3), round(rng.gauss(0, 1), 3), rng.choice((0., -0., 1e-6)))
                                   for _ in range(600)],
                                  [tuple(rng.sample(range(600), 3)) for _ in range(500)]),
    'integer coordinates': ([(i % 13, i // 13, (i * 7) % 5) for i in range(169)],
                            [(i, i + 1, i + 13) for i in range(150) if (i + 1) % 13]),
}

for label, (verts, tris) in cases.items():
    outcome = []
    for module in (old, new):
        t = time.perf_counter()
        try:
            sections = module._split_cm_sections(verts, tris)
            precision = module._cm_precision_ok(verts, tris) if len(verts) <= 1000 else None
            payload = module.pack_compressed_mesh(verts, tris, physics=unpack.PhysicsProps(is_dynamic=False, collision_filter_info=1))
            outcome.append(('ok', sections, precision, payload))
        except Exception as error:
            outcome.append(('error', type(error).__name__, str(error)))
        times.setdefault(label, []).append(round(time.perf_counter() - t, 3))
    a, b = outcome
    if a[0] == 'ok' and b[0] == 'ok':
        check(f'{label}: {len(a[1])} section(s), precision {a[2]}, {len(a[3])} bytes identical',
              a == b and unpack.compressed_mesh_contract(b[3]),
              [name for name, x, y in zip(('sections', 'precision', 'payload'), a[1:], b[1:]) if x != y])
    else:
        check(f'{label}: same outcome {a[0]}', a == b, (a, b))

# Precision check fuzz: rivals at the quantisation scale, planar sets, ints, signed zeros.
outcomes = {True: 0, False: 0}; mismatches = []
for trial in range(3000):
    n = rng.randint(3, 120); span = 10 ** rng.uniform(-2, 4); step = span / rng.choice((2047, 1023, 300, 50))
    base = [(rng.uniform(0, span), rng.uniform(0, span), rng.uniform(0, span) * rng.choice((1, 0, 1e-3))) for _ in range(n)]
    for k in range(rng.randint(0, n // 2)):  # rivals within a step or two of an existing vertex
        x, y, z = rng.choice(base); f = rng.choice((.25, .5, 1, 1.5, 2)) * step
        base.append((x + rng.uniform(-f, f), y + rng.uniform(-f, f), z + rng.choice((0., -0., rng.uniform(-f, f)))))
    if trial % 7 == 0: base = [(round(x), round(y), round(z)) for x, y, z in base]
    if trial % 11 == 0: base = [(x, 0. if i % 2 else -0., z) for i, (x, y, z) in enumerate(base)]
    tris = [tuple(rng.sample(range(len(base)), 3)) for _ in range(rng.randint(1, 60))]
    try: a = old._cm_precision_ok(base, tris)
    except Exception as error: a = type(error).__name__
    try: b = new._cm_precision_ok(base, tris)
    except Exception as error: b = type(error).__name__
    if a != b: mismatches.append((trial, a, b))
    if isinstance(a, bool): outcomes[a] += 1
check(f'precision check fuzz identical over 3000 sets ({outcomes[True]} pass, {outcomes[False]} fail)', not mismatches and min(outcomes.values()) > 200, mismatches[:5])

# Codec: the merged box helper must match the per-axis compress/decompress pair it replaced.
specials = [0., -0., 1e-300, -1e-300, 1., -1., 3.5, 1e6, -1e6]
codec_bad = []
for trial in range(20000):
    pick = lambda: rng.choice(specials) if rng.random() < .3 else rng.uniform(-10, 10)
    pmn = [pick() for _ in range(3)]; pmz = [p + rng.choice((0., -0., -1., rng.uniform(0, 20))) if rng.random() < .8 else pick() for p in pmn]
    mn = [pick() for _ in range(3)]; mx = [pick() for _ in range(3)]
    def legacy():
        xyz = [old._codec_compress_axis(mn[a], mx[a], pmn[a], pmz[a]) for a in range(3)]
        dec = [old._codec_decompress_axis(xyz[a], pmn[a], pmz[a]) for a in range(3)]
        return xyz, tuple(d[0] for d in dec), tuple(d[1] for d in dec)
    outcome = []
    for fn in (legacy, lambda: new._codec_compress_box(mn, mx, pmn, pmz)):
        try: r = fn(); outcome.append(repr(r))  # repr keeps the sign of zero
        except Exception as error: outcome.append(type(error).__name__)
    if outcome[0] != outcome[1]: codec_bad.append((mn, mx, pmn, pmz, outcome))
check('codec box helper identical over 20000 boxes (signed zeros, empty and inverted spans)', not codec_bad, codec_bad[:3])

# Real exported collision: decode each NIF's compressed mesh and repack it with both writers.
from texture_workshop import nif_export
lib = nif_export._library()
real = sorted((HERE.parent / 'warped-face-bake-fix').glob('*.nif'))
for path in real:
    nif = lib.NifFile(str(path)); col = nif.rootNode.collision_object
    if not col: continue
    shape = unpack.parse_bytes(col.physics_system.data)[0]
    verts, tris = [tuple(v) for v in shape.verts], [tuple(f[:3]) for f in shape.faces]
    pair = [m.pack_compressed_mesh(verts, tris, physics=unpack.PhysicsProps(is_dynamic=False, collision_filter_info=1)) for m in (old, new)]
    check(f'real {path.name}: {len(tris)} triangles repacked identically', pair[0] == pair[1])

cm = grid(30); hull = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)]
faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
from types import SimpleNamespace
try:
    mixed = [m.pack_mixed(SimpleNamespace(verts=cm[0], faces=cm[1]), SimpleNamespace(verts=hull, faces=faces)) for m in (old, new)]
    check('pack_mixed payload identical', mixed[0] == mixed[1])
except Exception as error:
    check('pack_mixed payload identical', False, repr(error))

print('TIMES old/new', times)
sys.exit(0 if ok else 1)
