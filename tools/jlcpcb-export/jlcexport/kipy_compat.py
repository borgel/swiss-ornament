"""Let kipy 0.8.0 cope with item types newer than it.

KiCad 10 footprints can contain a reference point (`(point ...)`), which kipy 0.8.0 has
no wrapper for: unwrapping any footprint that holds one raises NotImplementedError, so
reading the selection or the board's footprints fails. This shim keeps such items as
opaque raw protobufs and writes them back byte-for-byte when a footprint is repacked
(update_items sends the whole footprint definition, so dropping them would delete them
from the board).
"""
from __future__ import annotations

from google.protobuf.any_pb2 import Any
from google.protobuf.internal.decoder import _DecodeVarint
from kipy import board as _board
from kipy import board_types as _bt
from kipy.geometry import Angle, Vector2
from kipy.proto.common.types.base_types_pb2 import KIID
from kipy.proto.common.types.base_types_pb2 import Vector2 as _V2Proto

POINT_URL = "type.googleapis.com/kiapi.board.types.ReferencePoint"
_POINT_POS_FIELD = 3  # KiCad 10 ReferencePoint: 1 id, 2 layer, 3 position (absolute nm), ...


def _field1_bytes(data: bytes) -> bytes:
    """Raw payload of field 1 if it is length-delimited (every KiCad board item's id)."""
    if data[:1] != b"\x0a":
        return b""
    try:
        n, pos = _DecodeVarint(data, 1)
    except Exception:
        return b""
    return data[pos:pos + n]


def _fields(data: bytes):
    """Split a serialized message into (field number, raw bytes incl. tag) at wire level."""
    out, pos = [], 0
    while pos < len(data):
        start = pos
        tag, pos = _DecodeVarint(data, pos)
        num, wt = tag >> 3, tag & 7
        if wt == 0:
            _, pos = _DecodeVarint(data, pos)
        elif wt == 1:
            pos += 8
        elif wt == 2:
            n, pos = _DecodeVarint(data, pos)
            pos += n
        elif wt == 5:
            pos += 4
        else:
            raise ValueError(f"unsupported wire type {wt}")
        if pos > len(data):
            raise ValueError("truncated message")
        out.append((num, data[start:pos]))
    return out


def _payload(raw_field: bytes) -> bytes:
    _, pos = _DecodeVarint(raw_field, 0)
    _, pos = _DecodeVarint(raw_field, pos)
    return raw_field[pos:]


def read_point_position(data: bytes):
    """(x_nm, y_nm) of a serialized ReferencePoint, or None."""
    for num, raw in _fields(data):
        if num == _POINT_POS_FIELD:
            v = _V2Proto()
            v.ParseFromString(_payload(raw))
            return v.x_nm, v.y_nm
    return None


def _with_point_position(data: bytes, x_nm: int, y_nm: int) -> bytes:
    body = _V2Proto(x_nm=x_nm, y_nm=y_nm).SerializeToString()
    tag = bytes([(_POINT_POS_FIELD << 3) | 2])
    new = tag + _EncodeVarint(len(body)) + body
    return b"".join(new if num == _POINT_POS_FIELD else raw for num, raw in _fields(data))


def _EncodeVarint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


class OpaqueItem(_bt.BoardItem):
    """An item kipy can't decode; carries the original Any untouched.

    It is a BoardItem so kipy's selection code accepts it, and exposes the item's id
    (field 1 of every KiCad board item) so it can be passed to id-based calls such as
    get_item_bounding_box.
    """

    def __init__(self, raw: Any):
        self.raw = Any()
        self.raw.CopyFrom(raw)
        self._id = KIID()
        try:
            self._id.ParseFromString(_field1_bytes(raw.value))
        except Exception:
            self._id = KIID()

    @property
    def proto(self):
        return self.raw

    @property
    def id(self) -> KIID:
        return self._id

    @property
    def type_url(self) -> str:
        return self.raw.type_url

    @property
    def movable(self) -> bool:
        """True if the shim knows where this item is (and so can move it with its footprint)."""
        if self.type_url != POINT_URL:
            return False
        try:
            return read_point_position(self.raw.value) is not None
        except ValueError:
            return False

    def transform(self, fn) -> None:
        """Apply fn(Vector2) -> Vector2 to the item's position (movable items only)."""
        if not self.movable:
            return
        x, y = read_point_position(self.raw.value)
        v = fn(Vector2.from_xy(x, y))
        self.raw.value = _with_point_position(self.raw.value, v.x, v.y)

    def __repr__(self) -> str:
        return f"OpaqueItem({self.type_url})"


def install() -> None:
    if getattr(_bt.unwrap, "_led_placer_compat", False):
        return
    original = _bt.unwrap

    def unwrap(message: Any):
        try:
            return original(message)
        except NotImplementedError:
            return OpaqueItem(message)

    unwrap._led_placer_compat = True
    # board.py imported unwrap by name, so patch both module globals.
    _bt.unwrap = unwrap
    _board.unwrap = unwrap

    def _pack(self):
        del self._proto.items[:]
        for item in self._unwrapped_items:
            if isinstance(item, OpaqueItem):
                self._proto.items.append(item.raw)
            else:
                a = Any()
                a.Pack(item.proto)
                self._proto.items.append(a)

    _bt.Footprint._pack = _pack

    # kipy's FootprintInstance position/orientation setters move the children they know
    # (fields, pads, text, zones, shapes). The orientation setter also *rebuilds* the
    # child list from those types only, dropping anything else (reference points, 3D
    # models), which update_items would then delete from the board. Keep those items and
    # move reference points along with the footprint.
    handled = (_bt.Field, _bt.Pad, _bt.BoardText, _bt.Zone, _bt.BoardShape)
    FI = _bt.FootprintInstance
    pos_prop, orient_prop = FI.position, FI.orientation

    def others(fp):
        return [i for i in fp.definition.items if not isinstance(i, handled)]

    def set_position(self, position):
        delta = position - self.position
        pos_prop.fset(self, position)
        for item in others(self):
            if isinstance(item, OpaqueItem):
                item.transform(lambda v: v + delta)

    def set_orientation(self, orientation):
        kept = others(self)
        old, center = self.orientation, self.position
        orient_prop.fset(self, orientation)
        delta = self.orientation - old
        present = {id(i) for i in self.definition.items}
        missing = [i for i in kept if id(i) not in present]
        for item in kept:
            if isinstance(item, OpaqueItem):
                item.transform(lambda v: v.rotate(delta, center))
        if missing:
            self.definition.items = list(self.definition.items) + missing

    FI.position = property(pos_prop.fget, set_position, doc=pos_prop.__doc__)
    FI.orientation = property(orient_prop.fget, set_orientation, doc=orient_prop.__doc__)
