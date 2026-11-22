"""Turn a pattern plus options into concrete footprint placements.

Pipeline (order matters, see the design doc):
  sort targets -> generate -> reverse -> roll by index_offset -> rotate/mirror
  -> per-point visual angle -> side -> KiCad orientation -> anchor -> overlaps
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .geometry import PathPoint, simplify_polyline
from .ordering import natural_key
from .patterns import REGISTRY

ANCHOR_MODES = ("marker", "first", "centroid", "drill_origin", "grid_origin", "manual")
ROT_MODES = ("keep", "fixed", "radial_out", "radial_in", "tangent")
SIDE_MODES = ("keep", "front", "back", "alternate", "split")
LINE_LAYERS = (
    "User.1", "User.2", "User.3", "User.4", "User.5", "User.6", "User.7", "User.8", "User.9",
    "User.Drawings", "User.Comments", "F.Silkscreen", "B.Silkscreen", "F.Fab", "B.Fab",
)
# Footprint fields the dialog can bulk-edit: the four the API exposes, plus the free
# "${REFERENCE}" text items many footprints carry (e.g. a second designator on Fab).
REF_TEXT = "${REFERENCE} text"
FIELD_NAMES = ("Reference", "Value", "Datasheet", "Description", REF_TEXT)
FIELD_VIS = ("leave", "show", "hide")
FIELD_POS = ("leave", "center")  # center: text anchor on the footprint origin
FIELD_LAYERS = ("leave", "Silkscreen (side)", "Fab (side)", "User.Drawings", "User.Comments") + tuple(
    f"User.{i}" for i in range(1, 10)
)
_SIDED = {"Silkscreen (side)": "Silkscreen", "Fab (side)": "Fab"}


def resolve_field_layer(choice: str, side: str) -> Optional[str]:
    """Board layer name for a field-layer choice on a footprint on `side`; None = leave."""
    if choice == "leave":
        return None
    if choice in _SIDED:
        return ("B." if side == "back" else "F.") + _SIDED[choice]
    return choice


@dataclass(frozen=True)
class Target:
    """A footprint to place, as read from the board (board mm, +Y down; KiCad degrees)."""

    ref: str
    x: float
    y: float
    orientation: float
    side: str  # 'front' | 'back'
    uid: str = ""  # KiCad item id, so duplicate designators still resolve to the selected part


@dataclass
class Options:
    pattern: str
    params: Dict[str, Any]
    rotation_deg: float = 0.0
    mirror_x: bool = False
    reverse: bool = False
    index_offset: int = 0
    zigzag: bool = False  # snake rows and turn reversed rows 180 deg (row patterns only)
    anchor_mode: str = "marker"
    anchor_xy: Tuple[float, float] = (0.0, 0.0)  # board mm; resolved by the caller for marker/origins/manual
    rot_mode: str = "keep"
    rot_fixed: float = 0.0
    rot_offset: float = 0.0
    side_mode: str = "keep"
    side_start_back: bool = False
    min_spacing: float = 2.0
    draw_lines: bool = False
    lines_layer: str = "User.1"
    lines_width: float = 0.1
    field_vis: Tuple[str, ...] = ("leave",) * len(FIELD_NAMES)  # per FIELD_NAMES: FIELD_VIS
    field_layer: Tuple[str, ...] = ("leave",) * len(FIELD_NAMES)  # per FIELD_NAMES: FIELD_LAYERS
    field_pos: Tuple[str, ...] = ("leave",) * len(FIELD_NAMES)  # per FIELD_NAMES: FIELD_POS


@dataclass(frozen=True)
class Placement:
    ref: str
    x: float  # board mm, +Y down
    y: float
    orientation: float  # KiCad degrees
    side: str
    px: float  # pattern frame mm, +Y up (for the preview)
    py: float
    visual_deg: float  # on-screen direction of the footprint's local +X (for the preview)
    uid: str = ""


@dataclass
class Plan:
    placements: List[Placement] = field(default_factory=list)
    overlaps: List[Tuple[str, str]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    path: List[Tuple[float, float]] = field(default_factory=list)  # pattern-frame points, path order
    guides: List[List[Tuple[float, float]]] = field(default_factory=list)  # pattern-frame guide curves
    anchor: Tuple[float, float] = (0.0, 0.0)  # board mm of the pattern origin


def normalize_deg(a: float) -> float:
    """Normalize to (-180, 180]."""
    a = math.fmod(a, 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a + 0.0  # turn -0.0 into 0.0


def kicad_orientation(visual_deg: float, side: str) -> float:
    """KiCad orientation that makes a footprint's local +X point at visual_deg on screen.

    Back-side rule comes from the Task 1 spike (see README "Implementation notes").
    """
    return normalize_deg(visual_deg)


def _rotate_point(p: PathPoint, deg: float, mirror_x: bool) -> PathPoint:
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    x, y, tan = p.x * c - p.y * s, p.x * s + p.y * c, p.tangent_deg + deg
    if mirror_x:
        x, tan = -x, 180.0 - tan
    return PathPoint(x, y, tan, p.flipped)


def _visual_angle(p: PathPoint, target: Target, opts: Options, zigzag: bool) -> float:
    mode = opts.rot_mode
    if mode == "fixed":
        a = opts.rot_fixed
    elif mode in ("radial_out", "radial_in"):
        a = math.degrees(math.atan2(p.y, p.x)) if math.hypot(p.x, p.y) >= 1e-9 else p.tangent_deg
        if mode == "radial_in":
            a += 180.0
    elif mode == "tangent":
        a = p.tangent_deg
    else:
        raise ValueError(f"unknown rot_mode {mode!r}")
    if zigzag and p.flipped and mode != "tangent":
        a += 180.0  # the tangent already points along the reversed row
    return a + opts.rot_offset


def _side(i: int, n: int, target: Target, opts: Options) -> str:
    mode = opts.side_mode
    if mode == "keep":
        return target.side
    if mode in ("front", "back"):
        return mode
    if mode == "alternate":
        first = i % 2 == 0
    elif mode == "split":
        first = i < math.ceil(n / 2)
    else:
        raise ValueError(f"unknown side_mode {mode!r}")
    if opts.side_start_back:
        first = not first
    return "front" if first else "back"


def plan_placements(targets: Sequence[Target], opts: Options) -> Plan:
    ts = sorted(targets, key=lambda t: natural_key(t.ref))
    n = len(ts)
    plan = Plan()
    if n == 0:
        return plan
    pattern = REGISTRY[opts.pattern]
    zigzag = opts.zigzag and pattern.rows
    pts = pattern.generate(n, {**opts.params, "zigzag": zigzag})
    if pattern.notes:
        plan.warnings.extend(pattern.notes(n, opts.params))
    if len(pts) < n:
        # Some patterns (globe at fixed crossings) have fewer spots than parts: the
        # lowest designators are placed, the rest are left untouched.
        left = [t.ref for t in ts[len(pts):]]
        plan.warnings.append(f"{', '.join(left)} not placed (pattern has {len(pts)} spots)")
        ts, n = ts[: len(pts)], len(pts)
        if n == 0:
            return plan
    if opts.reverse:
        # With zigzag, every row's travel reverses, so which rows count as flipped does too.
        pts = [PathPoint(p.x, p.y, p.tangent_deg + 180.0, p.flipped != zigzag) for p in reversed(pts)]
    k = opts.index_offset % n
    pts = pts[k:] + pts[:k]
    pts = [_rotate_point(p, opts.rotation_deg, opts.mirror_x) for p in pts]

    if opts.anchor_mode == "first":
        ax, ay = ts[0].x - pts[0].x, ts[0].y + pts[0].y
    elif opts.anchor_mode == "centroid":
        # Keep the centroid of the placed parts where the selection's centroid is, so
        # re-applying is stable even for patterns whose points don't average to (0, 0).
        ax = sum(t.x for t in ts) / n - sum(p.x for p in pts) / n
        ay = sum(t.y for t in ts) / n + sum(p.y for p in pts) / n
    else:
        ax, ay = opts.anchor_xy

    plan.anchor = (ax, ay)
    for i, (t, p) in enumerate(zip(ts, pts)):
        side = _side(i, n, t, opts)
        if opts.rot_mode == "keep":
            orient, visual = t.orientation, t.orientation
        else:
            visual = normalize_deg(_visual_angle(p, t, opts, zigzag))
            orient = kicad_orientation(visual, side)
        plan.placements.append(Placement(t.ref, ax + p.x, ay - p.y, orient, side, p.x, p.y, visual, t.uid))
    plan.path = [(p.x, p.y) for p in pts]
    if pattern.guides:
        plan.guides = [
            [(q.x, q.y) for q in (_rotate_point(PathPoint(x, y, 0.0), opts.rotation_deg, opts.mirror_x) for x, y in g)]
            for g in pattern.guides(opts.params, n)
        ]

    lim = opts.min_spacing
    pl = plan.placements
    for i in range(n):
        for j in range(i + 1, n):
            if math.hypot(pl[i].px - pl[j].px, pl[i].py - pl[j].py) < lim:
                plan.overlaps.append((pl[i].ref, pl[j].ref))
    return plan


def reference_polylines(plan: Plan, tol: float = 0.02) -> List[List[Tuple[float, float]]]:
    """The preview's lines (guides, else the LED path) in board mm (+Y down), simplified."""
    if not plan.placements:
        return []
    ax, ay = plan.anchor
    out = []
    for line in plan.guides or [plan.path]:
        board = [(ax + x, ay - y) for x, y in line]
        simple = simplify_polyline(board, tol)
        if len(simple) >= 2:
            out.append(simple)
    return out
