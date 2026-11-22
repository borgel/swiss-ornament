import pytest
from kipy.board_types import BoardCircle, BoardSegment, FootprintInstance, Group
from kipy.geometry import Angle, Box2, Vector2
from kipy.proto.board.board_types_pb2 import BoardLayer

from placer.board import BoardAdapter
from placer.placement import Placement, Plan


def fp(ref, x=0.0, y=0.0, o=0.0, back=False, locked=False):
    f = FootprintInstance()
    f.reference_field.text.value = ref
    f.position = Vector2.from_xy_mm(x, y)
    f.orientation = Angle.from_degrees(o)
    f.layer = BoardLayer.BL_B_Cu if back else BoardLayer.BL_F_Cu
    f.locked = locked
    return f


class FakeBoard:
    def __init__(self, selection, footprints=None, fail_update=False):
        self.selection = selection
        self.footprints = footprints if footprints is not None else [i for i in selection if isinstance(i, FootprintInstance)]
        self.fail_update = fail_update
        self.calls = []

    def get_selection(self):
        return self.selection

    def get_footprints(self):
        return self.footprints

    def get_item_bounding_box(self, item):
        return Box2.from_xywh(10_000_000, 20_000_000, 2_000_000, 2_000_000)  # center (11, 21) mm

    def get_origin(self, kind):
        return Vector2.from_xy_mm(5, 6)

    def begin_commit(self):
        self.calls.append("begin")
        return "commit"

    def flip_items(self, items):
        for i in items:
            i.layer = BoardLayer.BL_F_Cu if i.layer == BoardLayer.BL_B_Cu else BoardLayer.BL_B_Cu
        self.calls.append(("flip", [i.reference_field.text.value for i in items]))
        return items

    def update_items(self, items):
        if self.fail_update:
            raise RuntimeError("boom")
        self.calls.append(("update", [i.reference_field.text.value for i in items]))
        return items

    groups = ()

    def add_to_selection(self, items):
        self.calls.append(("select", [i.reference_field.text.value for i in items]))
    group_create_fails = False

    def get_groups(self):
        return list(self.groups)

    def remove_items(self, items):
        self.calls.append(("remove", sorted(type(i).__name__ for i in items)))

    def create_items(self, items):
        items = items if isinstance(items, list) else [items]
        if isinstance(items[0], Group):
            g = items[0]
            self.calls.append(("create_group", g.name, len(g.proto.items)))
            if self.group_create_fails:
                return [Group()]
            out = Group()
            out.proto.CopyFrom(g.proto)
            out.proto.id.value = "g-new"
            return [out]
        self.calls.append(("create", len(items)))
        self.created = items
        return items

    def push_commit(self, commit, message=""):
        self.calls.append(("push", message))

    def drop_commit(self, commit):
        self.calls.append("drop")


def place(ref, x, y, o=0.0, side="front"):
    return Placement(ref, x, y, o, side, 0.0, 0.0, o)


def test_mixed_selection_classifies_prefix_and_markers():
    sel = [fp("D1", 1, 2), fp("D2"), fp("D3", back=True), fp("R1", 7, 8), fp("H1"), BoardCircle()]
    s = BoardAdapter(FakeBoard(sel)).read_selection(None)
    assert [t.ref for t in s.targets] == ["D1", "D2", "D3"]
    assert (s.targets[0].x, s.targets[0].y) == (1, 2)
    assert s.targets[2].side == "back"
    labels = [m[0] for m in s.markers]
    assert labels[:2] == ["R1", "H1"] and labels[2].startswith("BoardCircle")
    assert s.markers[0][1:] == (7, 8)  # footprint marker uses its position
    assert s.markers[2][1:] == (11, 21)  # other items use their bounding-box centre
    assert s.prefixes["D"] == 3 and s.prefix == "D"


def test_explicit_prefix_wins():
    sel = [fp("D1"), fp("D2"), fp("LED1")]
    s = BoardAdapter(FakeBoard(sel)).read_selection("LED")
    assert [t.ref for t in s.targets] == ["LED1"] and [m[0] for m in s.markers] == ["D1", "D2"]


def test_locked_targets_skipped_and_reported():
    s = BoardAdapter(FakeBoard([fp("D1"), fp("D2", locked=True)])).read_selection(None)
    assert [t.ref for t in s.targets] == ["D1"] and s.locked == ["D2"]


