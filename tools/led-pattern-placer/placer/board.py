"""Thin adapter between the pure placement core and a live KiCad board (kipy).

Everything in here converts units (nm <-> mm) and talks to the API; all geometry
decisions live in placement.py.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from kipy.board_types import FootprintInstance
from kipy.geometry import Angle, Vector2
from kipy.proto.board.board_commands_pb2 import BoardOriginType
from kipy.proto.board.board_types_pb2 import BoardLayer

from .ordering import common_prefix
from .placement import Plan, Target

NM_PER_MM = 1_000_000


def _mm(v: Vector2) -> Tuple[float, float]:
    return v.x / NM_PER_MM, v.y / NM_PER_MM


def _ref(fp: FootprintInstance) -> str:
    return fp.reference_field.text.value


def _side(fp: FootprintInstance) -> str:
    return "back" if fp.layer == BoardLayer.BL_B_Cu else "front"


@dataclass
class Selection:
    targets: List[Target] = field(default_factory=list)
    locked: List[str] = field(default_factory=list)
    markers: List[Tuple[str, float, float]] = field(default_factory=list)  # (label, x_mm, y_mm)
    prefixes: Counter = field(default_factory=Counter)  # prefix -> count among selected footprints
    prefix: str = ""  # the prefix actually used to pick targets


class BoardAdapter:
    def __init__(self, board):
        self.board = board

    def read_selection(self, prefix: Optional[str]) -> Selection:
        items = list(self.board.get_selection())
        fps = [i for i in items if isinstance(i, FootprintInstance)]
        sel = Selection(prefixes=Counter(common_prefix(_ref(f)) for f in fps))
        if prefix is None:
            prefix = sel.prefixes.most_common(1)[0][0] if sel.prefixes else ""
        sel.prefix = prefix
        for item in items:
            if isinstance(item, FootprintInstance) and common_prefix(_ref(item)) == prefix:
                if item.locked:
                    sel.locked.append(_ref(item))
                    continue
                x, y = _mm(item.position)
                sel.targets.append(
                    Target(_ref(item), x, y, item.orientation.degrees, _side(item), uid=item.id.value)
                )
            elif isinstance(item, FootprintInstance):
                sel.markers.append((_ref(item),) + _mm(item.position))
            else:
                box = self.board.get_item_bounding_box(item)
                if box is None:
                    continue
                x, y = _mm(box.center())
                sel.markers.append((f"{type(item).__name__} @ ({x:.2f}, {y:.2f})", x, y))
        return sel

    def origin(self, kind: str) -> Tuple[float, float]:
        which = BoardOriginType.BOT_DRILL if kind == "drill" else BoardOriginType.BOT_GRID
        return _mm(self.board.get_origin(which))

    def apply(self, plan: Plan, pattern_label: str) -> List[str]:
        """Move/rotate/flip planned footprints in one commit. Returns warnings."""
        fps = list(self.board.get_footprints())
        by_id: Dict[str, FootprintInstance] = {f.id.value: f for f in fps if f.id.value}
        by_ref: Dict[str, FootprintInstance] = {_ref(f): f for f in fps}
        warnings = []
        todo = []
        for p in plan.placements:
            f = by_id.get(p.uid) if p.uid else by_ref.get(p.ref)
            if f is None:
                warnings.append(f"{p.ref} not found on the board; skipped")
            elif f.locked:
                warnings.append(f"{p.ref} is locked; not moved")
            else:
                todo.append((p, f))
        if not todo:
            return warnings
        commit = self.board.begin_commit()
        try:
            # Flip first: flipping mirrors the footprint and changes its orientation,
            # so position/orientation are set afterwards to land exactly as planned.
            to_flip = [f for p, f in todo if _side(f) != p.side]
            if to_flip:
                flipped = {_ref(f) for f in self.board.flip_items(to_flip)}
                for p, f in todo:
                    if f in to_flip and _ref(f) not in flipped:
                        warnings.append(f"{p.ref} could not be flipped to the {p.side}")
            for p, f in todo:
                f.position = Vector2.from_xy_mm(p.x, p.y)
                f.orientation = Angle.from_degrees(p.orientation)
            self.board.update_items([f for _, f in todo])
        except Exception:
            self.board.drop_commit(commit)
            raise
        self.board.push_commit(commit, f"LED pattern: {pattern_label}")
        return warnings
