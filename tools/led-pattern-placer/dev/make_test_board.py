"""Generate a scratch .kicad_pcb with LEDs (D1..Dn), one resistor, and a marker circle.

Used for manual testing of the plugin. Usage:
    python dev/make_test_board.py OUT.kicad_pcb [N]
"""
from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path

LIB = Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")

LAYERS = """  (layers
    (0 "F.Cu" signal)
    (2 "B.Cu" signal)
    (9 "F.Adhes" user "F.Adhesive")
    (11 "B.Adhes" user "B.Adhesive")
    (13 "F.Paste" user)
    (15 "B.Paste" user)
    (5 "F.SilkS" user "F.Silkscreen")
    (7 "B.SilkS" user "B.Silkscreen")
    (1 "F.Mask" user)
    (3 "B.Mask" user)
    (17 "Dwgs.User" user "User.Drawings")
    (19 "Cmts.User" user "User.Comments")
    (25 "Edge.Cuts" user)
    (27 "Margin" user)
    (31 "F.CrtYd" user "F.Courtyard")
    (29 "B.CrtYd" user "B.Courtyard")
    (35 "F.Fab" user)
    (33 "B.Fab" user)
    (39 "User.1" user)
  )"""


def footprint(lib: str, name: str, ref: str, x: float, y: float) -> str:
    text = (LIB / f"{lib}.pretty" / f"{name}.kicad_mod").read_text()
    text = text.replace(f'(footprint "{name}"', f'(footprint "{lib}:{name}"', 1)
    text = re.sub(r"\n\t\(version \d+\)", "", text, count=1)
    text = re.sub(r'\n\t\(generator "[^"]*"\)', "", text, count=1)
    text = text.replace('(layer "F.Cu")', f'(layer "F.Cu")\n\t(uuid "{uuid.uuid4()}")\n\t(at {x} {y})', 1)
    text = text.replace('"REF**"', f'"{ref}"', 1)
    return text


def main(out: str, n: int = 30) -> None:
    parts = [
        '(kicad_pcb\n  (version 20241229)\n  (generator "led-pattern-placer-dev")\n'
        '  (general (thickness 1.6) (legacy_teardrops no))\n  (paper "A4")',
        LAYERS,
        "  (setup (pad_to_mask_clearance 0))",
        '  (net 0 "")',
    ]
    for i in range(1, n + 1):
        parts.append(footprint("LED_SMD", "LED_0603_1608Metric", f"D{i}", 60 + 4 * ((i - 1) % 10), 60 + 4 * ((i - 1) // 10)))
    parts.append(footprint("Resistor_SMD", "R_0603_1608Metric", "R1", 60, 90))
    parts.append(
        f'  (gr_circle (center 120 100) (end 121 100) (stroke (width 0.1) (type solid)) '
        f'(fill no) (layer "User.1") (uuid "{uuid.uuid4()}"))'
    )
    parts.append(")\n")
    Path(out).write_text("\n".join(parts))
    print(f"wrote {out} with {n} LEDs, R1, and a marker circle at (120, 100) on User.1")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 30)