def test_empty_selection():
    s = BoardAdapter(FakeBoard([])).read_selection(None)
    assert s.targets == [] and s.markers == [] and s.prefix == ""


def test_math_y_up_maps_to_board_y_down():
    # a pattern point at (+10, +10) with anchor (50, 50) is planned at board (60, 40)
    d1 = fp("D1")
    board = FakeBoard([d1])
    BoardAdapter(board).apply(Plan(placements=[place("D1", 60, 40, 45)]), "ring")
    assert d1.position == Vector2.from_xy_mm(60, 40) and d1.orientation.degrees == 45


def test_apply_single_commit_flips_then_moves():
    d1, d2 = fp("D1"), fp("D2")
    board = FakeBoard([d1, d2])
    warnings = BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1), place("D2", 2, 2, side="back")]), "grid")
    assert board.calls == [
        "begin", ("flip", ["D2"]), ("update", ["D1", "D2"]), ("push", "LED pattern: grid"), ("select", ["D1", "D2"])
    ]
    assert d2.layer == BoardLayer.BL_B_Cu and warnings == []


def test_apply_untouched_footprints_not_updated():
    d1, other = fp("D1"), fp("D9")
    board = FakeBoard([d1], footprints=[d1, other])
    BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid")
    assert ("update", ["D1"]) in board.calls


def test_apply_missing_ref_warns():
    board = FakeBoard([fp("D1")])
    warnings = BoardAdapter(board).apply(Plan(placements=[place("D1", 0, 0), place("D7", 0, 0)]), "grid")
    assert warnings == ["D7 not found on the board; skipped"]


def test_apply_single_commit_and_drop_on_error():
    board = FakeBoard([fp("D1")], fail_update=True)
    with pytest.raises(RuntimeError):
        BoardAdapter(board).apply(Plan(placements=[place("D1", 0, 0)]), "grid")
    assert board.calls == ["begin", "drop"]


def test_origin():
    assert BoardAdapter(FakeBoard([])).origin("drill") == (5, 6)


def test_apply_reports_footprints_kicad_refused_to_flip():
    d1 = fp("D1")
    board = FakeBoard([d1])
    board.flip_items = lambda items: []  # KiCad flipped nothing
    warnings = BoardAdapter(board).apply(Plan(placements=[place("D1", 0, 0, side="back")]), "grid")
    assert warnings == ["D1 could not be flipped to the back"]


def _with_id(f, uid):
    f.id.value = uid
    return f


def test_duplicate_refs_move_the_selected_footprint():
    selected = _with_id(fp("D1", 1, 1), "sel")
    other = _with_id(fp("D1", 9, 9), "other")  # same ref, not selected, later in board order
    board = FakeBoard([selected], footprints=[selected, other])
    ad = BoardAdapter(board)
    t = ad.read_selection(None).targets[0]
    assert t.uid == "sel"
    ad.apply(Plan(placements=[Placement("D1", 5, 5, 0.0, "front", 0, 0, 0, uid=t.uid)]), "grid")
    assert selected.position == Vector2.from_xy_mm(5, 5) and other.position == Vector2.from_xy_mm(9, 9)


def test_apply_skips_footprint_locked_since_refresh():
    d1 = _with_id(fp("D1"), "a")
    board = FakeBoard([d1])
    ad = BoardAdapter(board)
    t = ad.read_selection(None).targets[0]
    d1.locked = True
    warnings = ad.apply(Plan(placements=[Placement("D1", 5, 5, 0.0, "front", 0, 0, 0, uid=t.uid)]), "grid")
    assert warnings == ["D1 is locked; not moved"] and d1.position == Vector2.from_xy_mm(0, 0)


LINES = ([[(0.0, 0.0), (10.0, 0.0), (10.0, 5.0)], [(1.0, 1.0), (2.0, 2.0)]], "User.2", 0.2)


