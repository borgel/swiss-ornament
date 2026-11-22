import math

from placer.patterns import defaults
from placer.patterns import REGISTRY
from placer.placement import Options, Target, kicad_orientation, plan_placements


def T(ref, x=0.0, y=0.0, o=0.0, s="front"):
    return Target(ref, x, y, o, s)


def refs(n):
    return [T(f"D{i}") for i in range(1, n + 1)]


def test_sorted_by_designator_and_anchor_translate():
    o = Options("ring", {**defaults("ring"), "radius": 10}, anchor_mode="manual", anchor_xy=(100, 50), rot_mode="fixed")
    plan = plan_placements([T("D2"), T("D10"), T("D1"), T("D3")], o)
    assert [p.ref for p in plan.placements] == ["D1", "D2", "D3", "D10"]
    assert (round(plan.placements[0].x), round(plan.placements[0].y)) == (100, 40)  # +Y up -> smaller board Y


def test_first_footprint_stays_put_after_reverse():
    o = Options("ring", defaults("ring"), anchor_mode="first", reverse=True)
    plan = plan_placements([T("D1", 7, 9), T("D2"), T("D3")], o)
    d1 = plan.placements[0]
    assert (round(d1.x, 6), round(d1.y, 6)) == (7, 9)


def test_centroid_anchor():
    o = Options("ring", {**defaults("ring"), "radius": 10}, anchor_mode="centroid")
    plan = plan_placements([T("D1", 0, 0), T("D2", 20, 0), T("D3", 20, 20), T("D4", 0, 20)], o)
    xs = [p.x for p in plan.placements]
    ys = [p.y for p in plan.placements]
    assert round(sum(xs) / 4, 6) == 10 and round(sum(ys) / 4, 6) == 10


def test_radial_out_on_ring():
    o = Options("ring", {**defaults("ring"), "radius": 10}, rot_mode="radial_out", anchor_mode="manual")
    angles = [p.orientation for p in plan_placements(refs(4), o).placements]
    assert [round(a) for a in angles] == [90, 0, -90, 180]


def test_radial_in_and_offset():
    o = Options("ring", {**defaults("ring"), "radius": 10}, rot_mode="radial_in", rot_offset=10, anchor_mode="manual")
    angles = [p.orientation for p in plan_placements(refs(4), o).placements]
    assert [round(a) for a in angles] == [-80, -170, 100, 10]


def test_tangent_mode_on_clockwise_ring():
    o = Options("ring", {**defaults("ring"), "radius": 10}, rot_mode="tangent", anchor_mode="manual")
    assert round(plan_placements(refs(4), o).placements[0].orientation) == 0


def test_keep_rotation_preserves_current():
    o = Options("grid", defaults("grid"), rot_mode="keep", anchor_mode="manual")
    assert plan_placements([T("D1", o=33.0)], o).placements[0].orientation == 33.0


def test_radial_at_center_is_finite():
    o = Options("phyllotaxis", defaults("phyllotaxis"), rot_mode="radial_out", anchor_mode="manual")
    assert all(math.isfinite(p.orientation) for p in plan_placements([T("D1")], o).placements)
    o = Options("grid", defaults("grid"), rot_mode="radial_out", anchor_mode="manual")
    assert plan_placements([T("D1")], o).placements[0].orientation == 0.0  # single grid point sits at r=0


def test_global_rotation_and_mirror():
    base = Options("ring", {**defaults("ring"), "radius": 10}, anchor_mode="manual")
    rot = plan_placements(refs(4), Options(**{**base.__dict__, "rotation_deg": 90}))
    assert (round(rot.placements[0].px), round(rot.placements[0].py)) == (-10, 0)
    mir = plan_placements(refs(4), Options(**{**base.__dict__, "mirror_x": True}))
    assert (round(mir.placements[1].px), round(mir.placements[1].py)) == (-10, 0)


def test_index_offset_rolls_assignment():
    o = Options("ring", {**defaults("ring"), "radius": 10}, index_offset=1, anchor_mode="manual")
    p = plan_placements(refs(4), o).placements
    assert (round(p[0].px), round(p[0].py)) == (10, 0)


def test_side_alternate_and_split():
    alt = plan_placements(refs(5), Options("grid", defaults("grid"), side_mode="alternate", anchor_mode="manual"))
    assert [p.side for p in alt.placements] == ["front", "back", "front", "back", "front"]
    sp = plan_placements(
        refs(5), Options("grid", defaults("grid"), side_mode="split", side_start_back=True, anchor_mode="manual")
    )
    assert [p.side for p in sp.placements] == ["back", "back", "back", "front", "front"]


