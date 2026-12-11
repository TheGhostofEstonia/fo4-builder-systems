"""Byte-level edits of selected NIF fields, for files nifgen cannot rewrite byte-exactly (effects)."""
import io
import math
import struct


class NifPatch:
    """Collect field edits against the original bytes, then apply them and fix the block-size table."""

    def __init__(self, codec, raw):
        self.raw = raw
        self.doc = codec.from_stream(io.BytesIO(raw))
        self.sizes = list(map(int, self.doc.block_size))
        self.index = {id(b): i for i, b in enumerate(self.doc.blocks)}
        self.edits = {}

    def blocks(self, kind):
        return [b for b in self.doc.blocks if type(b).__name__ == kind]

    def _field(self, obj, name):
        # Same walk as the Effect Workshop: serialized offset and length of one field.
        at = obj.io_start
        for key, typ, args, _ in obj._get_filtered_attribute_list(obj, include_abstract=False):
            length = typ.get_size(getattr(obj, key), self.doc, *args)
            if key == name:
                return at, length
            at += length
        raise ValueError(f'{type(obj).__name__} has no field {name}')

    def put(self, owner, obj, name, new):
        """Replace field `name` of `obj` (inside block `owner`) with the encoded bytes `new`."""
        at, length = self._field(obj, name)
        i = self.index[id(owner)]
        if at in self.edits:
            raise ValueError('Field edited twice: ' + name)
        self.sizes[i] += len(new) - length
        self.edits[at] = (length, new)

    def float(self, owner, obj, name, value):
        if not math.isfinite(value):
            raise ValueError('Non-finite NIF value for ' + name)
        self.put(owner, obj, name, struct.pack('<f', value))

    def color(self, owner, obj, rgb):
        for channel, value in zip('rgb', rgb):
            self.float(owner, obj, channel, value)

    def text(self, owner, obj, name, value):
        data = value.encode('ascii')
        self.put(owner, obj, name, struct.pack('<I', len(data)) + data)

    def save(self):
        doc = self.doc
        at, length = self._field(doc, 'block_size')
        edits = dict(self.edits)
        edits[at] = (length, struct.pack(f'<{len(self.sizes)}I', *self.sizes))
        out = bytearray(self.raw)
        for at, (length, new) in sorted(edits.items(), reverse=True):
            out[at:at + length] = new
        check = type(doc).from_stream(io.BytesIO(out))
        if [type(b).__name__ for b in check.blocks] != [type(b).__name__ for b in doc.blocks]:
            raise ValueError('NIF graph changed during patching.')
        return bytes(out)