def test_apply_with_lines_draws_in_main_commit_then_groups():
    board = FakeBoard([fp("D1")])
    warnings = BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid", lines=LINES)
    assert board.calls == [
        "begin",
        ("update", ["D1"]),
        ("create", 3),
        ("push", "LED pattern: grid"),
        "begin",
        ("create_group", "LED pattern guides", 3),
        ("push", "LED pattern guides"),
        ("select", ["D1"]),
    ]
    assert warnings == []
    seg = board.created[1]
    assert isinstance(seg, BoardSegment) and seg.layer == BoardLayer.BL_User_2
    assert seg.attributes.stroke.width == 200_000
    assert (seg.start, seg.end) == (Vector2.from_xy_mm(10, 0), Vector2.from_xy_mm(10, 5))
    assert all(s.id.value for s in board.created)  # ids assigned up front so the group can reference them


def test_apply_with_lines_replaces_previous_guide_group():
    old = Group()
    old.proto.name = "LED pattern guides"
    a, b = BoardSegment(), BoardSegment()
    a.proto.id.value, b.proto.id.value = "a", "b"
    old.items = [a, b]
    other = Group()
    other.proto.name = "something else"
    board = FakeBoard([fp("D1")])
    board.groups = (old, other)
    BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid", lines=LINES)
    assert board.calls[2] == ("remove", ["BoardSegment", "BoardSegment", "Group"])
    assert board.calls[3] == ("create", 3)


def test_apply_without_lines_leaves_guide_groups_alone():
    old = Group()
    old.proto.name = "LED pattern guides"
    board = FakeBoard([fp("D1")])
    board.groups = (old,)
    BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid")
    assert not any(isinstance(c, tuple) and c[0] in ("remove", "create", "create_group") for c in board.calls)


def test_apply_warns_when_grouping_fails():
    board = FakeBoard([fp("D1")])
    board.group_create_fails = True
    warnings = BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid", lines=LINES)
    assert warnings == ["reference lines were drawn but could not be grouped"]


def test_apply_reselects_moved_footprints():
    # KiCad 10.0.8: update_items drops the updated footprints from the selection, so after an
    # Apply the dialog's Refresh would find "0 to place" unless they are re-selected.
    d1, d2 = fp("D1"), fp("D2")
    board = FakeBoard([d1, d2])
    BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1), place("D2", 2, 2)]), "grid")
    assert board.calls[-1] == ("select", ["D1", "D2"])


def test_apply_without_lines_warns_that_existing_guides_may_be_stale():
    old = Group()
    old.proto.name = "LED pattern guides"
    board = FakeBoard([fp("D1")])
    board.groups = (old,)
    warnings = BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid")
    assert warnings == ["existing reference lines were left in place and may no longer match"]


def test_apply_without_lines_and_no_guides_has_no_warning():
    board = FakeBoard([fp("D1")])
    assert BoardAdapter(board).apply(Plan(placements=[place("D1", 1, 1)]), "grid") == []


def test_selected_reference_point_is_a_marker():
    from google.protobuf.any_pb2 import Any

    from placer.kipy_compat import OpaqueItem

    point = OpaqueItem(Any(type_url="type.googleapis.com/kiapi.board.types.ReferencePoint",
                           value=_point_bytes("abcd1234")))
    sel = BoardAdapter(FakeBoard([fp("D1", 1, 2), point])).read_selection(None)
    assert [t.ref for t in sel.targets] == ["D1"]
    assert [m[1:] for m in sel.markers] == [(11.0, 21.0)]
    assert sel.markers[0][0].startswith("ReferencePoint @")


def _point_bytes(uid):
    from kipy.proto.common.types.base_types_pb2 import KIID
    inner = KIID(value=uid).SerializeToString()
    return b"\x0a" + bytes([len(inner)]) + inner


# --- field edits -----------------------------------------------------------

def _fields_fp(ref, back=False):
    f = fp(ref, back=back)
    f.reference_field.visible = True
    f.reference_field.layer = BoardLayer.BL_F_SilkS
    f.value_field.visible = True
    f.value_field.layer = BoardLayer.BL_F_Fab
    return f


