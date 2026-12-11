"""Name DLL frames in a CERemake folded profile from the DLL's PDB (dbghelp), self and inclusive.
usage: dll_symbols.py PROFILE DLL_PATH [TOP] [THREAD_SUBSTRING]
Prints self samples (DLL frame is the leaf, or the innermost frame of that DLL above a system
leaf) and inclusive samples per function of DLL_PATH."""
import collections, ctypes, re, sys
from ctypes import wintypes
from pathlib import Path

prof, dll = sys.argv[1], Path(sys.argv[2]).resolve()
top = int(sys.argv[3]) if len(sys.argv) > 3 else 30
only = sys.argv[4] if len(sys.argv) > 4 else ''
name = dll.name
BASE = 0x10000000

dbg = ctypes.WinDLL('dbghelp', use_last_error=True)
dbg.SymInitializeW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.BOOL]
dbg.SymLoadModuleExW.restype = ctypes.c_uint64
dbg.SymLoadModuleExW.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_uint64, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


class SYMBOL_INFOW(ctypes.Structure):
    _fields_ = [('SizeOfStruct', wintypes.ULONG), ('TypeIndex', wintypes.ULONG), ('Reserved', ctypes.c_uint64 * 2), ('Index', wintypes.ULONG),
                ('Size', wintypes.ULONG), ('ModBase', ctypes.c_uint64), ('Flags', wintypes.ULONG), ('Value', ctypes.c_uint64),
                ('Address', ctypes.c_uint64), ('Register', wintypes.ULONG), ('Scope', wintypes.ULONG), ('Tag', wintypes.ULONG),
                ('NameLen', wintypes.ULONG), ('MaxNameLen', wintypes.ULONG), ('Name', wintypes.WCHAR * 1024)]


dbg.SymFromAddrW.argtypes = [wintypes.HANDLE, ctypes.c_uint64, ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(SYMBOL_INFOW)]
proc = wintypes.HANDLE(0x1234)
dbg.SymSetOptions(0x2)  # undecorated names
dbg.SymInitializeW(proc, str(dll.parent), False)
if not dbg.SymLoadModuleExW(proc, None, str(dll), None, BASE, 0, None, 0):
    sys.exit(f'could not load {dll}')
cache = {}


def sym(rva):
    if rva not in cache:
        info = SYMBOL_INFOW(); info.SizeOfStruct = 88; info.MaxNameLen = 1024; disp = ctypes.c_uint64()
        cache[rva] = info.Name if dbg.SymFromAddrW(proc, BASE + rva, ctypes.byref(disp), ctypes.byref(info)) else f'+{rva:X}'
    return cache[rva]


selfc, incl, callers = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter)
total = 0
pattern = re.compile(re.escape(name) + r'\+([0-9A-Fa-f]+)')
for line in open(prof, encoding='utf-8', errors='replace'):
    stack, _, count = line.rstrip().rpartition(' ')
    if not count.isdigit() or (only and only not in stack.split(';', 1)[0]):
        continue
    count = int(count); total += count
    frames = stack.split(';')
    ours = [(i, sym(int(m.group(1), 16))) for i, f in enumerate(frames) for m in [pattern.search(f)] if m]
    if not ours:
        continue
    for fn in {s for _, s in ours}:
        incl[fn] += count
    i, fn = ours[-1]
    if all(not f.startswith(('Fallout4', 'CERemake')) for f in frames[i + 1:]):
        selfc[fn] += count
        outer = next((f for f in reversed(frames[:ours[0][0]]) if f.startswith('Fallout4')), '?')
        callers[fn][outer] += count
print(f'{total} samples in profile; {sum(selfc.values())} self in {name}')
print('-- self (innermost', name, 'frame, only system frames below)')
for fn, c in selfc.most_common(top):
    print(f'{c:6d}  {fn}   <- ' + ', '.join(f'{k} {v}' for k, v in callers[fn].most_common(3)))
print('-- inclusive')
for fn, c in incl.most_common(top):
    print(f'{c:6d}  {fn}')
