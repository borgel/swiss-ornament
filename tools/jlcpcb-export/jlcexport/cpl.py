"""Pick-and-place (CPL) rows in JLCPCB's format.

KiCad board coordinates have Y pointing down; JLCPCB (like the Gerbers) has Y up, so
Mid Y is negated. KiCad angles are counter-clockwise as seen on screen.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .parts import Part, Point
from .rotations import Rule, builtin_rules, match_rotation

CPL_HEADER = ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]
MODES = ("origin", "pads", "courtyard")
ORIGIN_FIELDS = ("JLC Origin", "FT Origin", "Origin")
_ORIGIN_ALIASES = {"anchor": "origin", "center": "pads", "centre": "pads"}
ROTATION_FIELDS = ("JLC Rotation Offset", "FT Rotation Offset", "Rotation Offset", "RotOffset")


def fmt_num(v: float, decimals: int) -> str:
    s = f"{round(v, decimals):.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _rotate(px: float, py: float, cx: float, cy: float, deg: float) -> Point:
    r = math.radians(deg)
    dx, dy = px - cx, py - cy
    return cx + dx * math.cos(r) + dy * math.sin(r), cy - dx * math.sin(r) + dy * math.cos(r)


def local_box_center(points: Sequence[Point], cx: float, cy: float, angle_deg: float) -> Optional[Point]:
    """Center of the points' bounding box measured in the footprint's own frame."""
    if not points:
        return None
    local = [_rotate(x, y, cx, cy, -angle_deg) for x, y in points]
    xs, ys = [p[0] for p in local], [p[1] for p in local]
    return _rotate((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, cx, cy, angle_deg)


def _mode_override(part: Part) -> Optional[str]:
    for name in ORIGIN_FIELDS:
        v = part.fields.get(name, "").strip().lower()
        v = _ORIGIN_ALIASES.get(v, v)
        if v in MODES:
            return v
    return None


def placement_point(part: Part, smd_mode: str = "origin", tht_mode: str = "courtyard") -> Tuple[float, float, str]:
    """(x, y, mode used) in board mm."""
    mode = _mode_override(part) or (tht_mode if part.tht else smd_mode)
    if mode == "courtyard":
        c = local_box_center(part.courtyard, part.x, part.y, part.angle)
        if c:
            return c[0], c[1], "courtyard"
        mode = "pads"
    if mode == "pads":
        c = local_box_center(part.pads, part.x, part.y, part.angle)
        if c:
            return c[0], c[1], "pads"
    return part.x, part.y, "origin"


def _field_offset(part: Part) -> Optional[Tuple[float, str]]:
    for name in ROTATION_FIELDS:
        raw = part.fields.get(name, "").strip()
        if raw:
            try:
                return float(raw), name
            except ValueError:
                continue
    return None


def cpl_rotation(part: Part, rules: Sequence[Rule], apply_table: bool = True) -> Tuple[float, Optional[str]]:
    """(JLCPCB rotation in [0, 360), note describing a correction or None)."""
    corr, source = 0.0, ""
    fo = _field_offset(part)
    if fo is not None:
        corr, source = fo[0], f"field {fo[1]}"
    elif apply_table:
        hit = match_rotation(part.footprint, rules)
        if hit:
            corr, source = hit[1], f"table {hit[0]} on {part.footprint}"
    # The offset is a property of the part, so on the bottom it mirrors along with the part.
    deg = (part.angle + corr if part.side == "top" else 180.0 - (part.angle + corr)) % 360.0
    if abs(deg - 360.0) < 1e-9:
        deg = 0.0
    note = f"{part.ref}: {fmt_num(corr, 2)}° ({source})" if corr % 360 else None
    return deg, note


@dataclass
class CplResult:
    rows: List[List[str]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


def cpl_rows(parts, origin: Point = (0.0, 0.0), smd_mode: str = "origin", tht_mode: str = "courtyard",
             apply_table: bool = True, rules: Optional[Sequence[Rule]] = None) -> CplResult:
    rules = builtin_rules() if rules is None else rules
    res = CplResult()
    ox, oy = origin
    for p in parts:
        x, y, _mode = placement_point(p, smd_mode, tht_mode)
        deg, note = cpl_rotation(p, rules, apply_table)
        if note:
            res.notes.append(note)
        res.rows.append([p.ref.upper(), fmt_num(x - ox, 4), fmt_num(-(y - oy), 4), p.side, fmt_num(deg, 2)])
    return res
