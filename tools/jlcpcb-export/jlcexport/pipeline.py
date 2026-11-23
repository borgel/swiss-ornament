"""One export run: save, read parts, build rows, plot, and a human-readable summary."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Tuple

from . import fab
from .bom import bom_rows, natural_key
from .cpl import cpl_rows, placement_point
from .lcsc import generic_kind, suggest
from .parts import Part, lcsc_of, select_assembled
from .settings import fab_options

_MODE_TEXT = {"origin": "footprint origin", "pads": "pads center", "courtyard": "courtyard center"}


def _section(title: str, lines: List[str]) -> List[str]:
    return [f"{title}:"] + [f"  {l}" for l in lines] + [""] if lines else []


def _suggest(parts: List[Part], s: Dict[str, Any], catalog_fn) -> Tuple[List[Part], List[str], List[str]]:
    """Fill LCSC numbers for generic R/C parts that would be assembled and have none.

    Returns (parts, summary lines, warnings). Parts are only changed with use_suggestions on.
    """
    if not (s["suggest_lcsc"] and catalog_fn):
        return parts, [], []
    cat = catalog_fn()
    if not cat.entries:
        return parts, [], cat.warnings
    field = s["lcsc_field"]
    eligible = [p for p in select_assembled(parts, s["include_tht"], False, field).kept
                if not lcsc_of(p, field) and generic_kind(p)]
    found: Dict[Tuple[str, str, str], List[str]] = {}  # (value, package, line tail) -> refs
    picked: Dict[int, str] = {}  # id(part) -> LCSC number
    missed: List[str] = []
    for p in eligible:
        e, why = suggest(p, cat.entries)
        if e:
            picked[id(p)] = e.lcsc
            tail = f"{e.lcsc} {'Basic' if e.basic else 'Preferred'}, {e.summary}"
            found.setdefault((p.value, e.package, tail), []).append(p.ref)
        else:
            missed.append(f"{p.ref}: {why}")
    if s["use_suggestions"]:
        parts = [replace(p, fields={**p.fields, field: picked[id(p)]}) if id(p) in picked else p for p in parts]
    how = "put in the BOM" if s["use_suggestions"] else "not put in the BOM"
    groups = sorted(((sorted(refs, key=natural_key), k) for k, refs in found.items()),
                    key=lambda g: natural_key(g[0][0]))
    lines = [f"{', '.join(refs)} {value} {pkg} -> {tail}" for refs, (value, pkg, tail) in groups]
    text = _section(f"Suggested LCSC numbers ({how}; parts list of {cat.date} UTC; "
                    "check them on JLCPCB's BOM page)", lines)
    text += _section("No LCSC suggestion for", missed)
    return parts, text, cat.warnings


def run_export(adapter, s: Dict[str, Any], export_fn=fab.export, find_cli=fab.find_kicad_cli,
               catalog_fn=None) -> Tuple[bool, str]:
    """Returns (success, summary text). catalog_fn() -> catalog.CatalogResult, for LCSC suggestions."""
    try:
        adapter.save()
    except Exception as e:  # noqa: BLE001 - shown to the user
        return False, f"Could not save the board before exporting: {e}\nNothing was written."

    parts, suggested, cat_warnings = _suggest(list(adapter.parts()), s, catalog_fn)
    sel = select_assembled(parts, s["include_tht"], s["skip_no_lcsc"], s["lcsc_field"])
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
    lines += suggested
    lines += _section("Warnings", cat_warnings + sel.warnings + res.warnings)
    lines += _section("Left out of BOM and CPL", left_out)
    return not res.errors, "\n".join(lines).rstrip() + "\n"
