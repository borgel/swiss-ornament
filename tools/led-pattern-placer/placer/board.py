"""Thin adapter between the pure placement core and a live KiCad board (kipy).

Everything in here converts units (nm <-> mm) and talks to the API; all geometry
decisions live in placement.py.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from kipy.board_types import BoardSegment, BoardText, FootprintInstance, Group
from kipy.geometry import Angle, Vector2
from kipy.proto.board.board_commands_pb2 import BoardOriginType
from kipy.proto.board.board_types_pb2 import BoardLayer

from . import kipy_compat
from .ordering import common_prefix
from .placement import FIELD_NAMES, REF_TEXT, Plan, Target, resolve_field_layer

kipy_compat.install()

NM_PER_MM = 1_000_000
GUIDE_GROUP = "LED pattern guides"
LAYERS = {
    **{f"User.{i}": getattr(BoardLayer, f"BL_User_{i}") for i in range(1, 10)},
    "User.Drawings": BoardLayer.BL_Dwgs_User,
    "User.Comments": BoardLayer.BL_Cmts_User,
    "F.Silkscreen": BoardLayer.BL_F_SilkS,
    "B.Silkscreen": BoardLayer.BL_B_SilkS,
    "F.Fab": BoardLayer.BL_F_Fab,
    "B.Fab": BoardLayer.BL_B_Fab,
}
# (polylines in board mm, layer name, width mm)
LineSpec = Tuple[Sequence[Sequence[Tuple[float, float]]], str, float]
# (visibility, layer choice[, position choice]) per FIELD_NAMES
FieldSpec = Tuple[Sequence[str], ...]
_FIELD_ATTR = dict(zip(FIELD_NAMES, ("reference_field", "value_field", "datasheet_field", "description_field")))


class _FieldTarget:
    """Uniform visible/layer/position access over a Field or a free BoardText."""

    def __init__(self, item):
        self.item = item
        self.is_text = isinstance(item, BoardText)

    def set_visible(self, on: bool) -> None:
        # KiCad >= 9.0.1: free text items are always visible; only Fields can be hidden.
        if not self.is_text:
            self.item.visible = on

    def set_layer(self, layer) -> None:
        self.item.layer = layer

    def set_position(self, pos) -> None:
        if self.is_text:
            self.item.position = pos
        else:
            self.item.text.position = pos


def _field_targets(fp: FootprintInstance, name: str) -> List[_FieldTarget]:
    if name == REF_TEXT:
        return [
            _FieldTarget(i) for i in fp.definition.items
            if isinstance(i, BoardText) and i.value.strip() == "${REFERENCE}"
        ]
    return [_FieldTarget(getattr(fp, _FIELD_ATTR[name]))]


def _edit_fields(fp: FootprintInstance, side: str, fields: FieldSpec) -> None:
    n = len(FIELD_NAMES)
    vis, layers = fields[0], fields[1]
    positions = fields[2] if len(fields) > 2 else ("leave",) * n
    for name, v, layer_choice, pos in zip(FIELD_NAMES, vis, layers, positions):
        layer = resolve_field_layer(layer_choice, side)
        for t in _field_targets(fp, name):
            if pos == "center":
                t.set_position(fp.position)  # after the move/rotate: the part's origin
            if v in ("show", "hide"):
                t.set_visible(v == "show")
            if layer is not None:
                t.set_layer(LAYERS[layer])


def _mm(v: Vector2) -> Tuple[float, float]:
    return v.x / NM_PER_MM, v.y / NM_PER_MM


def _ref(fp: FootprintInstance) -> str:
    return fp.reference_field.text.value


def _key(fp: FootprintInstance) -> str:
    return fp.id.value or _ref(fp)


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
                kind = (
                    item.type_url.rsplit(".", 1)[-1]  # e.g. ReferencePoint, which kipy can't decode
                    if isinstance(item, kipy_compat.OpaqueItem)
                    else type(item).__name__
                )
                sel.markers.append((f"{kind} @ ({x:.2f}, {y:.2f})", x, y))
        return sel

    def origin(self, kind: str) -> Tuple[float, float]:
        which = BoardOriginType.BOT_DRILL if kind == "drill" else BoardOriginType.BOT_GRID
        return _mm(self.board.get_origin(which))

    def _segments(self, lines: LineSpec) -> List[BoardSegment]:
        polylines, layer, width = lines
        segs = []
        for line in polylines:
            for (x0, y0), (x1, y1) in zip(line, line[1:]):
                s = BoardSegment()
                s.start = Vector2.from_xy_mm(x0, y0)
                s.end = Vector2.from_xy_mm(x1, y1)
                s.layer = LAYERS[layer]
                s.attributes.stroke.width = int(round(width * NM_PER_MM))
                # Pre-assigned id: lets the follow-up group commit reference these segments.
                s.proto.id.value = str(uuid.uuid4())
                segs.append(s)
        return segs

    def apply(
        self, plan: Plan, pattern_label: str, lines: Optional[LineSpec] = None, fields: Optional[FieldSpec] = None
    ) -> List[str]:
        """Move/rotate/flip planned footprints in one commit. Returns warnings.

        With lines, the previous guide group is replaced by new segments in that same
        commit, then a second commit groups them (KiCad's API can't group items created
        inside the still-open commit).
        """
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
                # kipy refreshes the passed-in objects only shallowly (their children go
                # stale), so carry on with the fresh footprints it returns.
                fresh = {_key(f): f for f in self.board.flip_items(to_flip)}
                flip_keys = {_key(f) for f in to_flip}
                for k, (p, f) in enumerate(todo):
                    if _key(f) in fresh:
                        todo[k] = (p, fresh[_key(f)])
                    elif _key(f) in flip_keys:
                        warnings.append(f"{p.ref} could not be flipped to the {p.side}")
            for p, f in todo:
                stuck = sorted({i.type_url.rsplit(".", 1)[-1] for i in f.definition.items
                                if isinstance(i, kipy_compat.OpaqueItem) and not i.movable})
                if stuck:
                    warnings.append(f"{p.ref}: contains {', '.join(stuck)} item(s) this plugin can't move; "
                                    "they stay where they were")
                f.position = Vector2.from_xy_mm(p.x, p.y)
                f.orientation = Angle.from_degrees(p.orientation)
                if fields is not None:
                    _edit_fields(f, p.side, fields)  # p.side: the side it ends up on
            self.board.update_items([f for _, f in todo])
            segs: List[BoardSegment] = []
            old = [g for g in self.board.get_groups() if g.name == GUIDE_GROUP]
            if lines is None and old:
                warnings.append("existing reference lines were left in place and may no longer match")
            if lines is not None:
                if old:
                    self.board.remove_items([i for g in old for i in g.items] + old)
                segs = self._segments(lines)
                if segs:
                    self.board.create_items(segs)
        except Exception:
            self.board.drop_commit(commit)
            raise
        self.board.push_commit(commit, f"LED pattern: {pattern_label}")
        if segs:
            group = Group()
            group.proto.name = GUIDE_GROUP
            group.items = segs
            commit = self.board.begin_commit()
            try:
                made = self.board.create_items(group)
            except Exception:
                self.board.drop_commit(commit)
                made = []
            else:
                self.board.push_commit(commit, GUIDE_GROUP)
            if not made or not made[0].id.value:
                warnings.append("reference lines were drawn but could not be grouped")
        # update_items drops the updated footprints from KiCad's selection; put them back so
        # the dialog's Refresh (and the user's next Apply) still sees them.
        try:
            self.board.add_to_selection([f for _, f in todo])
        except Exception:
            warnings.append("could not re-select the placed footprints; select them again before re-applying")
        return warnings