def test_apply_fields_hide_value_and_move_reference_to_fab_by_planned_side():
    a, b = _fields_fp("D1"), _fields_fp("D2")
    board = FakeBoard([a, b])
    plan = Plan(placements=[place("D1", 0, 0), place("D2", 1, 0, side="back")])
    fields = (("leave", "hide", "leave", "leave"), ("Fab (side)", "leave", "leave", "leave"))
    BoardAdapter(board).apply(plan, "Grid", fields=fields)
    assert a.reference_field.layer == BoardLayer.BL_F_Fab
    assert b.reference_field.layer == BoardLayer.BL_B_Fab  # flipped to the back in this Apply
    assert a.reference_field.visible and b.reference_field.visible
    assert not a.value_field.visible and not b.value_field.visible
    assert a.value_field.layer == BoardLayer.BL_F_Fab


def test_apply_fields_show_and_user_layer():
    a = _fields_fp("D1")
    a.value_field.visible = False
    BoardAdapter(FakeBoard([a])).apply(
        Plan(placements=[place("D1", 0, 0)]), "Grid",
        fields=(("leave", "show", "leave", "leave"), ("leave", "User.2", "leave", "leave")),
    )
    assert a.value_field.visible and a.value_field.layer == BoardLayer.BL_User_2


def test_apply_fields_leave_changes_nothing():
    a = _fields_fp("D1")
    BoardAdapter(FakeBoard([a])).apply(
        Plan(placements=[place("D1", 0, 0)]), "Grid", fields=(("leave",) * 4, ("leave",) * 4)
    )
    a2 = _fields_fp("D1")
    assert (a.reference_field.visible, a.reference_field.layer, a.value_field.visible, a.value_field.layer) == (
        a2.reference_field.visible, a2.reference_field.layer, a2.value_field.visible, a2.value_field.layer)


def test_apply_fields_in_the_single_placement_commit():
    a = _fields_fp("D1")
    board = FakeBoard([a])
    BoardAdapter(board).apply(
        Plan(placements=[place("D1", 0, 0)]), "Grid", fields=(("hide",) * 4, ("leave",) * 4)
    )
    assert [c for c in board.calls if c in ("begin",) or (isinstance(c, tuple) and c[0] in ("update", "push"))] == [
        "begin", ("update", ["D1"]), ("push", "LED pattern: Grid")]


# --- reference points inside footprints survive Apply (review C1) ---------

from google.protobuf.any_pb2 import Any as _Any
from kipy.board_types import Pad as _Pad
from kipy.proto.common.types.base_types_pb2 import KIID as _KIID, Vector2 as _V2

_POINT_URL = "type.googleapis.com/kiapi.board.types.ReferencePoint"


def _point_any(x_mm, y_mm):
    from placer.kipy_compat import OpaqueItem

    kid = _KIID(value="rp-1").SerializeToString()
    pos = _V2(x_nm=int(x_mm * 1e6), y_nm=int(y_mm * 1e6)).SerializeToString()
    raw = b"\x0a" + bytes([len(kid)]) + kid + b"\x10\x2b" + b"\x1a" + bytes([len(pos)]) + pos + b"\x28\x01"
    return OpaqueItem(_Any(type_url=_POINT_URL, value=raw))


def _point_pos(any_msg):
    from placer.kipy_compat import read_point_position

    return read_point_position(any_msg.value)


def test_apply_keeps_and_moves_reference_point_inside_footprint():
    import placer.board  # noqa: F401  (installs the shim)

    a = fp("D1", 10, 20)
    pad = _Pad()
    pad.position = Vector2.from_xy_mm(11, 20)
    a.definition.add_item(pad)
    a.definition.add_item(_point_any(10, 20))  # at the footprint origin
    a.definition.add_item(_point_any(12, 20))  # 2 mm to the right of it
    from kipy.board_types import Footprint3DModel

    a.definition.add_item(Footprint3DModel())
    BoardAdapter(FakeBoard([a])).apply(Plan(placements=[place("D1", 50, 60, o=90)]), "Grid")
    sent = list(a.proto.definition.items)  # what update_items sends
    points = [m for m in sent if m.type_url == _POINT_URL]
    assert len(points) == 2
    got = sorted((round(x / 1e6, 6), round(y / 1e6, 6)) for x, y in map(_point_pos, points))
    # origin point follows the footprint; the offset one rotates 90 deg (KiCad: CCW on screen = -Y)
    assert got == sorted([(50.0, 60.0), (50.0, 58.0)])
    # same rotation kipy applied to the pad (1 mm right of origin -> 1 mm along the same direction)
    (p,) = [i for i in a.definition.items if isinstance(i, _Pad)]
    assert (round(p.position.x / 1e6, 6), round(p.position.y / 1e6, 6)) == (50.0, 59.0)
    assert any(m.type_url.endswith("Footprint3DModel") for m in sent)
    # the other fields of the point are untouched
    assert all(m.value.endswith(b"\x28\x01") and b"rp-1" in m.value for m in points)


