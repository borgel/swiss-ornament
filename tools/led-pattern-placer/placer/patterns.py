"""Pattern registry. Each pattern turns (n, params) into n PathPoints centred on (0, 0).

Coordinates are mm with +Y up; tangents are degrees CCW from +X. Adding a pattern
means writing one generate function and registering it with its Param schema.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from .geometry import PathPoint, allocate, resample_polyline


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
