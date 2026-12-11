"""Add the 2.13 notes to USER_GUIDE.txt and write MASK_MEMORY_GUIDE.txt (CRLF, like the other guides)."""
from pathlib import Path

ADDON = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
guide = ADDON / 'USER_GUIDE.txt'
text = guide.read_bytes().decode('utf-8')
assert '\r\n' in text
if '2.13: ' not in text:
    head, rest = text.split('\r\n', 1)
    assert head.startswith('TEXTURE WORKSHOP ')
    entry = ('2.13: Texture memory. Painted masks were most of a scene\'s texture memory (one RGBA image per\r\n'
             'layer per material slot). Texture memory > Optimize painted masks shrinks each mask to the\r\n'
             'smallest size that looks the same on the faces that use it, makes flat masks tiny and bypasses\r\n'
             'empty layers. Backups are kept; painting restores full size. New paint canvas defaults to Auto,\r\n'
             'which sizes masks from surface area (Texel size). See MASK_MEMORY_GUIDE.txt.\r\n\r\n')
    text = 'TEXTURE WORKSHOP 2.13.0 | Blender 5.x\r\n\r\n' + entry + rest.lstrip('\r\n')
    old = 'New paint canvas controls the resolution of new masks only. Source maps keep their\r\n'
    assert old in text
    text = text.replace(old, 'New paint canvas controls the resolution of new masks only (Auto: from surface area\r\n'
                             'and Texel size, 256-4096 px). Source maps keep their\r\n')
    guide.write_bytes(text.encode('utf-8'))

MASK = """TEXTURE WORKSHOP 2.13 - TEXTURE MEMORY

WHERE THE MEMORY GOES
Every painted layer owns one coverage mask per material slot. Masks are stored as RGBA images,
so a 4K mask costs 64 MB of GPU memory and a 2K mask 16 MB, whatever it shows. Source texture
sets are shared and loaded once. In a weathered 100-part vehicle the masks were about 90 percent
of all texture memory (3.4 GB masks, 0.36 GB source maps).

OPTIMIZE PAINTED MASKS (Texture Lab > Texture memory)
For each mask the optimizer:
- finds the texels its faces can sample (all slots and objects that use it, modifiers included);
- fills the unused texels from nearby visible ones, so smaller images never bleed across seams;
- halves the image while linear filtering reproduces it within the tolerance on those texels
  (99th percentile of the change, measured in 8-bit steps; tighter when Mask levels stretch
  values or layer opacity is above 1);
- stores flat masks as a small constant image (Smallest mask, default 32 px);
- bypasses layers whose mask is empty, so Cycles and EEVEE skip their texture lookups.
Noisy or sharp masks keep their resolution; nothing is reduced past the tolerance.

Scope: Selected objects measures masks on every object that uses them, not only the selection.
Keep full-resolution backups (default) stores packed copies with a fake user. They cost file
space but no GPU memory, and Restore full-resolution masks returns pixels exactly.
Delete mask backups frees that file space; later restores are then resampled.
Image pixel changes are not part of Blender's undo; use Restore instead of Ctrl+Z.

PAINTING AFTER OPTIMIZING
Paint, Erase and Paint existing layer restore the layer's full canvas before the brush starts.
Rebuilding paint UVs restores the object's masks first, so coverage transfers at full size.
New slot masks are created at the painting size, not the optimized size.

AUTO CANVAS
New paint canvas > Auto picks a power-of-two size (256-4096) from the object's surface area and
paint UV fill to reach Texel size (default 2 mm per pixel). Small parts no longer get 2K masks;
large panels still get 4K. Fixed 1K/2K/4K choices are unchanged.

OTHER COSTS TO WATCH
- Box projection on image nodes samples each map three times; prefer UV mapping where seams allow.
- Cubic mask interpolation costs more than Linear in Cycles; Linear is fine at adequate size.
- Material Preview keeps its own GPU copy of every texture; switch the viewport to Solid before
  large GPU renders.
"""
(ADDON / 'MASK_MEMORY_GUIDE.txt').write_bytes(MASK.replace('\n', '\r\n').encode('utf-8'))
print('guides updated')
