"""Live API checks against the scratch board (dev/make_test_board.py) open in the PCB editor.

Measures, using pad positions (pad 1 -> pad 2 = the footprint's local +X):
  * whether flip_items + update_items work inside one commit
  * how a back-side footprint's KiCad orientation maps to its on-screen direction

Modifies D1 and D2 on the open board (use only on the scratch board).
"""
import math

from kipy import KiCad
from kipy.board_types import FootprintInstance
from kipy.geometry import Angle, Vector2
from kipy.proto.board.board_types_pb2 import BoardLayer


def fp_by_ref(board, ref):
    return next(f for f in board.get_footprints() if f.reference_field.text.value == ref)


def visual_deg(fp):
    pads = sorted(fp.definition.pads, key=lambda p: p.number)
    a, b = pads[0].position, pads[1].position
    # board Y is down; convert to math angle (CCW, +Y up)
    return math.degrees(math.atan2(-(b.y - a.y), b.x - a.x))


def main():
    k = KiCad()
    print("KiCad", k.get_version())
    board = k.get_board()

    d1 = fp_by_ref(board, "D1")
    d1.orientation = Angle.from_degrees(0)
    board.update_items(d1)
    d1 = fp_by_ref(board, "D1")
    print(f"front: kicad={d1.orientation.degrees:.1f} visual={visual_deg(d1):.1f}")

    commit = board.begin_commit()
    try:
        flipped = board.flip_items([d1])
        d1.position = Vector2.from_xy_mm(d1.position.x / 1e6 + 1, d1.position.y / 1e6)
        board.update_items(d1)
    except Exception as e:
        board.drop_commit(commit)
        print("FLIP_IN_COMMIT: no ->", e)
        raise
    board.push_commit(commit, "api check: flip+move")
    d1 = fp_by_ref(board, "D1")
    print(f"FLIP_IN_COMMIT: yes (flipped {len(flipped)}), layer back={d1.layer == BoardLayer.BL_B_Cu}")
    print(f"after flip: kicad={d1.orientation.degrees:.1f} visual={visual_deg(d1):.1f}")

    rows = []
    for k_deg in (0, 30, 90, 180, -90):
        d1.orientation = Angle.from_degrees(k_deg)
        board.update_items(d1)
        d1 = fp_by_ref(board, "D1")
        rows.append((d1.orientation.degrees, visual_deg(d1)))
        print(f"back: set={k_deg:6.1f} kicad={d1.orientation.degrees:6.1f} visual={visual_deg(d1):6.1f}")
    return rows


if __name__ == "__main__":
    main()
