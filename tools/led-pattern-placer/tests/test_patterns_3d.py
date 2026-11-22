import math

from placer.patterns import REGISTRY, defaults, project_visible


def test_registered_after_2d():
    assert list(REGISTRY)[5:7] == ["globe", "torus3d"]


def test_globe_points_inside_disc_and_exact_count():
    for tilt in (0, 20, 89):
        pts = REGISTRY["globe"].generate(60, {**defaults("globe"), "tilt": tilt})
        assert len(pts) == 60
        assert all(math.hypot(p.x, p.y) <= 30 + 1e-6 for p in pts)


def test_globe_tilt_zero_latitudes_project_to_horizontal_lines():
    params = {**defaults("globe"), "distribution": "along_lines", "lat_lines": 1, "lon_lines": 0, "tilt": 0}
    pts = REGISTRY["globe"].generate(10, params)
    assert all(abs(p.y) < 1e-6 for p in pts)


def test_globe_latitude_lines_bunch_toward_poles():
    # orthographic: lat lines at -60,-30,0,30,60 deg project to y = R*sin(lat)
    params = {**defaults("globe"), "distribution": "along_lines", "lat_lines": 5, "lon_lines": 0, "tilt": 0}
    ys = sorted({round(p.y, 3) for p in REGISTRY["globe"].generate(50, params)})
    assert ys == [-25.981, -15.0, 0.0, 15.0, 25.981]


def test_globe_lat_first_orders_top_to_bottom():
    params = {**defaults("globe"), "distribution": "along_lines", "lat_lines": 3, "lon_lines": 0, "tilt": 0}
    ys = [p.y for p in REGISTRY["globe"].generate(30, params)]
    assert ys[0] > 0 > ys[-1]


def test_globe_drops_zero_length_runs():
    # lambda=180 meridian touches z=0 only at the poles: must not yield points
    params = {**defaults("globe"), "distribution": "along_lines", "lat_lines": 0, "lon_lines": 2, "tilt": 0}
    pts = REGISTRY["globe"].generate(10, params)
    assert all(abs(p.x) < 1e-6 for p in pts)  # only the lambda=0 meridian (x=0) remains


def test_globe_tilted_polar_latitude_is_closed_no_duplicate():
    # tilt 60: the +60 deg latitude circle faces the viewer completely -> closed loop
    params = {**defaults("globe"), "distribution": "along_lines", "lat_lines": 5, "lon_lines": 0, "tilt": 60}
    pts = REGISTRY["globe"].generate(200, params)
    rounded = [(round(p.x, 6), round(p.y, 6)) for p in pts]
    assert len(set(rounded)) == len(rounded)


def test_project_visible_full_circle_stays_closed():
    circle = [(10 * math.cos(t), 10 * math.sin(t), 5) for t in [i * math.pi / 50 for i in range(100)]]
    ((poly, closed),) = project_visible(circle, True, 0, 0)
    assert closed


def test_project_visible_splits_back_half_off():
    circle = [(10 * math.cos(t), 0, 10 * math.sin(t)) for t in [i * math.pi / 50 for i in range(100)]]
    runs = project_visible(circle, True, 0, 0)
    assert len(runs) == 1 and runs[0][1] is False
    assert all(-10 - 1e-9 <= x <= 10 + 1e-9 for x, _ in runs[0][0])


def test_torus3d_count_and_finite():
    pts = REGISTRY["torus3d"].generate(80, defaults("torus3d"))
    assert len(pts) == 80 and all(math.isfinite(p.x) and math.isfinite(p.y) for p in pts)


def test_torus3d_face_on_is_flat_rings():
    # tilt 0 = looking straight down the axis: major rings are concentric circles
    params = {**defaults("torus3d"), "tilt": 0, "major_rings": 1, "tube_rings": 0}
    pts = REGISTRY["torus3d"].generate(24, params)
    rs = {round(math.hypot(p.x, p.y), 6) for p in pts}
    assert rs == {33.0}  # outer equator: R + r = 25 + 8


def test_project_visible_show_back_keeps_everything():
    circle = [(10 * math.cos(t), 0, 10 * math.sin(t)) for t in [i * math.pi / 50 for i in range(100)]]
    ((poly, closed),) = project_visible(circle, True, 0, 0, cull=False)
    assert closed and len(poly) == 100


def test_globe_show_back_includes_hidden_half_of_equator():
    # tilt 30: front half of the equator projects below centre (y<0), back half above (y>0)
    params = {**defaults("globe"), "distribution": "along_lines", "lat_lines": 1, "lon_lines": 0, "tilt": 30}
    assert not any(p.y > 1e-6 for p in REGISTRY["globe"].generate(20, params))
    both = REGISTRY["globe"].generate(20, {**params, "show_back": True})
    assert len(both) == 20 and any(p.y > 1e-6 for p in both)


def test_torus3d_show_back_includes_hidden_half():
    # outer equator (v=0) at tilt 60: front-facing half has y>=0, back-facing half y<0
    params = {**defaults("torus3d"), "tube_rings": 0, "major_rings": 1, "tilt": 60}
    assert not any(p.y < -1e-6 for p in REGISTRY["torus3d"].generate(40, params))
    both = REGISTRY["torus3d"].generate(40, {**params, "show_back": True})
    assert len(both) == 40 and any(p.y < -1e-6 for p in both)


def test_show_back_defaults_off():
    assert defaults("globe")["show_back"] is False and defaults("torus3d")["show_back"] is False


def test_torus_zigzag_flips_alternate_runs_and_off_is_unchanged():
    T = REGISTRY["torus3d"]
    d = defaults("torus3d")
    plain = T.generate(30, d)
    assert plain == T.generate(30, {**d, "zigzag": False})
    zz = T.generate(30, {**d, "zigzag": True})
    assert len(zz) == 30 and any(p.flipped for p in zz) and not all(p.flipped for p in zz)
