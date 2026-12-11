"""Exact private-worker CK137 PreVis position-format repair.

Only the PreVis phase applies this patch. Original game/editor bytes are never
modified. The original profile-derived image must be reconstructible exactly.
"""
import ctypes as C
import hashlib
import os
from pathlib import Path
import struct

from . import GAME, ROOT
from .build_incremental import read_json, save
from .build_native_worker import CK_SHA256, plain_path, sha256, ReadGuard

SPEC = ROOT.parent/'native/worker/previs-shared-rebuild-patch-v2.json'
SPEC_SHA256 = 'ff8dddf4a29810818022dbba42b80ba9be2e1091a95a64790a75dde84c5268ec'
PATCH_SIZE = 168
PATCH_RVA = 0x2C2C05A
PATCH_FILE_OFFSET = 0x2C2B65A
PATCH_RESUME_RVA = 0x2C2C102
CPU = ROOT.parent/'native/worker/previs_copy_cpu.dll'
CPU_SHA256 = 'abcb0e543389f8ce2b78df381566231150b2ce3ae75448b15d4f331bfdaba4a3'


def shared_position_format(path):
    """Select from PSG source records, never the aggregate shape descriptor.

    CK marks the reconstructed aggregate full precision even for half sources.
    The v2 patch then copies half words as floats. Keep native half decoding for
    homogeneous half streams; mixed source formats have no proven repair path.
    """
    path = Path(path)
    with path.open('rb') as stream:
        header = stream.read(8)
        if len(header) != 8 or header[:4] != b'bpsg':
            raise ValueError('Expected native PSG source record table')
        count, = struct.unpack_from('<I', header, 4)
        if not 1 <= count <= 100000:
            raise ValueError('Unsupported PSG source record count')
        table = stream.read(count * 20)
        if len(table) != count * 20:
            raise ValueError('Truncated PSG source record table')
        payload_size = os.fstat(stream.fileno()).st_size - 8 - len(table)
    formats, ranges = set(), []
    for offset, desc, vertices, indices in struct.iter_unpack('<IQII', table):
        flags, stride = (desc >> 44) & 0xfff, (desc & 15) * 4
        full = bool(flags & 0x400)
        if not flags & 1 or stride < (16 if full else 8) or not vertices or not indices or indices % 3:
            raise ValueError('Unsupported PSG source position layout')
        size = vertices * stride + indices * 2
        ranges.append((offset, offset + size))
        formats.add('float32' if full else 'half16')
    end = 0
    for start, stop in sorted(ranges):
        if start != end or stop > payload_size:
            raise ValueError('Unsupported PSG source payload ranges')
        end = stop
    if end != payload_size:
        raise ValueError('Unexpected trailing PSG source payload')
    if len(formats) != 1:
        raise ValueError('Mixed half/full PSG sources have no verified PreVis repair path')
    return formats.pop()


def spec_and_capabilities():
    with ReadGuard(SPEC), ReadGuard(CPU):
        if sha256(SPEC) != SPEC_SHA256 or sha256(CPU) != CPU_SHA256:
            raise ValueError('Accepted PreVis patch/capability helper changed')
        spec = read_json(SPEC)
        if (spec['exact_original_image_sha256'] != CK_SHA256 or spec['size'] != PATCH_SIZE or
                spec['rva'] != PATCH_RVA or spec['file_offset'] != PATCH_FILE_OFFSET or
                spec['resume_rva'] != PATCH_RESUME_RVA or
                spec['cpu']['required_mask'] != 31 or spec['cpu']['sha256'] != CPU_SHA256):
            raise ValueError('Unsupported PreVis patch specification')
        dll = C.WinDLL(str(CPU))
        try:
            query = dll.CKW_PreVisCopyCapabilities
            query.argtypes, query.restype = [], C.c_uint32
            capabilities = query()
        finally:
            kernel = C.WinDLL('kernel32', use_last_error=True)
            kernel.FreeLibrary.argtypes = [C.c_void_p]
            kernel.FreeLibrary.restype = C.c_int
            if not kernel.FreeLibrary(dll._handle):
                raise C.WinError(C.get_last_error())
        if capabilities != 31:
            raise ValueError('PreVis repair requires SSE4.1/F16C/AVX/OSXSAVE and active XMM/YMM OS state')
    return spec, capabilities


def site_offset(raw, spec):
    pe, = struct.unpack_from('<I', raw, 0x3c)
    if raw[:2] != b'MZ' or raw[pe:pe+4] != b'PE\0\0':
        raise ValueError('Expected native CK PE image')
    machine, count = struct.unpack_from('<HH', raw, pe+4)
    optional, = struct.unpack_from('<H', raw, pe+20)
    if machine != 0x8664:
        raise ValueError('Expected AMD64 CK image')
    for i in range(count):
        _, address, size, offset = struct.unpack_from('<IIII', raw, pe+24+optional+40*i+8)
        if address <= spec['rva'] and spec['rva']+spec['size'] <= address+size:
            result = offset+spec['rva']-address
            if result != spec['file_offset']:
                raise ValueError('Patch RVA and raw section offset disagree')
            return result
    raise ValueError('Patch is not fully within a raw PE section')


