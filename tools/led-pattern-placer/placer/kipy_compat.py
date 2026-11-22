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
from kipy.proto.common.types.base_types_pb2 import KIID


def _field1_bytes(data: bytes) -> bytes:
    """Raw payload of field 1 if it is length-delimited (every KiCad board item's id)."""
    if data[:1] != b"\x0a":
        return b""
    try:
        n, pos = _DecodeVarint(data, 1)
    except Exception:
        return b""
    return data[pos:pos + n]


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
