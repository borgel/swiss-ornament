"""The plain part model and the rule for which parts JLCPCB assembles.

BOM and CPL are both built from one selection so they always list the same parts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Point = Tuple[float, float]

LCSC_ALIASES = (
    "LCSC Part #",
    "LCSC Part",
    "LCSC PN",
    "LCSC P/N",
    "LCSC Part No.",
    "LCSC Part Number",
    "JLCPCB Part #",
    "JLCPCB Part",
    "JLC",
)


@dataclass
class Part:
    ref: str
    value: str
    footprint: str  # library item name, e.g. "SOT-353_SC-70-5"
    x: float  # mm, KiCad board coordinates (Y down)
    y: float
    angle: float  # degrees, KiCad orientation
    side: str  # "top" | "bottom"
    tht: bool
    pads: List[Point]  # soldered-pad outline points, board mm
    courtyard: List[Point]  # courtyard outline points, board mm
    fields: Dict[str, str] = field(default_factory=dict)
    dnp: bool = False
    no_bom: bool = False
    no_pos: bool = False
    has_pads: bool = True


@dataclass
class Selection:
    kept: List[Part] = field(default_factory=list)
    excluded: List[Tuple[str, str]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


def lcsc_of(part: Part, field_name: str) -> str:
    """LCSC number from the configured field, else the first non-empty known alias."""
    for name in (field_name,) + LCSC_ALIASES:
        v = part.fields.get(name, "").strip()
        if v:
            return v
    return ""


def _exclusion(p: Part, include_tht: bool, skip_no_lcsc: bool, lcsc_field: str) -> str:
    if not p.ref or "?" in p.ref or "**" in p.ref:
        return "not annotated"
    if p.dnp:
        return "DNP"
    if p.no_bom and p.no_pos:
        return "excluded from BOM and position files"
    if p.no_bom:
        return "excluded from BOM"
    if p.no_pos:
        return "excluded from position files"
    if not p.has_pads:
        return "no pads"
    if p.tht and not include_tht:
        return "through-hole parts not included"
    if skip_no_lcsc and not lcsc_of(p, lcsc_field):
        return "no LCSC number"
    return ""


def select_assembled(parts, include_tht=True, skip_no_lcsc=False, lcsc_field="LCSC") -> Selection:
    sel = Selection()
    for p in parts:
        why = _exclusion(p, include_tht, skip_no_lcsc, lcsc_field)
        if why:
            sel.excluded.append((p.ref or "(no reference)", why))
            if p.no_bom != p.no_pos and not p.dnp and why.startswith("excluded"):
                sel.warnings.append(
                    f"{p.ref}: {why} only; left out of both files so the BOM and CPL agree"
                )
            continue
        sel.kept.append(p)

    missing = [p.ref for p in sel.kept if not lcsc_of(p, lcsc_field)]
    if missing:
        sel.warnings.append(
            "No LCSC number (JLCPCB will ask about these): " + ", ".join(missing)
        )

    seen: Dict[str, str] = {}
    for p in sel.kept:
        key = p.ref.upper()
        if key in seen:
            sel.errors.append(
                f"Designators {seen[key]} and {p.ref} are the same to JLCPCB (it uppercases them)"
            )
        else:
            seen[key] = p.ref
    if not sel.kept:
        sel.errors.append("No parts to assemble")
    return sel
