"""Read the open board through the KiCad IPC API (kipy) into plain Parts."""
from __future__ import annotations

import math
from pathlib import Path
from typing import List, Tuple

from kipy.board_types import (BoardArc, BoardCircle, BoardPolygon, BoardRectangle, BoardSegment, BoardShape, Field,
                              to_concrete_board_shape)
from kipy.proto.board import board_types_pb2 as bt
from kipy.proto.board.board_commands_pb2 import BOT_DRILL
from kipy.proto.board.board_types_pb2 import BoardLayer

from . import kipy_compat
from .parts import Part, Point

kipy_compat.install()

NM = 1_000_000.0
_COURTYARD = {"top": BoardLayer.BL_F_CrtYd, "bottom": BoardLayer.BL_B_CrtYd}


def _mm(v) -> Point:
    return v.x / NM, v.y / NM


def _rotate(dx: float, dy: float, deg: float) -> Point:
    """KiCad rotation (counter-clockwise on screen, Y down) of an offset."""
    r = math.radians(deg)
    return dx * math.cos(r) + dy * math.sin(r), -dx * math.sin(r) + dy * math.cos(r)


def _pad_points(pad) -> List[Point]:
    cx, cy = _mm(pad.position)
    stack = pad.padstack
    sized = [l for l in stack.copper_layers if l.size.x or l.size.y]
    if not sized:
        return [(cx, cy)]
    hw, hh = sized[0].size.x / NM / 2, sized[0].size.y / NM / 2
    a = stack.angle.degrees
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        dx, dy = _rotate(sx * hw, sy * hh, a)
        pts.append((cx + dx, cy + dy))
    return pts


def _shape_points(s) -> List[Point]:
    if isinstance(s, BoardSegment):
        return [_mm(s.start), _mm(s.end)]
    if isinstance(s, BoardArc):
        return [_mm(s.start), _mm(s.mid), _mm(s.end)]
    if isinstance(s, BoardCircle):
        (cx, cy), r = _mm(s.center), s.radius() / NM
        return [(cx - r, cy - r), (cx + r, cy + r)]
    if isinstance(s, BoardRectangle):
        (x1, y1), (x2, y2) = _mm(s.top_left), _mm(s.bottom_right)
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    if isinstance(s, BoardPolygon):
        return [_mm(n.point) for poly in s.polygons for n in poly.outline.nodes if n.has_point]
    return []


def part_from_footprint(fp) -> Part:
    side = "bottom" if fp.layer == BoardLayer.BL_B_Cu else "top"
    items = list(fp.definition.items)
    pads = [i for i in items if i.__class__.__name__ == "Pad"]
    soldered = [p for p in pads if p.pad_type != bt.PT_NPTH]
    style = fp.attributes.mounting_style
    tht = style == bt.FMS_THROUGH_HOLE or (
        style in (bt.FMS_UNSPECIFIED, bt.FMS_UNKNOWN) and any(p.pad_type == bt.PT_PTH for p in pads)
    )
    shapes = [to_concrete_board_shape(i) for i in items if isinstance(i, BoardShape)]
    courtyard = [pt for s in shapes if s.layer == _COURTYARD[side] for pt in _shape_points(s)]
    fields = {f.name: f.text.value for f in fp.texts_and_fields if isinstance(f, Field) and f.name}
    x, y = _mm(fp.position)
    return Part(
        ref=fp.reference_field.text.value,
        value=fp.value_field.text.value,
        footprint=fp.definition.id.name,
        x=x, y=y, angle=fp.orientation.degrees, side=side, tht=tht,
        pads=[pt for p in soldered for pt in _pad_points(p)],
        courtyard=courtyard,
        fields=fields,
        dnp=fp.attributes.do_not_populate,
        no_bom=fp.attributes.exclude_from_bill_of_materials,
        no_pos=fp.attributes.exclude_from_position_files,
        has_pads=bool(pads),
    )


class BoardAdapter:
    def __init__(self, board):
        self.board = board

    def board_file(self) -> Path:
        return Path(self.board.get_project().path) / self.board.name

    def save(self) -> None:
        self.board.save()

    def copper_count(self) -> int:
        return int(self.board.get_copper_layer_count())

    def drill_origin(self) -> Tuple[float, float]:
        return _mm(self.board.get_origin(BOT_DRILL))

    def parts(self) -> List[Part]:
        return [part_from_footprint(fp) for fp in self.board.get_footprints()]
