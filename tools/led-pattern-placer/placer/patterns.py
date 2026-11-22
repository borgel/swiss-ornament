"""Pattern registry. Each pattern turns (n, params) into n PathPoints centred on (0, 0).

Coordinates are mm with +Y up; tangents are degrees CCW from +X. Adding a pattern
means writing one generate function and registering it with its Param schema.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .geometry import PathPoint, allocate, distribute, polyline_length, resample_polyline


@dataclass(frozen=True)
class Param:
    name: str
    label: str
    kind: str  # 'float' | 'int' | 'bool' | 'choice'
    default: Any
    min: Optional[float] = None
    max: Optional[float] = None
    unit: str = ""
    choices: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Pattern:
    key: str
    label: str
    params: Tuple[Param, ...]
    generate: Callable[[int, Dict[str, Any]], List[PathPoint]]
    # Optional: human-readable notes about how n fits this pattern (shown in the status line).
    notes: Optional[Callable[[int, Dict[str, Any]], List[str]]] = None
    # Optional: faint guide curves (pattern frame, mm) drawn by the preview instead of the path.
    guides: Optional[Callable[[Dict[str, Any]], List[List[Tuple[float, float]]]]] = None
    # True if the pattern has rows it can snake (honours params["zigzag"]).
    rows: bool = False


REGISTRY: Dict[str, Pattern] = {}


def register(key: str, label: str, *params: Param, notes=None, guides=None, rows=False):
    def deco(fn):
        REGISTRY[key] = Pattern(key, label, tuple(params), fn, notes, guides, rows)
        return fn

    return deco


def defaults(key: str) -> Dict[str, Any]:
    return {p.name: p.default for p in REGISTRY[key].params}


def _dense(fn: Callable[[float], Tuple[float, float]], samples: int) -> List[Tuple[float, float]]:
    """Sample a parametric curve fn(t), t in [0, 1], into a polyline."""
    return [fn(i / samples) for i in range(samples + 1)]


# --- grid ------------------------------------------------------------------


@register(
    "grid",
    "Grid",
    Param("cols", "Columns (0 = auto)", "int", 0, 0, 1000),
    Param("pitch_x", "Pitch X", "float", 5.0, 0.0, 1000.0, "mm"),
    Param("pitch_y", "Pitch Y", "float", 5.0, 0.0, 1000.0, "mm"),
    Param("stagger", "Stagger odd rows (hex)", "bool", False),
    Param("anchor_corner", "Anchor at top-left corner", "bool", False),
    rows=True,
)
def grid(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    if n <= 0:
        return []
    cols = int(p["cols"]) or math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    px, py = float(p["pitch_x"]), float(p["pitch_y"])
    shift = px / 2 if p["stagger"] and rows > 1 else 0.0
    if p["anchor_corner"]:
        cx, cy = 0.0, 0.0
    else:
        cx, cy = ((cols - 1) * px + shift) / 2, -(rows - 1) * py / 2
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        backwards = bool(p.get("zigzag")) and r % 2 == 1
        col = cols - 1 - c if backwards else c
        x = col * px + (px / 2 if p["stagger"] and r % 2 == 1 else 0.0)
        out.append(PathPoint(x - cx, -r * py - cy, 180.0 if backwards else 0.0, backwards))
    return out


# --- ring / flat torus -------------------------------------------------------


def _ring_radii(p: Dict[str, Any]) -> List[float]:
    return [max(0.0, float(p["radius"]) - k * float(p["ring_spacing"])) for k in range(int(p["rings"]))]


@register(
    "ring",
    "Ring / concentric rings",
    Param("radius", "Outer radius", "float", 20.0, 0.0, 1000.0, "mm"),
    Param("rings", "Number of rings", "int", 1, 1, 100),
    Param("ring_spacing", "Ring spacing", "float", 5.0, 0.0, 1000.0, "mm"),
    Param("start_angle", "Start angle", "float", 90.0, -360.0, 360.0, "deg"),
    Param("clockwise", "Clockwise", "bool", True),
    Param("distribution", "Distribution", "choice", "equal_pitch", choices=("equal_pitch", "equal_count")),
    guides=lambda p, n=0: [
        [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in range(361)] for r in _ring_radii(p)
    ],
    rows=True,
)
def ring(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    radii = _ring_radii(p)
    weights = radii if p["distribution"] == "equal_pitch" else [1.0] * len(radii)
    sign = -1.0 if p["clockwise"] else 1.0
    out = []
    for ring_i, (r, k) in enumerate(zip(radii, allocate(weights, n))):
        back = bool(p.get("zigzag")) and ring_i % 2 == 1
        s = -sign if back else sign
        for i in range(k):
            th = float(p["start_angle"]) + s * 360.0 * i / k
            t = math.radians(th)
            out.append(PathPoint(r * math.cos(t), r * math.sin(t), th + s * 90.0, back))
    return out


# --- spirals -----------------------------------------------------------------


@register(
    "archimedean",
    "Archimedean spiral",
    Param("inner_radius", "Inner radius", "float", 3.0, 0.0, 1000.0, "mm"),
    Param("outer_radius", "Outer radius", "float", 30.0, 0.0, 1000.0, "mm"),
    Param("turns", "Turns", "float", 3.0, 0.1, 100.0),
    Param("clockwise", "Clockwise", "bool", False),
    guides=lambda p, n=0: [_archimedean_curve(p)],
)
def archimedean(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    return resample_polyline(_archimedean_curve(p), n, closed=False)


def _archimedean_curve(p: Dict[str, Any]) -> List[Tuple[float, float]]:
    a, b, turns = float(p["inner_radius"]), float(p["outer_radius"]), float(p["turns"])
    sign = -1.0 if p["clockwise"] else 1.0

    def f(t: float) -> Tuple[float, float]:
        r, th = a + (b - a) * t, sign * 2 * math.pi * turns * t
        return r * math.cos(th), r * math.sin(th)

    return _dense(f, max(200, int(200 * turns)))


@register(
    "phyllotaxis",
    "Fibonacci / sunflower",
    Param("outer_radius", "Outer radius", "float", 30.0, 0.0, 1000.0, "mm"),
    Param("angle", "Divergence angle", "float", 137.508, 0.0, 360.0, "deg"),
)
def phyllotaxis(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    out = []
    for k in range(n):
        r = float(p["outer_radius"]) * math.sqrt((k + 0.5) / n)
        th = k * float(p["angle"])
        t = math.radians(th)
        out.append(PathPoint(r * math.cos(t), r * math.sin(t), th + 90.0))
    return out


PHI = (1 + math.sqrt(5)) / 2


@register(
    "golden",
    "Golden spiral",
    Param("inner_radius", "Inner radius", "float", 2.0, 0.01, 1000.0, "mm"),
    Param("outer_radius", "Outer radius", "float", 30.0, 0.01, 1000.0, "mm"),
    Param("clockwise", "Clockwise", "bool", False),
    guides=lambda p, n=0: [_golden_curve(p)],
)
def golden(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    return resample_polyline(_golden_curve(p), n, closed=False)


def _golden_curve(p: Dict[str, Any]) -> List[Tuple[float, float]]:
    a = max(float(p["inner_radius"]), 0.01)
    b = max(float(p["outer_radius"]), a)
    th_max = (math.pi / 2) * math.log(b / a) / math.log(PHI)
    sign = -1.0 if p["clockwise"] else 1.0

    def f(t: float) -> Tuple[float, float]:
        th = th_max * t
        r = a * PHI ** (2 * th / math.pi)
        return r * math.cos(sign * th), r * math.sin(sign * th)

    return _dense(f, 2000)


# --- projected 3D shapes -----------------------------------------------------

XYZ = Tuple[float, float, float]
Run = Tuple[List[Tuple[float, float]], bool]


def _rotate(v: XYZ, spin_deg: float, tilt_deg: float) -> XYZ:
    """Spin about +Y, then tilt about +X (positive tilt brings +Y toward the viewer, +Z)."""
    x, y, z = v
    s, c = math.sin(math.radians(spin_deg)), math.cos(math.radians(spin_deg))
    x, z = x * c + z * s, -x * s + z * c
    s, c = math.sin(math.radians(tilt_deg)), math.cos(math.radians(tilt_deg))
    y, z = y * c - z * s, y * s + z * c
    return x, y, z


def project_visible(
    points3d: Sequence[XYZ],
    closed: bool,
    tilt_deg: float,
    spin_deg: float,
    normals: Optional[Sequence[XYZ]] = None,
    cull: bool = True,
) -> List[Run]:
    """Orthographically project a 3D polyline, keeping only front-facing runs.

    Visibility is the rotated point's z (or the rotated normal's z when given) >= 0.
    A closed input stays closed only if every point is visible. Runs shorter than two
    points or with zero length are dropped. cull=False keeps the back side too.
    """
    rot = [_rotate(p, spin_deg, tilt_deg) for p in points3d]
    vis_src = [_rotate(nv, spin_deg, tilt_deg) for nv in normals] if normals is not None else rot
    # Tolerance: points exactly on the silhouette compute z ~ +-1e-16; keep both sides symmetric.
    eps = 1e-9 * max([1.0] + [abs(c) for v in vis_src for c in v])
    visible = [v[2] >= -eps or not cull for v in vis_src]
    xy = [(x, y) for x, y, _ in rot]
    if visible and all(visible):
        return [(xy, closed)]
    runs: List[List[int]] = []
    cur: List[int] = []
    for i, ok in enumerate(visible):
        if ok:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    if closed and len(runs) > 1 and visible[0] and visible[-1]:
        runs[0] = runs.pop() + runs[0]  # stitch the run that wraps past the start
    out: List[Run] = []
    for r in runs:
        poly = [xy[i] for i in r]
        if len(poly) >= 2 and polyline_length(poly, False) > 1e-9:
            out.append((poly, False))
    return out


def _mean(vals: Sequence[float]) -> float:
    return sum(vals) / len(vals)


def _as_guides(runs: List[Run]) -> List[List[Tuple[float, float]]]:
    return [list(poly) + ([poly[0]] if closed else []) for poly, closed in runs]


# --- globe -------------------------------------------------------------------


def _lat_deg(i: int, L: int) -> float:
    return -90.0 + 180.0 * (i + 1) / (L + 1)


def _lon_deg(j: int, M: int) -> float:
    return 360.0 * j / M


def _sphere(R: float, lat_deg: float, lon_deg: float) -> XYZ:
    la, lo = math.radians(lat_deg), math.radians(lon_deg)
    return R * math.cos(la) * math.sin(lo), R * math.sin(la), R * math.cos(la) * math.cos(lo)


def _globe_runs(p: Dict[str, Any], L: int, M: int) -> Tuple[List[Run], List[Run]]:
    """Visible latitude runs (top -> bottom) and meridian runs (left -> right)."""
    R, cull = float(p["radius"]), not p["show_back"]
    lat_runs: List[Run] = []
    for i in range(L):
        circle = [_sphere(R, _lat_deg(i, L), k) for k in range(360)]
        lat_runs += project_visible(circle, True, p["tilt"], p["spin"], cull=cull)
    lon_runs: List[Run] = []
    for j in range(M):
        meridian = [_sphere(R, -90.0 + k, _lon_deg(j, M)) for k in range(181)]
        lon_runs += project_visible(meridian, False, p["tilt"], p["spin"], cull=cull)
    lat_runs.sort(key=lambda r: -_mean([y for _, y in r[0]]))
    lon_runs.sort(key=lambda r: _mean([x for x, _ in r[0]]))
    return lat_runs, lon_runs


def _crossings(p: Dict[str, Any], L: int, M: int) -> List[PathPoint]:
    """Visible latitude x longitude crossings, in path order.

    lat_first: latitudes top -> bottom, each left -> right.
    lon_first: meridians left -> right, each top -> bottom.
    Tangent = projected eastward direction (along the latitude line).
    """
    R, tilt, spin = float(p["radius"]), p["tilt"], p["spin"]
    cells = []  # (lat index, lon index, PathPoint)
    for i in range(L):
        lat = _lat_deg(i, L)
        for j in range(M):
            lon = _lon_deg(j, M)
            x, y, z = _rotate(_sphere(R, lat, lon), spin, tilt)
            if z < -1e-9 * max(R, 1.0) and not p["show_back"]:
                continue
            lo = math.radians(lon)
            ex, ey, _ = _rotate((math.cos(lo), 0.0, -math.sin(lo)), spin, tilt)
            tan = math.degrees(math.atan2(ey, ex)) if math.hypot(ex, ey) > 1e-9 else 0.0
            cells.append((i, j, PathPoint(x, y, tan)))
    if p["order"] == "lat_first":
        cells.sort(key=lambda c: (-c[0], c[2].x))
        row_of = lambda c: c[0]  # noqa: E731
    else:
        col_x: Dict[int, List[float]] = {}
        for _, j, pt in cells:
            col_x.setdefault(j, []).append(pt.x)
        cells.sort(key=lambda c: (_mean(col_x[c[1]]), -c[0]))
        row_of = lambda c: c[1]  # noqa: E731
    pts = [c[2] for c in cells]
    if not p.get("zigzag"):
        return pts
    # Snake: every second *visible* row runs backwards and its LEDs turn around.
    if p["order"] == "lat_first":
        rows: List[List[PathPoint]] = []
        prev = None
        for c in cells:
            if row_of(c) != prev:
                rows.append([])
                prev = row_of(c)
            rows[-1].append(c[2])
    else:
        rows = _meridian_columns(cells, col_x)
    out: List[PathPoint] = []
    for i, row in enumerate(rows):
        if i % 2 == 1:
            row = [PathPoint(q.x, q.y, q.tangent_deg + 180.0, True) for q in reversed(row)]
        out.extend(row)
    return out


def _meridian_columns(cells, col_x: Dict[int, List[float]]) -> List[List[PathPoint]]:
    """Zigzag columns for lon-first order: one per meridian, left to right, top to bottom.

    Meridians with equal mean x (front/back pairs at spin 0) stay separate (tie-break on
    the meridian index), and stubs of back meridians peeking over a pole (fewer than half
    the longest column's crossings) join the nearest full column, so they don't count as
    columns of their own and break the alternation.
    """
    by_j: Dict[int, list] = {}
    for c in cells:
        by_j.setdefault(c[1], []).append(c)
    order = sorted(by_j, key=lambda j: (_mean(col_x[j]), j))
    longest = max(len(by_j[j]) for j in order)
    full = [j for j in order if 2 * len(by_j[j]) >= longest]
    for j in order:
        if j not in full:
            near = min(full, key=lambda f: abs(_mean(col_x[f]) - _mean(col_x[j])))
            by_j[near] = by_j[near] + by_j.pop(j)
    return [[c[2] for c in sorted(by_j[j], key=lambda c: (-c[0], c[2].x))] for j in full]


def _auto_grid(n: int, p: Dict[str, Any]) -> Tuple[int, int, int]:
    # generate, notes and guides all ask for the same fit on every preview refresh
    keys = ("radius", "tilt", "spin", "show_back", "lat_lines", "lon_lines")
    return _auto_grid_cached(n, tuple(float(p[k]) for k in keys))


@functools.lru_cache(maxsize=64)
def _auto_grid_cached(n: int, key: Tuple[float, ...]) -> Tuple[int, int, int]:
    p = dict(zip(("radius", "tilt", "spin", "show_back", "lat_lines", "lon_lines"), key))
    p["show_back"] = bool(p["show_back"])
    p["order"] = "lat_first"
    return _auto_grid_search(n, p)


def _auto_grid_search(n: int, p: Dict[str, Any]) -> Tuple[int, int, int]:
    """Smallest lat x lon grid whose visible crossings cover n, preferring square cells.

    Square cells means the latitude spacing 180/(L+1) matches the meridian spacing 360/M,
    i.e. M ~ 2(L+1). Returns (L, M, visible count).
    """
    best = None
    for L in range(1, math.isqrt(max(n, 1)) + 8):
        ideal = 2 * (L + 1)
        for M in range(max(2, ideal - 6), ideal + 7):
            if L * M < n:  # can never cover n
                continue
            k = len(_crossings(p, L, M))
            if k < n:
                continue
            score = (k - n, abs(M - ideal), L)
            if best is None or score < best[0]:
                best = (score, L, M, k)
    if best is None:  # n beyond the search window: fall back to the user's counts
        L, M = int(p["lat_lines"]), int(p["lon_lines"])
        return L, M, len(_crossings(p, L, M))
    return best[1], best[2], best[3]


def _globe_notes(n: int, p: Dict[str, Any]) -> List[str]:
    if p["distribution"] == "crossings_auto":
        L, M, k = _auto_grid(n, p)
        notes = [f"auto-fit: {L} latitudes × {M} longitudes ({k} visible crossings)"]
        if k > n:
            notes.append(f"{k - n} crossings left empty")
        return notes
    if p["distribution"] == "crossings":
        k = len(_crossings(p, int(p["lat_lines"]), int(p["lon_lines"])))
        if k < n:
            return [f"only {k} visible crossings for {n} LEDs"]
        if k > n:
            return [f"{k - n} of {k} crossings left empty"]
    return []


def _globe_guides(p: Dict[str, Any], n: int = 0) -> List[List[Tuple[float, float]]]:
    if p["distribution"] == "crossings_auto" and n:
        L, M, _ = _auto_grid(n, p)
    else:
        L, M = int(p["lat_lines"]), int(p["lon_lines"])
    lat_runs, lon_runs = _globe_runs(p, L, M)
    return _as_guides(lat_runs + lon_runs)


@register(
    "globe",
    "Globe (lat / long)",
    Param("radius", "Radius", "float", 30.0, 0.0, 1000.0, "mm"),
    Param(
        "distribution",
        "LEDs go",
        "choice",
        "crossings_auto",
        choices=("crossings_auto", "crossings", "along_lines"),
    ),
    Param("lat_lines", "Latitude lines", "int", 5, 0, 100),
    Param("lon_lines", "Longitude lines (all the way around)", "int", 12, 0, 200),
    Param("tilt", "Tilt", "float", 20.0, -90.0, 90.0, "deg"),
    Param("spin", "Spin", "float", 0.0, -360.0, 360.0, "deg"),
    Param("order", "Path order", "choice", "lat_first", choices=("lat_first", "lon_first")),
    Param("show_back", "Show back side", "bool", False),
    notes=_globe_notes,
    guides=_globe_guides,
    rows=True,
)
def globe(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    """LEDs at lat/long crossings (auto-fit grid or the user's counts) or spread along the lines.

    'crossings' may return fewer than n points when the grid is too small; the caller
    leaves the extra footprints where they are.
    """
    if p["distribution"] == "crossings_auto":
        L, M, _ = _auto_grid(n, p)
        return _crossings(p, L, M)[:n]
    if p["distribution"] == "crossings":
        return _crossings(p, int(p["lat_lines"]), int(p["lon_lines"]))[:n]
    lat_runs, lon_runs = _globe_runs(p, int(p["lat_lines"]), int(p["lon_lines"]))
    runs = lat_runs + lon_runs if p["order"] == "lat_first" else lon_runs + lat_runs
    return distribute(runs, n, bool(p.get("zigzag")))


# --- torus -------------------------------------------------------------------


def _torus_runs(p: Dict[str, Any]) -> Tuple[List[Run], List[Run]]:
    R, r = float(p["major_radius"]), float(p["minor_radius"])

    def surf(u_deg: float, v_deg: float) -> Tuple[XYZ, XYZ]:
        u, v = math.radians(u_deg), math.radians(v_deg)
        nrm = (math.cos(v) * math.cos(u), math.cos(v) * math.sin(u), math.sin(v))
        pt = ((R + r * math.cos(v)) * math.cos(u), (R + r * math.cos(v)) * math.sin(u), r * math.sin(v))
        return pt, nrm

    def runs_for(samples: List[Tuple[XYZ, XYZ]]) -> List[Run]:
        return project_visible(
            [s[0] for s in samples], True, p["tilt"], 0.0, normals=[s[1] for s in samples], cull=not p["show_back"]
        )

    major: List[Run] = []
    for k in range(int(p["major_rings"])):
        v = 360.0 * k / int(p["major_rings"])
        major += runs_for([surf(u, v) for u in range(360)])
    tube: List[Run] = []
    for k in range(int(p["tube_rings"])):
        u = 360.0 * k / int(p["tube_rings"])
        tube += runs_for([surf(u, v) for v in range(360)])
    return major, tube


def _torus_guides(p: Dict[str, Any], n: int = 0) -> List[List[Tuple[float, float]]]:
    major, tube = _torus_runs(p)
    return _as_guides(major + tube)


@register(
    "torus3d",
    "Torus (3D look)",
    Param("major_radius", "Major radius", "float", 25.0, 0.0, 1000.0, "mm"),
    Param("minor_radius", "Tube radius", "float", 8.0, 0.0, 1000.0, "mm"),
    Param("tilt", "Tilt", "float", 60.0, -90.0, 90.0, "deg"),
    Param("tube_rings", "Rings around the tube", "int", 8, 0, 200),
    Param("major_rings", "Rings around the hole", "int", 3, 0, 100),
    Param("order", "Path order", "choice", "major_first", choices=("major_first", "tube_first")),
    Param("show_back", "Show back side", "bool", False),
    guides=_torus_guides,
    rows=True,
)
def torus3d(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    major, tube = _torus_runs(p)
    runs = major + tube if p["order"] == "major_first" else tube + major
    return distribute(runs, n, bool(p.get("zigzag")))
