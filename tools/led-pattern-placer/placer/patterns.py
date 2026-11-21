"""Pattern registry. Each pattern turns (n, params) into n PathPoints centred on (0, 0).

Coordinates are mm with +Y up; tangents are degrees CCW from +X. Adding a pattern
means writing one generate function and registering it with its Param schema.
"""
from __future__ import annotations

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


REGISTRY: Dict[str, Pattern] = {}


def register(key: str, label: str, *params: Param):
    def deco(fn):
        REGISTRY[key] = Pattern(key, label, tuple(params), fn)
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
    Param("serpentine", "Serpentine order", "bool", True),
    Param("anchor_corner", "Anchor at top-left corner", "bool", False),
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
        backwards = p["serpentine"] and r % 2 == 1
        col = cols - 1 - c if backwards else c
        x = col * px + (px / 2 if p["stagger"] and r % 2 == 1 else 0.0)
        out.append(PathPoint(x - cx, -r * py - cy, 180.0 if backwards else 0.0))
    return out


# --- ring / flat torus -------------------------------------------------------


@register(
    "ring",
    "Ring / concentric rings",
    Param("radius", "Outer radius", "float", 20.0, 0.0, 1000.0, "mm"),
    Param("rings", "Number of rings", "int", 1, 1, 100),
    Param("ring_spacing", "Ring spacing", "float", 5.0, 0.0, 1000.0, "mm"),
    Param("start_angle", "Start angle", "float", 90.0, -360.0, 360.0, "deg"),
    Param("clockwise", "Clockwise", "bool", True),
    Param("distribution", "Distribution", "choice", "equal_pitch", choices=("equal_pitch", "equal_count")),
)
def ring(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    radii = [max(0.0, float(p["radius"]) - k * float(p["ring_spacing"])) for k in range(int(p["rings"]))]
    weights = radii if p["distribution"] == "equal_pitch" else [1.0] * len(radii)
    sign = -1.0 if p["clockwise"] else 1.0
    out = []
    for r, k in zip(radii, allocate(weights, n)):
        for i in range(k):
            th = float(p["start_angle"]) + sign * 360.0 * i / k
            t = math.radians(th)
            out.append(PathPoint(r * math.cos(t), r * math.sin(t), th + sign * 90.0))
    return out


# --- spirals -----------------------------------------------------------------


@register(
    "archimedean",
    "Archimedean spiral",
    Param("inner_radius", "Inner radius", "float", 3.0, 0.0, 1000.0, "mm"),
    Param("outer_radius", "Outer radius", "float", 30.0, 0.0, 1000.0, "mm"),
    Param("turns", "Turns", "float", 3.0, 0.1, 100.0),
    Param("clockwise", "Clockwise", "bool", False),
)
def archimedean(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    a, b, turns = float(p["inner_radius"]), float(p["outer_radius"]), float(p["turns"])
    sign = -1.0 if p["clockwise"] else 1.0

    def f(t: float) -> Tuple[float, float]:
        r, th = a + (b - a) * t, sign * 2 * math.pi * turns * t
        return r * math.cos(th), r * math.sin(th)

    return resample_polyline(_dense(f, max(200, int(200 * turns))), n, closed=False)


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
)
def golden(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    a = max(float(p["inner_radius"]), 0.01)
    b = max(float(p["outer_radius"]), a)
    th_max = (math.pi / 2) * math.log(b / a) / math.log(PHI)
    sign = -1.0 if p["clockwise"] else 1.0

    def f(t: float) -> Tuple[float, float]:
        th = th_max * t
        r = a * PHI ** (2 * th / math.pi)
        return r * math.cos(sign * th), r * math.sin(sign * th)

    return resample_polyline(_dense(f, 2000), n, closed=False)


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
    visible = [v[2] >= 0 or not cull for v in vis_src]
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


@register(
    "globe",
    "Globe (lat / long)",
    Param("radius", "Radius", "float", 30.0, 0.0, 1000.0, "mm"),
    Param("lat_lines", "Latitude lines", "int", 5, 0, 100),
    Param("lon_lines", "Longitude lines", "int", 6, 0, 100),
    Param("tilt", "Tilt", "float", 20.0, -90.0, 90.0, "deg"),
    Param("spin", "Spin", "float", 0.0, -360.0, 360.0, "deg"),
    Param("order", "Path order", "choice", "lat_first", choices=("lat_first", "lon_first")),
    Param("show_back", "Show back side", "bool", False),
)
def globe(n: int, p: Dict[str, Any]) -> List[PathPoint]:
    R = float(p["radius"])
    L, M = int(p["lat_lines"]), int(p["lon_lines"])

    def sphere(lat_deg: float, lon_deg: float) -> XYZ:
        la, lo = math.radians(lat_deg), math.radians(lon_deg)
        return R * math.cos(la) * math.sin(lo), R * math.sin(la), R * math.cos(la) * math.cos(lo)

    lat_runs: List[Run] = []
    for i in range(L):
        lat = -90.0 + 180.0 * (i + 1) / (L + 1)
        circle = [sphere(lat, k) for k in range(360)]
        lat_runs += project_visible(circle, True, p["tilt"], p["spin"], cull=not p["show_back"])
    lon_runs: List[Run] = []
    for j in range(M):
        lon = 360.0 * j / M
        meridian = [sphere(-90.0 + k, lon) for k in range(181)]
        lon_runs += project_visible(meridian, False, p["tilt"], p["spin"], cull=not p["show_back"])
    lat_runs.sort(key=lambda r: -_mean([y for _, y in r[0]]))
    lon_runs.sort(key=lambda r: _mean([x for x, _ in r[0]]))
    runs = lat_runs + lon_runs if p["order"] == "lat_first" else lon_runs + lat_runs
    return distribute(runs, n)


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
)
def torus3d(n: int, p: Dict[str, Any]) -> List[PathPoint]:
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
    runs = major + tube if p["order"] == "major_first" else tube + major
    return distribute(runs, n)
