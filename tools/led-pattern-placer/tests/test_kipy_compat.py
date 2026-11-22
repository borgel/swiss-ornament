"""kipy 0.8.0 can't unpack item types newer than it (KiCad 10's footprint reference
point); the compat shim must let those footprints load and round-trip unchanged."""
from google.protobuf.any_pb2 import Any

from kipy import board as kboard
from kipy import board_types
from kipy.proto.board import board_types_pb2

from placer import kipy_compat

POINT_URL = "type.googleapis.com/kiapi.board.types.ReferencePoint"


def _footprint_any_with_unknown_item() -> Any:
    fp = board_types_pb2.FootprintInstance()
    fp.id.value = "fp-1"
    pad = Any()
    pad.Pack(board_types_pb2.Pad())
    unknown = Any(type_url=POINT_URL, value=b"\x0a\x03abc")
    fp.definition.items.extend([pad, unknown])
    msg = Any()
    msg.Pack(fp)
    return msg


def test_footprint_with_unknown_item_unwraps():
    kipy_compat.install()
    fp = kboard.unwrap(_footprint_any_with_unknown_item())
    assert isinstance(fp, board_types.FootprintInstance)
    assert fp.id.value == "fp-1"


def test_unknown_item_survives_repack_unchanged():
    kipy_compat.install()
    fp = board_types.unwrap(_footprint_any_with_unknown_item())
    items = list(fp.proto.definition.items)  # .proto repacks the definition
    assert [i.type_url for i in items] == [
        "type.googleapis.com/kiapi.board.types.Pad",
        POINT_URL,
    ]
    assert items[1].value == b"\x0a\x03abc"


def test_top_level_unknown_item_is_opaque():
    kipy_compat.install()
    item = kboard.unwrap(Any(type_url=POINT_URL, value=b""))
    assert isinstance(item, kipy_compat.OpaqueItem)


def test_install_is_idempotent():
    kipy_compat.install()
    kipy_compat.install()
    fp = kboard.unwrap(_footprint_any_with_unknown_item())
    assert len(list(fp.proto.definition.items)) == 2


def test_opaque_item_exposes_its_id_and_passes_kipy_selection_checks():
    kipy_compat.install()
    msg = Any(type_url=POINT_URL, value=_point_bytes("abcd1234") + b"\x10\x2b")
    item = kboard.unwrap(msg)
    assert item.id.value == "abcd1234"
    # kipy's get_selection runs every item through this and asserts BoardItem
    assert kboard.Board._to_concrete_items(None, [item]) == [item]


def test_opaque_item_without_id_field_has_empty_id():
    kipy_compat.install()
    assert kboard.unwrap(Any(type_url=POINT_URL, value=b"\x10\x2b")).id.value == ""


def _point_bytes(uid):
    from kipy.proto.common.types.base_types_pb2 import KIID
    inner = KIID(value=uid).SerializeToString()
    return b"\x0a" + bytes([len(inner)]) + inner
