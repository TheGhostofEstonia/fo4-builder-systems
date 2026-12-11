"""Encode Creation Kit cue properties for a button or a placed reference."""
import math
import struct
from train_runtime import wstring


def bindings(properties, script_name='UPTFXTimedCue'):
    payload = struct.pack('<3H',6,2,1)+wstring(script_name)+struct.pack('<BH',0,len(properties))
    for name, kind, values in properties:
        if len(values)>128:
            raise ValueError('A cue supports up to 128 steps.')
        payload += wstring(name)+bytes((kind,1))+struct.pack('<I',len(values))
        if kind==11:
            payload += b''.join(struct.pack('<HhI',0,-1,v) for v in values)
        elif kind==14:
            if any(not math.isfinite(v) or v<0 for v in values):
                raise ValueError('Step timings must be finite and nonnegative.')
            payload += b''.join(struct.pack('<f',v) for v in values)
        else:
            raise ValueError('Expected an object or float array.')
    return payload


def sequence(steps, markers=None, starts=None):
    if not steps or len({s[0] for s in steps})!=len(steps):
        raise ValueError('Empty cue or two effects have the same cue order.')
    rows=sorted(steps)
    mixed=starts is not None or any(duration is not None for _,_,_,duration in rows)
    props=[('Effects' if mixed else 'Bursts',11,[s[1] for s in rows]),
           ('Delays',14,[s[2] for s in rows])]
    if mixed:
        props.append(('Durations',14,[s[3] if s[3] is not None else 0 for s in rows]))
    if starts is not None:
        if len(starts)!=len(rows) or any(t is None for t in starts) or list(starts)!=sorted(starts):
            raise ValueError('Set a timeline start for every cue step, in nondecreasing cue order.')
        props.append(('Starts',14,starts))
    if markers is not None:
        if len(markers)!=len(rows):
            raise ValueError('Supply one marker slot per ordered effect.')
        props.append(('Markers',11,markers))
    return bindings(props)
