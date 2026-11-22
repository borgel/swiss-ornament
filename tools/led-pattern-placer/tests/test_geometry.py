from placer.geometry import distribute, resample_polyline


def test_resample_open_line_even_spacing():
    pts = resample_polyline([(0, 0), (10, 0)], 5, closed=False)
    assert [round(p.x, 6) for p in pts] == [1, 3, 5, 7, 9]
    assert all(abs(p.tangent_deg) < 1e-9 for p in pts)


def test_resample_open_single_point_is_midpoint():
    (p,) = resample_polyline([(0, 0), (0, 10)], 1, closed=False)
    assert (round(p.x, 6), round(p.y, 6), round(p.tangent_deg, 6)) == (0, 5, 90)


def test_resample_closed_square_no_duplicate_endpoint():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    pts = resample_polyline(sq, 4, closed=True)
    assert [(round(p.x), round(p.y)) for p in pts] == [(0, 0), (10, 0), (10, 10), (0, 10)]


def test_distribute_proportional_and_exact_count():
    a = ([(0, 0), (30, 0)], False)
    b = ([(0, 5), (10, 5)], False)
    pts = distribute([a, b], 4)
    assert len(pts) == 4 and sum(1 for p in pts if p.y == 0) == 3


def test_distribute_zero_and_degenerate():
    assert distribute([([(0, 0), (10, 0)], False)], 0) == []
    assert len(distribute([([(1, 1), (1, 1)], False)], 3)) == 3


def test_distribute_no_polylines():
    assert len(distribute([], 2)) == 2


from placer.geometry import simplify_polyline  # noqa: E402


def test_simplify_straight_line_keeps_only_endpoints():
    pts = [(i * 0.1, 0.0) for i in range(101)]
    assert simplify_polyline(pts, 0.02) == [(0.0, 0.0), (10.0, 0.0)]


def test_simplify_keeps_corners():
    pts = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]
    assert simplify_polyline(pts, 0.02) == [(0, 0), (2, 0), (2, 2)]


def test_simplify_circle_fewer_points_within_tolerance():
    import math

    circle = [(30 * math.cos(math.radians(a)), 30 * math.sin(math.radians(a))) for a in range(361)]
    out = simplify_polyline(circle, 0.02)
    assert 20 < len(out) < 200
    # every original point is within tolerance of the simplified polyline
    def dist_to_seg(p, a, b):
        ax, ay = a; bx, by = b; px, py = p
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        return math.hypot(px - ax - t * dx, py - ay - t * dy)
    assert all(min(dist_to_seg(p, a, b) for a, b in zip(out, out[1:])) <= 0.02 + 1e-9 for p in circle)


def test_simplify_short_inputs_unchanged():
    assert simplify_polyline([(0, 0)], 0.02) == [(0, 0)]
    assert simplify_polyline([], 0.02) == []


def test_distribute_zigzag_reverses_odd_runs():
    from placer.geometry import distribute

    runs = [([(0, 0), (10, 0)], False), ([(0, -5), (10, -5)], False)]
    pts = distribute(runs, 4, zigzag=True)
    assert [(round(p.x, 6), round(p.y, 6)) for p in pts] == [(2.5, 0), (7.5, 0), (7.5, -5), (2.5, -5)]
    assert [p.flipped for p in pts] == [False, False, True, True]
    assert [round(p.tangent_deg) % 360 for p in pts] == [0, 0, 180, 180]


def test_distribute_zigzag_closed_run_keeps_start():
    from placer.geometry import distribute

    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    a = distribute([(sq, True), (sq, True)], 8)
    b = distribute([(sq, True), (sq, True)], 8, zigzag=True)
    assert (b[4].x, b[4].y) == (a[4].x, a[4].y) == (0, 0)
    assert (round(b[5].x, 6), round(b[5].y, 6)) == (0, 10)  # walks the square the other way
