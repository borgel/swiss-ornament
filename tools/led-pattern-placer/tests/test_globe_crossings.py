import math

import pytest

from placer.patterns import REGISTRY, defaults

G = REGISTRY["globe"]


def P(**kw):
    return {**defaults("globe"), **kw}


def test_default_distribution_is_auto_crossings_and_12_meridians():
    d = defaults("globe")
    assert d["distribution"] == "crossings_auto" and d["lon_lines"] == 12


@pytest.mark.parametrize("n", [1, 7, 30, 64, 200])
def test_auto_always_places_every_led(n):
    pts = G.generate(n, P())
    assert len(pts) == n
    assert len({(round(p.x, 6), round(p.y, 6)) for p in pts}) == n


def test_auto_30_at_tilt_20_finds_an_exact_grid():
    assert len(G.generate(30, P())) == 30
    assert G.notes(30, P()) == ["auto-fit: 6 latitudes × 10 longitudes (30 visible crossings)"]


def test_crossings_are_left_right_symmetric_at_spin_0():
    # Points on the silhouette (lon 90 and 270) must both survive culling.
    pts = G.generate(1000, P(distribution="crossings", lat_lines=5, lon_lines=12, tilt=0))
    xs = sorted(round(p.x, 6) for p in pts)
    assert xs == sorted(-x for x in xs)


@pytest.mark.parametrize("n", range(20, 41))
def test_auto_reports_grid_and_empty_crossings(n):
    import re

    notes = G.notes(n, P())
    m = re.match(r"auto-fit: (\d+) latitudes × (\d+) longitudes \((\d+) visible crossings\)", notes[0])
    assert m, notes
    k = int(m.group(3))
    assert k >= n
    assert (f"{k - n} crossings left empty" in notes) == (k > n)


def test_crossings_lie_on_the_crossings():
    # tilt 0, one latitude (equator) x 4 meridians: 0, 90, 270 visible (180 is behind)
    pts = G.generate(3, P(distribution="crossings", lat_lines=1, lon_lines=4, tilt=0))
    assert sorted((round(p.x, 6), round(p.y, 6)) for p in pts) == [(-30.0, 0.0), (0.0, 0.0), (30.0, 0.0)]


def test_crossings_fewer_than_leds_returns_fewer_and_says_so():
    params = P(distribution="crossings", lat_lines=1, lon_lines=4, tilt=0)
    assert len(G.generate(5, params)) == 3
    assert G.notes(5, params) == ["only 3 visible crossings for 5 LEDs"]


def test_crossings_more_than_leds_notes_empty_ones():
    params = P(distribution="crossings", lat_lines=5, lon_lines=12, tilt=0)
    assert len(G.generate(20, params)) == 20
    assert G.notes(20, params) == ["15 of 35 crossings left empty"]


def test_crossings_lat_first_reads_top_to_bottom_left_to_right():
    pts = G.generate(30, P(distribution="crossings", lat_lines=5, lon_lines=12, tilt=0))
    rows = [round(p.y, 6) for p in pts]
    assert rows == sorted(rows, reverse=True)
    first_row = [p.x for p in pts if round(p.y, 6) == rows[0]]
    assert first_row == sorted(first_row)


def test_crossings_lon_first_reads_left_to_right_top_to_bottom():
    pts = G.generate(30, P(distribution="crossings", lat_lines=5, lon_lines=12, tilt=0, order="lon_first"))
    # tilt 0: recover each point's longitude; the first meridian (5 latitudes) is the leftmost (-90 deg)
    def lon(p):
        return math.degrees(math.asin(max(-1.0, min(1.0, p.x / (30 * math.sqrt(max(1e-12, 1 - (p.y / 30) ** 2)))))))

    assert [round(lon(p)) for p in pts[:5]] == [-90] * 5
    assert len({round(lon(p)) for p in pts[:5]}) == 1 and round(lon(pts[5])) == -60


def test_crossings_respect_show_back():
    front = G.generate(1000, P(distribution="crossings", lat_lines=1, lon_lines=4, tilt=0))
    both = G.generate(1000, P(distribution="crossings", lat_lines=1, lon_lines=4, tilt=0, show_back=True))
    assert len(front) == 3 and len(both) == 4


def test_along_lines_still_available():
    pts = G.generate(30, P(distribution="along_lines"))
    assert len(pts) == 30


def test_globe_and_torus_have_guides_others_do_not():
    assert G.guides(P()) and REGISTRY["torus3d"].guides(defaults("torus3d"))
    assert REGISTRY["grid"].guides is None


