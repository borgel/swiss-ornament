import math

import pytest

from jlcexport.cpl import CPL_HEADER, cpl_rotation, cpl_rows, fmt_num, local_box_center, placement_point
from jlcexport.parts import Part
from jlcexport.rotations import builtin_rules, match_rotation

RULES = builtin_rules()


def part(ref="U1", fp="R_0603_1608Metric", x=10.0, y=20.0, angle=0.0, side="top", tht=False,
         pads=None, courtyard=None, fields=None):
    return Part(ref=ref, value="v", footprint=fp, x=x, y=y, angle=angle, side=side, tht=tht,
                pads=pads if pads is not None else [], courtyard=courtyard or [], fields=fields or {})


def rot(px, py, cx, cy, a):
    """KiCad rotation of a board point about (cx, cy) by a degrees (CCW on screen, Y down)."""
    r = math.radians(a)
    dx, dy = px - cx, py - cy
    return cx + dx * math.cos(r) + dy * math.sin(r), cy - dx * math.sin(r) + dy * math.cos(r)


@pytest.mark.parametrize("v,d,want", [(90.0, 2, "90"), (-0.0, 4, "0"), (12.50, 2, "12.5"),
                                      (-3.17500001, 4, "-3.175"), (-0.00001, 4, "0"), (1e-9, 2, "0")])
def test_fmt_num(v, d, want):
    assert fmt_num(v, d) == want


def test_header():
    assert CPL_HEADER == ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]


def test_rotation_table_matches():
    assert match_rotation("SOT-353_SC-70-5", RULES)[1] == 180
    assert match_rotation("R_0603_1608Metric", RULES) is None
    # longest matching pattern wins over a generic one
    assert match_rotation("VSSOP-8_3.0x3.0mm_P0.65mm", RULES) == ("^VSSOP-8_3.0x3.0mm_P0.65mm", 270)
    assert len({r for r, _ in RULES}) == len(RULES)


def test_rotation_top_and_bottom():
    assert cpl_rotation(part(angle=90), RULES)[0] == 90
    assert cpl_rotation(part(angle=30, side="bottom"), RULES)[0] == 150
    assert cpl_rotation(part(angle=-90), RULES)[0] == 270


def test_table_correction_applied_after_bottom_flip():
    deg, note = cpl_rotation(part(fp="SOT-23", angle=-90, side="bottom"), RULES)
    assert deg == 90  # 180 - (-90 + 180) = 90
    assert "180" in note and "SOT-23" in note
    assert cpl_rotation(part(fp="SOT-23", angle=0), RULES, apply_table=False) == (0, None)


def test_bottom_correction_is_mirrored_with_the_part():
    # The offset belongs to the part, so it mirrors with it: 180 - (angle + offset).
    assert cpl_rotation(part(angle=0, side="bottom", fields={"JLC Rotation Offset": "90"}), RULES)[0] == 90
    assert cpl_rotation(part(angle=-90, side="bottom", fields={"JLC Rotation Offset": "90"}), RULES)[0] == 180
    assert cpl_rotation(part(angle=0, side="top", fields={"JLC Rotation Offset": "90"}), RULES)[0] == 90


def test_override_field_beats_table_and_bad_values_are_ignored():
    assert cpl_rotation(part(fp="SOT-23", fields={"JLC Rotation Offset": "0"}), RULES) == (0, None)
    deg, note = cpl_rotation(part(fields={"FT Rotation Offset": "-90"}), RULES)
    assert deg == 270 and "field" in note
    assert cpl_rotation(part(fields={"JLC Rotation Offset": "abc"}), RULES) == (0, None)


TRI = [(0.0, 0.0), (4.0, 0.0), (0.0, 1.0)]  # asymmetric, so a board-frame box would be wrong


def test_local_box_center_unrotated():
    assert local_box_center(TRI, 0, 0, 0) == pytest.approx((2.0, 0.5))
    assert local_box_center([], 0, 0, 0) is None


def test_local_box_center_rotated_part():
    pts = [rot(x + 10, y + 20, 10, 20, 30) for x, y in TRI]
    want = rot(12.0, 20.5, 10, 20, 30)
    got = local_box_center(pts, 10, 20, 30)
    assert got == pytest.approx(want)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    naive = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    assert naive != pytest.approx(want)  # the test would not catch a board-frame box otherwise


def test_placement_point_modes():
    pads = [(10.0, 20.0), (12.54, 20.0), (10.0, 27.62), (12.54, 27.62)]
    tht = part(tht=True, pads=pads)
    assert placement_point(tht)[:2] == pytest.approx((11.27, 23.81))
    assert placement_point(tht)[2] == "pads"
    assert placement_point(part(pads=pads))[:2] == (10.0, 20.0)  # SMD default: origin
    assert placement_point(part(tht=True, pads=pads, fields={"JLC Origin": "origin"}))[:2] == (10.0, 20.0)
    assert placement_point(part(pads=pads, fields={"FT Origin": "Center"}))[2] == "pads"
    assert placement_point(part(tht=True, pads=pads), tht_mode="origin")[2] == "origin"


def test_placement_point_fallbacks():
    assert placement_point(part(tht=True, pads=[]))[2] == "origin"
    court = [(0.0, 0.0), (20.0, 40.0)]
    assert placement_point(part(tht=True, pads=[], courtyard=court), tht_mode="courtyard")[:2] == (10.0, 20.0)
    p = part(tht=True, pads=[(10.0, 20.0), (14.0, 20.0)], fields={"JLC Origin": "courtyard"})
    assert placement_point(p)[:2] == pytest.approx((12.0, 20.0))  # no courtyard -> pads


def test_rows_negate_y_apply_origin_and_uppercase():
    res = cpl_rows([part(ref="u1", x=15.5, y=30.25, angle=90, side="bottom")], origin=(5.0, 10.0))
    assert res.rows == [["U1", "10.5", "-20.25", "bottom", "90"]]


def test_rows_collect_notes_for_corrections_and_tht_centering():
    res = cpl_rows([part(ref="Q1", fp="SOT-23"), part(ref="BT1", tht=True, pads=[(10.0, 20.0), (14.0, 20.0)])])
    assert any(n.startswith("Q1") for n in res.notes)
    assert res.rows[1][1] == "12"


def test_tht_default_is_courtyard_center_when_there_is_one():
    # battery holder: pins at one end, body (courtyard) extends far to one side
    p = part(tht=True, pads=[(10.0, 20.0), (10.0, 30.0)], courtyard=[(-40.0, 15.0), (12.0, 35.0)])
    assert placement_point(p) == (-14.0, 25.0, "courtyard")
