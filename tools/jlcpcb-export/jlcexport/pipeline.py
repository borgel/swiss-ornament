"""One export run: save, read parts, build rows, plot, and a human-readable summary."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from . import fab
from .bom import bom_rows
from .cpl import cpl_rows, placement_point
from .parts import select_assembled
from .settings import fab_options

_MODE_TEXT = {"origin": "footprint origin", "pads": "pads center", "courtyard": "courtyard center"}


def _section(title: str, lines: List[str]) -> List[str]:
    return [f"{title}:"] + [f"  {l}" for l in lines] + [""] if lines else []


def run_export(adapter, s: Dict[str, Any], export_fn=fab.export, find_cli=fab.find_kicad_cli) -> Tuple[bool, str]:
    """Returns (success, summary text)."""
    try:
        adapter.save()
    except Exception as e:  # noqa: BLE001 - shown to the user
        return False, f"Could not save the board before exporting: {e}\nNothing was written."

    sel = select_assembled(adapter.parts(), s["include_tht"], s["skip_no_lcsc"], s["lcsc_field"])
    left_out = [f"{ref}: {why}" for ref, why in sel.excluded]
    if sel.errors:
        text = _section("Errors", sel.errors) + _section("Left out", left_out)
        return False, "\n".join(text + ["Nothing was written."])

    origin = adapter.drill_origin() if s["use_drill_origin"] else (0.0, 0.0)
    cpl = cpl_rows(sel.kept, origin, s["smd_mode"], s["tht_mode"], s["apply_rotations"])
    bom = bom_rows(sel.kept, s["lcsc_field"])
    tht = [f"{p.ref}: {_MODE_TEXT[placement_point(p, s['smd_mode'], s['tht_mode'])[2]]}"
           for p in sel.kept if p.tht]

    cli = find_cli(s["kicad_cli"])
    if not cli:
        return False, ("kicad-cli was not found. Set its path in the dialog (Run section).\n"
                       "Nothing was written.")

    board_file = Path(adapter.board_file())
    out = Path(s["output_dir"]).expanduser()
    out_dir = out if out.is_absolute() else board_file.parent / out
    res = export_fn(str(board_file), out_dir, fab.safe_stem(board_file.name), adapter.copper_count(),
                    bom, cpl.rows, fab_options(s), cli)

    top = sum(1 for p in sel.kept if p.side == "top")
    lines: List[str] = []
    if res.errors:
        lines += _section("Export failed", res.errors) + ["Nothing was written.", ""]
    else:
        lines += [f"Exported {len(sel.kept)} parts ({top} top, {len(sel.kept) - top} bottom), "
                  f"{len(bom)} BOM lines, to {out_dir}:"]
        lines += [f"  {Path(w).name}" for w in res.written] + [""]
    lines += _section("Rotation corrections (check these in JLCPCB's placement preview)", cpl.notes)
    lines += _section("Through-hole parts placed at", tht)
    lines += _section("Warnings", sel.warnings + res.warnings)
    lines += _section("Left out of BOM and CPL", left_out)
    return not res.errors, "\n".join(lines).rstrip() + "\n"