def test_auto_grid_search_is_cached_across_generate_notes_guides():
    from placer import patterns

    patterns._auto_grid_cached.cache_clear()
    params = P(tilt=27.5)
    G.generate(50, params)
    G.notes(50, params)
    G.guides(params, 50)
    info = patterns._auto_grid_cached.cache_info()
    assert info.misses == 1 and info.hits == 2


def _rows(pts, key):
    """Group consecutive points by a rounded coordinate (row id)."""
    out = []
    for p in pts:
        k = round(key(p), 3)
        if not out or out[-1][0] != k:
            out.append((k, []))
        out[-1][1].append(p)
    return [r for _, r in out]


def test_crossings_zigzag_lat_rows_snake():
    params = P(distribution="crossings", lat_lines=4, lon_lines=12, tilt=0.0)
    plain = G.generate(200, params)
    zz = G.generate(200, {**params, "zigzag": True})
    assert sorted((round(p.x, 6), round(p.y, 6)) for p in zz) == sorted((round(p.x, 6), round(p.y, 6)) for p in plain)
    rows = _rows(zz, lambda p: p.y)
    assert len(rows) == 4
    for i, row in enumerate(rows):
        xs = [p.x for p in row]
        assert xs == sorted(xs, reverse=(i % 2 == 1))
        assert all(p.flipped == (i % 2 == 1) for p in row)
    # flipped points face the other way along the row
    assert round((rows[1][0].tangent_deg - rows[0][0].tangent_deg) % 360) == 180


def test_crossings_zigzag_lon_columns_snake():
    params = P(distribution="crossings", lat_lines=4, lon_lines=12, tilt=0.0, order="lon_first", zigzag=True)
    pts = G.generate(200, params)
    cols = []  # a meridian's x varies with latitude, so split on the flag instead
    for i, p in enumerate(pts):
        if i == 0 or p.flipped != pts[i - 1].flipped:
            cols.append([])
        cols[-1].append(p)
    assert len(cols) >= 3
    for i, col in enumerate(cols):
        ys = [p.y for p in col]
        assert ys == sorted(ys, reverse=(i % 2 == 0))  # first column top -> bottom
        assert all(p.flipped == (i % 2 == 1) for p in col)


def _flag_runs(pts):
    runs = []
    for k, p in enumerate(pts):
        if k == 0 or p.flipped != pts[k - 1].flipped:
            runs.append([])
        runs[-1].append(p)
    return runs


ZZ_CASES = [
    dict(order=order, spin=spin, show_back=back, tilt=tilt)
    for order in ("lat_first", "lon_first")
    for spin in (0.0, 7.0)
    for back in (False, True)
    for tilt in (20.0, 70.0)
    # At steep tilt latitude rows project as rings; lat-first sorts a ring by x, which
    # interleaves its near and far sides (pre-existing order, not a zigzag concern).
    if not (order == "lat_first" and tilt > 45)
]


@pytest.mark.parametrize("case", ZZ_CASES, ids=lambda c: "-".join(str(v) for v in c.values()))
@pytest.mark.parametrize("dist", [dict(distribution="crossings_auto", n=30),
                                  dict(distribution="crossings", lat_lines=5, lon_lines=12, n=500)])
def test_crossings_zigzag_is_a_continuous_snake(case, dist):
    dist = dict(dist)
    n = dist.pop("n")
    R = 30.0
    pts = G.generate(n, P(radius=R, zigzag=True, **case, **dist))
    runs = _flag_runs(pts)
    assert len(runs) >= 2
    sweep = (lambda q: q.x) if case["order"] == "lat_first" else (lambda q: -q.y)
    for k, run in enumerate(runs):
        # a row/column is never a lone LED turned the other way (no per-LED flip-flopping)
        assert len(run) >= 2 or k == len(runs) - 1, (k, [len(r) for r in runs])
        # each run travels one way: forward on even runs, backward on odd ones
        # (at steep tilt meridians project as spokes round the pole: no up/down sweep)
        if len(run) >= 2 and not case["show_back"] and case["tilt"] < 45:
            d = sweep(run[-1]) - sweep(run[0])
            assert (d > 0) == (k % 2 == 0), (k, d)
    for a, b in zip(runs, runs[1:]) if case["tilt"] < 45 else ():
        # the chain continues near where the last row ended (no jump across the globe)
        assert math.hypot(a[-1].x - b[0].x, a[-1].y - b[0].y) < R, ([len(r) for r in runs])


def test_along_lines_zigzag_reverses_odd_runs():
    params = P(distribution="along_lines")
    plain = G.generate(40, params)
    zz = G.generate(40, {**params, "zigzag": True})
    assert len(zz) == 40 and any(p.flipped for p in zz) and not all(p.flipped for p in zz)
    assert not any(p.flipped for p in plain)