def test_side_keep_and_force():
    ts = [T("D1", s="back"), T("D2")]
    keep = plan_placements(ts, Options("grid", defaults("grid"), anchor_mode="manual"))
    assert [p.side for p in keep.placements] == ["back", "front"]
    front = plan_placements(ts, Options("grid", defaults("grid"), side_mode="front", anchor_mode="manual"))
    assert [p.side for p in front.placements] == ["front", "front"]


def test_overlaps_reported():
    o = Options("grid", {**defaults("grid"), "pitch_x": 1, "pitch_y": 1}, min_spacing=2, anchor_mode="manual")
    assert plan_placements([T("D1"), T("D2")], o).overlaps == [("D1", "D2")]


def test_empty_targets():
    assert plan_placements([], Options("grid", defaults("grid"))).placements == []


def test_kicad_orientation_front_is_identity_normalized():
    assert kicad_orientation(30, "front") == 30
    assert kicad_orientation(270, "front") == -90
    assert kicad_orientation(-180, "front") == 180


def test_kicad_orientation_back():
    # Measured on KiCad 10.0.8 (dev/api_checks.py): for a back-side footprint the reported
    # orientation equals the on-screen direction of pad1->pad2 (local +X), same as front.
    assert kicad_orientation(0, "back") == 0
    assert kicad_orientation(90, "back") == 90
    assert kicad_orientation(30, "back") == 30
    assert kicad_orientation(-200, "back") == 160


def test_centroid_anchor_is_stable_on_reapply():
    # Re-applying with the centroid anchor must not drift (pattern point mean != 0 for spirals).
    o = Options("golden", defaults("golden"), anchor_mode="centroid")
    first = plan_placements([T(f"D{i}", 100 + i, 50) for i in range(1, 21)], o)
    again = plan_placements([T(p.ref, p.x, p.y) for p in first.placements], o)
    for a, b in zip(first.placements, again.placements):
        assert abs(a.x - b.x) < 1e-9 and abs(a.y - b.y) < 1e-9


def test_uid_carried_from_target_to_placement():
    o = Options("grid", defaults("grid"), anchor_mode="manual")
    t = Target("D1", 0, 0, 0, "front", uid="abc")
    assert plan_placements([t], o).placements[0].uid == "abc"


def test_fewer_spots_than_targets_places_first_and_warns():
    o = Options("globe", {**defaults("globe"), "distribution": "crossings", "lat_lines": 1, "lon_lines": 4, "tilt": 0},
                anchor_mode="manual")
    plan = plan_placements(refs(5), o)
    assert [p.ref for p in plan.placements] == ["D1", "D2", "D3"]
    assert "D4, D5 not placed (pattern has 3 spots)" in plan.warnings
    assert "only 3 visible crossings for 5 LEDs" in plan.warnings


def test_guides_follow_rotation():
    params = {**defaults("globe"), "tilt": 0, "distribution": "crossings"}
    o = Options("globe", params, rotation_deg=90, anchor_mode="manual")
    plan = plan_placements(refs(4), o)
    assert plan.guides
    raw = REGISTRY["globe"].guides(params, 4)
    x, y = raw[0][0]
    gx, gy = plan.guides[0][0]
    assert (round(gx, 6), round(gy, 6)) == (round(-y, 6), round(x, 6))


from placer.placement import LINE_LAYERS, reference_polylines  # noqa: E402


def test_line_options_defaults():
    o = Options("grid", defaults("grid"))
    assert (o.draw_lines, o.lines_layer, o.lines_width) == (False, "User.1", 0.1)
    assert LINE_LAYERS[0] == "User.1" and "User.Drawings" in LINE_LAYERS and "F.Silkscreen" in LINE_LAYERS


def test_reference_polylines_ring_in_board_coords():
    o = Options("ring", {**defaults("ring"), "radius": 10}, anchor_mode="manual", anchor_xy=(100, 50))
    plan = plan_placements(refs(8), o)
    (circle,) = reference_polylines(plan)
    assert all(abs(math.hypot(x - 100, y - 50) - 10) < 0.05 for x, y in circle)
    assert (100.0, 40.0) in [(round(x, 6), round(y, 6)) for x, y in circle]  # top of ring = smaller board Y
    assert len(circle) < 361  # simplified


def test_reference_polylines_grid_follows_led_path():
    o = Options("grid", {**defaults("grid"), "cols": 2, "pitch_x": 10, "pitch_y": 10}, anchor_mode="manual",
                anchor_xy=(0, 0), zigzag=True)
    plan = plan_placements(refs(4), o)
    (path,) = reference_polylines(plan)
    assert [(round(x), round(y)) for x, y in path] == [(-5, -5), (5, -5), (5, 5), (-5, 5)]