def _host(plan_path):
    plan_path = plain_path(plan_path)
    plan = read_json(plan_path)
    host, game = plain_path(plan['host']), plain_path(GAME)
    if host == game or host.is_relative_to(game) or plan_path != host/'worker-plan.json':
        raise ValueError('PreVis repair only applies to a private prepared host')
    executable = plain_path(host/'CreationKit.exe')
    if os.path.samefile(executable, game/'CreationKit.exe'):
        raise ValueError('Private executable aliases the installed editor')
    if plan['profile']['original_sha256'] != CK_SHA256:
        raise ValueError('Worker did not originate from the exact researched CK137')
    return plan, host, executable


def checked_previs_geometry_patch(plan_path):
    """Return checked repair provenance, or None for the exact unpatched image."""
    plan, host, executable = _host(plan_path)
    receipt_path = host/'previs-geometry-patch.json'
    raw = executable.read_bytes()
    current = hashlib.sha256(raw).hexdigest()
    original = plan['profile']['derived_sha256']
    if not receipt_path.exists():
        if current != original:
            raise ValueError('Worker image changed without a PreVis repair receipt')
        return None
    plugin = plan['command'][1].split(':', 1)[1]
    if shared_position_format(host/'Data'/(Path(plugin).stem+' - Geometry.psg')) != 'float32':
        raise ValueError('Full-precision PreVis patch cannot decode half PSG sources; preserve this failed host')
    receipt = read_json(receipt_path)
    spec, capabilities = spec_and_capabilities()
    at = site_offset(raw, spec)
    expected, replacement = bytes.fromhex(spec['expected_hex']), bytes.fromhex(spec['replacement_hex'])
    if len(expected) != PATCH_SIZE or len(replacement) != PATCH_SIZE or raw[at:at+PATCH_SIZE] != replacement:
        raise ValueError('Active PreVis patch bytes differ from the accepted repair')
    reconstructed = raw[:at]+expected+raw[at+PATCH_SIZE:]
    if (hashlib.sha256(reconstructed).hexdigest() != original or receipt['original_profile_sha256'] != original or
            receipt['patched_sha256'] != current or receipt['spec_sha256'] != SPEC_SHA256 or
            receipt['cpu_sha256'] != CPU_SHA256 or receipt['capabilities'] != capabilities or
            receipt['size'] != PATCH_SIZE or receipt['rva'] != PATCH_RVA or
            receipt['expected_hex'] != spec['expected_hex'] or
            receipt['replacement_hex'] != spec['replacement_hex'] or
            receipt['original_image_sha256'] != CK_SHA256 or receipt['command'] != '-GeneratePreVisData'):
        raise ValueError('PreVis repair provenance or exact reconstructed image differs')
    return {'path': str(receipt_path), 'sha256': sha256(receipt_path),
        'current_executable_sha256': current, 'original_profile_sha256': original,
        'spec_sha256': SPEC_SHA256, 'cpu_sha256': CPU_SHA256, 'capabilities': capabilities}


def apply_for_previs(plan_path, command):
    plan, host, executable = _host(plan_path)
    plugin = plan['command'][1].split(':', 1)[1]
    if command != '-GeneratePreVisData:'+plugin:
        raise ValueError('Geometry repair is restricted to the exact native PreVis command')
    if checked_previs_geometry_patch(plan_path) is not None:
        raise ValueError('PreVis image already patched; preserve the existing phase attempt')
    if shared_position_format(host/'Data'/(Path(plugin).stem+' - Geometry.psg')) == 'half16':
        return None  # Exact original private image was verified above.
    spec, capabilities = spec_and_capabilities()
    with ReadGuard(executable):
        raw = executable.read_bytes()
        if hashlib.sha256(raw).hexdigest() != plan['profile']['derived_sha256']:
            raise ValueError('Expected the exact import-only private CK image')
        at = site_offset(raw, spec)
        expected, replacement = bytes.fromhex(spec['expected_hex']), bytes.fromhex(spec['replacement_hex'])
        if raw[at:at+PATCH_SIZE] != expected or len(expected) != PATCH_SIZE or len(replacement) != PATCH_SIZE:
            raise ValueError('Native CK PreVis site does not match the researched bytes')
        patched = raw[:at]+replacement+raw[at+PATCH_SIZE:]
    temporary = host/'CreationKit.previs-tmp'
    with temporary.open('xb') as stream:
        stream.write(patched)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, executable)
    receipt = {'schema': 1, 'command': '-GeneratePreVisData', 'host': str(host),
        'original_image_sha256': CK_SHA256, 'original_profile_sha256': plan['profile']['derived_sha256'],
        'patched_sha256': hashlib.sha256(patched).hexdigest(), 'spec': str(SPEC), 'spec_sha256': SPEC_SHA256,
        'cpu': str(CPU), 'cpu_sha256': CPU_SHA256, 'capabilities': capabilities,
        'rva': spec['rva'], 'size': PATCH_SIZE, 'expected_hex': spec['expected_hex'],
        'replacement_hex': spec['replacement_hex'], 'installed_editor_changed': False}
    save(host/'previs-geometry-patch.json', receipt)
    return checked_previs_geometry_patch(plan_path)
