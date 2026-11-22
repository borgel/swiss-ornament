"""Write a small 2-layer test board: SMD resistor R1, THT header J1, NPTH mounting hole H1
and an Edge.Cuts outline. Used for tests/fixtures/mini.kicad_pcb.

Usage: python dev/make_fixture.py OUT.kicad_pcb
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
    (13 "F.Paste" user)
    (15 "B.Paste" user)
    (5 "F.SilkS" user "F.Silkscreen")
    (7 "B.SilkS" user "B.Silkscreen")
    (1 "F.Mask" user)
    (3 "B.Mask" user)
    (17 "Dwgs.User" user "User.Drawings")
    (25 "Edge.Cuts" user)
    (31 "F.CrtYd" user "F.Courtyard")
    (29 "B.CrtYd" user "B.Courtyard")
    (35 "F.Fab" user)
    (33 "B.Fab" user)
  )"""


def footprint(lib: str, name: str, ref: str, x: float, y: float) -> str:
    text = (LIB / f"{lib}.pretty" / f"{name}.kicad_mod").read_text()
    text = text.replace(f'(footprint "{name}"', f'(footprint "{lib}:{name}"', 1)
    text = re.sub(r"\n\t\(version \d+\)", "", text, count=1)
    text = re.sub(r'\n\t\(generator "[^"]*"\)', "", text, count=1)
    text = re.sub(r'\n\t\(generator_version "[^"]*"\)', "", text, count=1)
    text = text.replace('(layer "F.Cu")', f'(layer "F.Cu")\n\t(uuid "{uuid.uuid4()}")\n\t(at {x} {y})', 1)
    text = text.replace('"REF**"', f'"{ref}"', 1)
    return text


def main(out: str) -> None:
    parts = [
        '(kicad_pcb\n  (version 20241229)\n  (generator "jlcpcb-export-dev")\n'
        '  (general (thickness 1.6) (legacy_teardrops no))\n  (paper "A4")',
        LAYERS,
        "  (setup (pad_to_mask_clearance 0))",
        '  (net 0 "")',
        footprint("Resistor_SMD", "R_0603_1608Metric", "R1", 105, 105),
        footprint("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "J1", 110, 103),
        footprint("MountingHole", "MountingHole_2.2mm_M2", "H1", 115, 115),
        f'  (gr_rect (start 100 100) (end 120 120) (stroke (width 0.1) (type solid)) '
        f'(fill no) (layer "Edge.Cuts") (uuid "{uuid.uuid4()}"))',
        ")\n",
    ]
    Path(out).write_text("\n".join(parts))


if __name__ == "__main__":
    main(sys.argv[1])