def test_reference_polylines_follow_first_footprint_anchor():
    o = Options("ring", {**defaults("ring"), "radius": 10}, anchor_mode="first")
    plan = plan_placements([T("D1", 7, 9), T("D2"), T("D3"), T("D4")], o)
    (circle,) = reference_polylines(plan)
    assert any(abs(x - 7) < 1e-6 and abs(y - 9) < 1e-6 for x, y in circle)  # passes through pinned D1


def test_reference_polylines_empty_plan():
    assert reference_polylines(plan_placements([], Options("grid", defaults("grid")))) == []


# --- zigzag ----------------------------------------------------------------

import pytest

from placer.geometry import PathPoint
from placer.patterns import Pattern

SEEN = {}


def _fake_rows(n, p):
    SEEN["params"] = dict(p)
    # four points on the +X axis: row 0 forward (tangent 0), row 1 backward (tangent 180)
    return [PathPoint(1, 0, 0.0), PathPoint(2, 0, 0.0), PathPoint(3, 0, 180.0, True), PathPoint(4, 0, 180.0, True)][:n]


@pytest.fixture
def fake(monkeypatch):
    def install(rows=True):
        monkeypatch.setitem(REGISTRY, "fake", Pattern("fake", "Fake", (), _fake_rows, rows=rows))
    return install


def _orients(**kw):
    o = Options("fake", {}, anchor_mode="manual", **kw)
    return [p.orientation for p in plan_placements(refs(4), o).placements]


def test_zigzag_fixed_adds_180_on_flipped_points(fake):
    fake()
    assert _orients(rot_mode="fixed", rot_fixed=10, zigzag=True) == [10, 10, -170, -170]


def test_zigzag_radial_adds_180_on_flipped_points(fake):
    fake()
    assert _orients(rot_mode="radial_out", zigzag=True) == [0, 0, 180, 180]


def test_zigzag_tangent_adds_nothing_extra(fake):
    fake()
    assert _orients(rot_mode="tangent", zigzag=True) == [0, 0, 180, 180]


def test_zigzag_keep_leaves_orientation(fake):
    fake()
    o = Options("fake", {}, anchor_mode="manual", rot_mode="keep", zigzag=True)
    plan = plan_placements([T(f"D{i}", o=33) for i in range(1, 5)], o)
    assert [p.orientation for p in plan.placements] == [33] * 4


def test_zigzag_reverse_toggles_flags(fake):
    fake()
    # reversed path: D1..D2 sit on the old backward row, now travelled forwards
    assert _orients(rot_mode="fixed", rot_fixed=0, zigzag=True, reverse=True) == [0, 0, 180, 180]


def test_flags_ignored_without_zigzag(fake):
    fake()
    assert _orients(rot_mode="fixed", rot_fixed=0) == [0, 0, 0, 0]
    assert _orients(rot_mode="fixed", rot_fixed=0, reverse=True) == [0, 0, 0, 0]


def test_zigzag_param_passed_only_to_row_patterns(fake):
    fake(rows=True)
    plan_placements(refs(2), Options("fake", {}, zigzag=True))
    assert SEEN["params"]["zigzag"] is True
    fake(rows=False)
    plan_placements(refs(2), Options("fake", {}, zigzag=True))
    assert SEEN["params"]["zigzag"] is False


def test_flags_from_non_row_pattern_never_rotate(fake):
    fake(rows=False)  # a pattern that isn't row-capable but still returns flagged points
    assert _orients(rot_mode="fixed", rot_fixed=0, zigzag=True) == [0, 0, 0, 0]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("offset", [0, 4])
def test_zigzag_orientation_follows_travel_with_reverse_and_offset(reverse, offset):
    o = Options("grid", {**defaults("grid"), "cols": 3, "pitch_x": 10, "pitch_y": 10}, anchor_mode="manual",
                rot_mode="fixed", rot_fixed=0, zigzag=True, reverse=reverse, index_offset=offset)
    pl = plan_placements(refs(9), o).placements
    checked = 0
    for a, b in zip(pl, pl[1:]):
        if round(a.py, 6) == round(b.py, 6):  # neighbours on the same row
            want = 0 if b.px > a.px else 180  # LED +X points along the chain
            assert round(a.orientation) % 360 == want, (a.ref, a.orientation, b.px - a.px)
            checked += 1
    assert checked >= 4
