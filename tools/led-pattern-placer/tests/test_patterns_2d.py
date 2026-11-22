import math

import pytest

from placer.patterns import REGISTRY, defaults

KEYS_2D = ["grid", "ring", "archimedean", "phyllotaxis", "golden"]


@pytest.mark.parametrize("key", KEYS_2D)
@pytest.mark.parametrize("n", [0, 1, 2, 7, 64])
def test_exact_count_and_finite(key, n):
    pts = REGISTRY[key].generate(n, defaults(key))
    assert len(pts) == n
    assert all(math.isfinite(v) for p in pts for v in (p.x, p.y, p.tangent_deg))


def test_registry_order_starts_with_2d_patterns():
    assert list(REGISTRY)[:5] == KEYS_2D


def test_grid_zigzag_snakes_and_flags():
    pts = REGISTRY["grid"].generate(6, {**defaults("grid"), "cols": 3, "pitch_x": 10, "pitch_y": 10, "zigzag": True})
    assert [(round(p.x), round(p.y)) for p in pts] == [(-10, 5), (0, 5), (10, 5), (10, -5), (0, -5), (-10, -5)]
    assert [round(p.tangent_deg) % 360 for p in pts] == [0, 0, 0, 180, 180, 180]
    assert [p.flipped for p in pts] == [False] * 3 + [True] * 3


def test_grid_without_zigzag_is_raster():
    pts = REGISTRY["grid"].generate(6, {**defaults("grid"), "cols": 3, "pitch_x": 10, "pitch_y": 10})
    assert [(round(p.x), round(p.y)) for p in pts] == [(-10, 5), (0, 5), (10, 5), (-10, -5), (0, -5), (10, -5)]
    assert not any(p.flipped for p in pts)
    assert "serpentine" not in defaults("grid")


def test_row_patterns_declared():
    assert {k for k, v in REGISTRY.items() if v.rows} == {"grid", "ring", "globe", "torus3d"}


def test_ring_zigzag_alternates_ring_direction():
    params = {**defaults("ring"), "radius": 20, "rings": 2, "ring_spacing": 10, "distribution": "equal_count"}
    plain = REGISTRY["ring"].generate(8, params)
    zz = REGISTRY["ring"].generate(8, {**params, "zigzag": True})
    assert zz[:4] == plain[:4]  # outer ring unchanged
    assert [p.flipped for p in zz] == [False] * 4 + [True] * 4
    # inner ring runs the other way round: same start, mirrored sequence
    assert (round(zz[4].x, 6), round(zz[4].y, 6)) == (round(plain[4].x, 6), round(plain[4].y, 6))
    assert (round(zz[5].x, 6), round(zz[5].y, 6)) == (round(plain[7].x, 6), round(plain[7].y, 6))
    assert round((zz[5].tangent_deg - plain[7].tangent_deg) % 360) == 180


def test_grid_auto_cols_and_corner_anchor():
    pts = REGISTRY["grid"].generate(4, {**defaults("grid"), "pitch_x": 10, "pitch_y": 10, "anchor_corner": True})
    assert (round(pts[0].x), round(pts[0].y)) == (0, 0)  # 2x2 auto grid, first point at top-left corner


def test_grid_stagger_shifts_odd_rows():
    params = {**defaults("grid"), "cols": 2, "pitch_x": 10, "pitch_y": 10, "stagger": True}
    pts = REGISTRY["grid"].generate(4, params)
    assert round(pts[2].x - pts[0].x, 6) == 5


def test_ring_single_evenly_spaced_from_top_clockwise():
    pts = REGISTRY["ring"].generate(4, {**defaults("ring"), "radius": 10})
    assert [(round(p.x), round(p.y)) for p in pts] == [(0, 10), (10, 0), (0, -10), (-10, 0)]
    assert round(pts[0].tangent_deg) == 0  # moving clockwise from the top = heading +X


def test_ring_equal_pitch_concentric():
    params = {**defaults("ring"), "radius": 20, "rings": 2, "ring_spacing": 10}
    pts = REGISTRY["ring"].generate(9, params)
    radii = [round(math.hypot(p.x, p.y)) for p in pts]
    assert radii.count(20) == 6 and radii.count(10) == 3


def test_phyllotaxis_within_radius_and_no_point_at_origin():
    pts = REGISTRY["phyllotaxis"].generate(100, defaults("phyllotaxis"))
    rs = [math.hypot(p.x, p.y) for p in pts]
    assert max(rs) <= 30.0 + 1e-9 and min(rs) > 0


def test_archimedean_even_arc_spacing():
    pts = REGISTRY["archimedean"].generate(50, defaults("archimedean"))
    gaps = [math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(pts, pts[1:])]
    assert max(gaps) / min(gaps) < 1.1


def test_golden_spans_inner_to_outer():
    pts = REGISTRY["golden"].generate(200, defaults("golden"))
    rs = [math.hypot(p.x, p.y) for p in pts]
    assert 2.0 <= min(rs) < 3.0 and 29.0 < max(rs) <= 30.0 + 1e-6


def test_ring_guides_are_full_circles_per_ring():
    params = {**defaults("ring"), "radius": 20, "rings": 2, "ring_spacing": 10}
    guides = REGISTRY["ring"].guides(params, 9)
    assert len(guides) == 2
    for g, r in zip(guides, (20, 10)):
        assert all(abs(math.hypot(x, y) - r) < 1e-9 for x, y in g)
        assert g[0] == pytest.approx(g[-1])  # closed


@pytest.mark.parametrize("key", ["archimedean", "golden"])
def test_spiral_guides_are_the_smooth_curve(key):
    (curve,) = REGISTRY[key].guides(defaults(key), 30)
    assert len(curve) > 100
    rs = [math.hypot(x, y) for x, y in curve]
    assert rs[0] == pytest.approx(defaults(key)["inner_radius"]) and rs[-1] == pytest.approx(defaults(key)["outer_radius"])


def test_grid_and_phyllotaxis_have_no_guides():
    assert REGISTRY["grid"].guides is None and REGISTRY["phyllotaxis"].guides is None
