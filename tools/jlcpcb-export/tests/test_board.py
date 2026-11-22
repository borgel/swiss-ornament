import pytest
from google.protobuf.any_pb2 import Any
from kipy.board_types import BoardSegment, BoardShape, Field, FootprintInstance, Pad
from kipy.geometry import Angle, Vector2
from kipy.proto.board import board_types_pb2 as bt
from kipy.proto.board.board_types_pb2 import BoardLayer

from jlcexport.board import BoardAdapter, part_from_footprint

MM = 1_000_000


def pad(x, y, w=1.0, h=2.0, kind=bt.PT_SMD, angle=0.0):
    p = Pad()
    p.proto.type = kind
    p.position = Vector2.from_xy_mm(x, y)
    layer = p.proto.pad_stack.copper_layers.add()
    layer.size.x_nm, layer.size.y_nm = int(w * MM), int(h * MM)
    p.proto.pad_stack.angle.value_degrees = angle
    return p


def field(name, value):
    f = Field()
    f._proto.name = name
    f.text.value = value
    return f


def courtyard_seg(x1, y1, x2, y2, back=False):
    s = BoardSegment()
    s.start, s.end = Vector2.from_xy_mm(x1, y1), Vector2.from_xy_mm(x2, y2)
    s.layer = BoardLayer.BL_B_CrtYd if back else BoardLayer.BL_F_CrtYd
    return s


def fp(ref="R1", value="10k", name="R_0603_1608Metric", x=10.0, y=20.0, o=0.0, back=False,
       items=(), style=bt.FMS_SMD, **attrs):
    f = FootprintInstance()
    f.reference_field.text.value = ref
    f.value_field.text.value = value
    f.definition.id.name = name
    f.position = Vector2.from_xy_mm(x, y)
    f.orientation = Angle.from_degrees(o)
    f.layer = BoardLayer.BL_B_Cu if back else BoardLayer.BL_F_Cu
    f.attributes.mounting_style = style
    for k, v in attrs.items():
        setattr(f.attributes, k, v)
    f.definition.items = list(items)
    return f


def test_basic_fields_and_geometry():
    p = part_from_footprint(fp(o=90, back=True, items=[field("LCSC", "C25804"), pad(10, 20)]))
    assert (p.ref, p.value, p.footprint) == ("R1", "10k", "R_0603_1608Metric")
    assert (p.x, p.y, p.angle, p.side) == (10.0, 20.0, 90.0, "bottom")
    assert p.fields["LCSC"] == "C25804" and not p.tht and p.has_pads
    assert sorted(p.pads) == [(9.5, 19.0), (9.5, 21.0), (10.5, 19.0), (10.5, 21.0)]


def test_rotated_pad_corners():
    p = part_from_footprint(fp(items=[pad(0, 0, w=2.0, h=0.0, angle=90)]))
    assert sorted((round(x, 9) + 0.0, round(y, 9) + 0.0) for x, y in p.pads) == [(0.0, -1.0), (0.0, -1.0), (0.0, 1.0), (0.0, 1.0)]


def test_npth_pads_ignored_and_tht_detection():
    p = part_from_footprint(fp(items=[pad(0, 0, kind=bt.PT_NPTH)], style=bt.FMS_UNSPECIFIED))
    assert p.pads == [] and not p.tht and p.has_pads
    assert part_from_footprint(fp(items=[pad(0, 0, kind=bt.PT_PTH)], style=bt.FMS_UNSPECIFIED)).tht
    assert part_from_footprint(fp(items=[pad(0, 0)], style=bt.FMS_THROUGH_HOLE)).tht
    assert not part_from_footprint(fp(items=[pad(0, 0, kind=bt.PT_PTH)], style=bt.FMS_SMD)).tht
    assert not part_from_footprint(fp(items=[])).has_pads


def test_attributes():
    p = part_from_footprint(fp(do_not_populate=True, exclude_from_bill_of_materials=True,
                               exclude_from_position_files=True, items=[pad(0, 0)]))
    assert p.dnp and p.no_bom and p.no_pos


def test_courtyard_points_on_the_part_side_only():
    items = [pad(0, 0), courtyard_seg(0, 0, 4, 2), courtyard_seg(9, 9, 9, 9, back=True)]
    assert part_from_footprint(fp(items=items)).courtyard == [(0.0, 0.0), (4.0, 2.0)]


class FakeProject:
    path = "/proj"


class FakeBoard:
    name = "orn.kicad_pcb"

    def __init__(self, fps):
        self.fps = fps
        self.saved = False

    def get_footprints(self):
        return self.fps

    def get_project(self):
        return FakeProject()

    def save(self):
        self.saved = True

    def get_copper_layer_count(self):
        return 4

    def get_origin(self, kind):
        return Vector2.from_xy_mm(5, 6)


def test_adapter():
    b = FakeBoard([fp(items=[pad(0, 0)])])
    a = BoardAdapter(b)
    assert str(a.board_file()) == "/proj/orn.kicad_pcb"
    assert a.copper_count() == 4 and a.drill_origin() == (5.0, 6.0)
    assert [p.ref for p in a.parts()] == ["R1"]
    a.save()
    assert b.saved


def test_footprint_with_kicad10_reference_point_reads():
    from kipy import board_types

    from jlcexport import kipy_compat

    kipy_compat.install()
    msg = bt.FootprintInstance()
    msg.reference_field.text.text.text = "D1"
    padany = Any()
    padany.Pack(bt.Pad())
    msg.definition.items.extend([padany, Any(type_url="type.googleapis.com/kiapi.board.types.ReferencePoint",
                                             value=b"\x0a\x03abc")])
    wrapped = Any()
    wrapped.Pack(msg)
    p = part_from_footprint(board_types.unwrap(wrapped))
    assert p.ref == "D1" and p.has_pads


def test_generic_board_shapes_in_footprints_are_read():
    # footprint children arrive as plain BoardShape, not BoardSegment
    generic = BoardShape(courtyard_seg(1, 2, 3, 4).proto)
    assert part_from_footprint(fp(items=[pad(0, 0), generic])).courtyard == [(1.0, 2.0), (3.0, 4.0)]