def test_apply_warns_about_unknown_items_it_cannot_move():
    from placer.kipy_compat import OpaqueItem

    a = fp("D1", 0, 0)
    a.definition.add_item(OpaqueItem(_Any(type_url="type.googleapis.com/kiapi.board.types.Mystery", value=b"")))
    warnings = BoardAdapter(FakeBoard([a])).apply(Plan(placements=[place("D1", 5, 0)]), "Grid")
    assert any("Mystery" in w and "D1" in w for w in warnings)
    assert any(m.type_url.endswith("Mystery") for m in a.proto.definition.items)


def test_apply_moves_the_fresh_footprint_returned_by_flip():
    """kipy's flip_items leaves the passed-in object's children stale; use what it returns."""

    class FreshFlipBoard(FakeBoard):
        def flip_items(self, items):
            out = []
            for i in items:
                f = FootprintInstance()
                f.proto.CopyFrom(i.proto)
                f.layer = BoardLayer.BL_B_Cu
                f.proto.id.value = i.proto.id.value
                out.append(f)
            self.fresh = out
            return out

        def update_items(self, items):
            self.updated = list(items)
            return items

    a = fp("D1", 0, 0)
    a.proto.id.value = "id-1"
    board = FreshFlipBoard([a])
    BoardAdapter(board).apply(Plan(placements=[place("D1", 5, 6, side="back")]), "Grid")
    (sent,) = board.updated
    assert sent is board.fresh[0]
    assert sent.layer == BoardLayer.BL_B_Cu
    assert (sent.position.x, sent.position.y) == (5_000_000, 6_000_000)


def test_apply_centers_fields_on_the_moved_part():
    a = _fields_fp("D1")
    a.reference_field.text.position = Vector2.from_xy_mm(-0.56, -8.3)  # library offset above the part
    a.value_field.text.position = Vector2.from_xy_mm(0, 3)
    BoardAdapter(FakeBoard([a])).apply(
        Plan(placements=[place("D1", 40, 50, o=90)]), "Grid",
        fields=(("leave",) * 4, ("leave",) * 4, ("center", "leave", "leave", "leave")),
    )
    ref = a.reference_field.text.position
    assert (ref.x, ref.y) == (40_000_000, 50_000_000)
    val = a.value_field.text.position  # left alone: moved and rotated with the part as usual
    assert (val.x, val.y) != (40_000_000, 50_000_000)


def test_apply_edits_reference_text_items_but_not_other_text():
    from kipy.board_types import BoardText

    a = _fields_fp("D1")
    ref_txt, other = BoardText(), BoardText()
    ref_txt.value, other.value = "${REFERENCE}", "LOGO"
    ref_txt.layer = other.layer = BoardLayer.BL_F_SilkS
    ref_txt.position = Vector2.from_xy_mm(-0.56, 6.2)
    other.position = Vector2.from_xy_mm(1, 1)
    a.definition.add_item(ref_txt)
    a.definition.add_item(other)
    leave4 = ("leave",) * 4
    BoardAdapter(FakeBoard([a])).apply(
        Plan(placements=[place("D1", 40, 50, side="back")]), "Grid",
        fields=(leave4 + ("hide",), leave4 + ("Fab (side)",), leave4 + ("center",)),
    )
    texts = {t.value: t for t in a.definition.items if isinstance(t, BoardText)}
    r, o = texts["${REFERENCE}"], texts["LOGO"]
    assert (r.position.x, r.position.y) == (40_000_000, 50_000_000)
    assert r.layer == BoardLayer.BL_B_Fab
    # KiCad >= 9.0.1 text items are always visible: a show/hide request is ignored
    assert r.attributes.proto.visible is False
    assert o.layer == BoardLayer.BL_F_SilkS
    assert (o.position.x, o.position.y) == (41_000_000, 51_000_000)  # moved with the part only
