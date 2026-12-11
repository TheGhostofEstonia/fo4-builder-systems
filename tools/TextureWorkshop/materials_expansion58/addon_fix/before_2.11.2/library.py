"""Filename discovery only. No image loading, Blender state or source writes."""
from pathlib import Path
import re

EXTENSIONS = {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.tga', '.exr', '.bmp', '.webp', '.dds'}
ALIASES = {
    'color': ('basecolor', 'base_color', 'albedo', 'diffuse', 'diff', 'color', 'colour', 'col'),
    'roughness': ('roughness', 'rough'),
    'normal': ('normalgl', 'normal_gl', 'normalopengl', 'normal', 'nor_gl', 'nor'),
    'height': ('height', 'displacement', 'displace', 'disp', 'bump'),
    'opacity': ('opacity', 'alpha', 'mask', 'transparency'),
    'metallic': ('metallic', 'metalness', 'metal'),
    'emissive': ('emissive', 'emission', 'glow'),
    'smoothspec': ('smoothspec', 'smooth_spec'),
    'normal_dx': ('normal_dx', 'normaldx', 'nor_dx', 'directx'),
}

def classify(path):
    stem = path.stem.lower().replace('-', '_').replace(' ', '_')
    stem = re.sub(r'(?<![a-z0-9])(?:\d+k|\d{3,5}|ogl|opengl)(?![a-z0-9])', '', stem)
    # Fallout short suffixes are unambiguous only for DDS files.
    match = re.fullmatch(r'(.+)_([dnsg])', stem) if path.suffix.lower()=='.dds' else None
    if match:
        return match[1], {'d':'color','n':'normal_dx','s':'smoothspec','g':'emissive'}[match[2]]
    if re.search(r'(?:^|_)(?:orm|arm|rma|msn|env|cube|cubemap|palette|wrinkles)(?:_|$)', stem):
        return None
    for alias in ALIASES['normal_dx']:
        match = re.search(r'(?<![a-z0-9])'+alias+r'(?![a-z0-9])', stem)
        if match:
            return (stem[:match.start()]+stem[match.end():]).strip('_') or path.parent.name, 'normal_dx'
    for role, aliases in ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            match = re.search(r'(?<![a-z0-9])'+alias+r'(?![a-z0-9])', stem)
            if match:
                return (stem[:match.start()] + stem[match.end():]).strip('_') or path.parent.name, role
    return stem.strip('_'), 'color'

def discover(directory, recursive=True):
    root = Path(directory).expanduser()
    if not root.is_dir():
        raise ValueError('Choose an existing texture folder, then click Scan folder.')
    groups = {}
    warnings = []
    paths = root.rglob('*') if recursive else root.glob('*')
    # Sort to make duplicates and scan results stable across platforms.
    for path in sorted((p for p in paths if p.suffix.lower() in EXTENSIONS and p.is_file()), key=lambda p: str(p).lower()):
        parsed = classify(path)
        if parsed is None:
            warnings.append('Skipped specialized/unsupported packed map: '+path.name)
            continue
        family, role = parsed
        key = (str(path.parent.relative_to(root)), family)
        record = groups.setdefault(key, {'name': family, 'folder': key[0], 'maps': {}})
        if role in record['maps']:
            warnings.append('Duplicate '+role+' for '+family+'; kept '+Path(record['maps'][role]).name)
        else:
            record['maps'][role] = str(path.resolve())
    return [r for r in groups.values() if any(r['maps'].get(k) for k in ('color','opacity','emissive'))], warnings
