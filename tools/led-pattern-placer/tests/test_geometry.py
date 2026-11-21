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
