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


def test_grid_auto_serpentine():
    pts = REGISTRY["grid"].generate(6, {**defaults("grid"), "cols": 3, "pitch_x": 10, "pitch_y": 10})
    assert [(round(p.x), round(p.y)) for p in pts] == [(-10, 5), (0, 5), (10, 5), (10, -5), (0, -5), (-10, -5)]
    assert [round(p.tangent_deg) % 360 for p in pts] == [0, 0, 0, 180, 180, 180]


def test_grid_auto_cols_and_corner_anchor():
    pts = REGISTRY["grid"].generate(4, {**defaults("grid"), "pitch_x": 10, "pitch_y": 10, "anchor_corner": True})
    assert (round(pts[0].x), round(pts[0].y)) == (0, 0)  # 2x2 auto grid, first point at top-left corner


def test_grid_stagger_shifts_odd_rows():
    params = {**defaults("grid"), "cols": 2, "pitch_x": 10, "pitch_y": 10, "stagger": True, "serpentine": False}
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
