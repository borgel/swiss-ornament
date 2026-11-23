"""Suggest LCSC numbers for chip resistors and MLCCs from the Basic/Preferred parts list.

Pure functions: value parsing, catalog rows, and the choice of one part.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .bom import short_footprint
from .parts import Part

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "R": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
_ALLOWED = {"R": "mRkKMG", "C": "pnum"}
_NUMBER = re.compile(r"^(\d+(?:\.\d+)?)(?:([pnumRkKMG])(\d*))?$")
_DIELECTRICS = {"X5R", "X7R", "X6S", "X7S", "X8R", "Y5V", "C0G"}
_SUBCATEGORY = {"Chip Resistor - Surface Mount": "R", "Multilayer Ceramic Capacitors MLCC - SMD/SMT": "C"}
_COLUMNS = {"lcsc", "subcategory", "package", "library_type", "stock", "attributes"}


@dataclass
class Spec:
    value: float
    voltage: Optional[float] = None
    dielectric: Optional[str] = None
    tolerance: Optional[float] = None  # percent


@dataclass
class Entry:
    lcsc: str
    kind: str  # "R" | "C"
    package: str  # size code, e.g. "0603"
    value: float  # ohms or farads
    voltage: Optional[float]
    dielectric: Optional[str]
    tolerance: Optional[float]
    basic: bool  # Basic (no setup fee) vs Preferred
    stock: int
    summary: str  # e.g. "100nF 50V X7R ±10%"


def _number(token: str, kind: str) -> Optional[float]:
    m = _NUMBER.match(token)
    if not m:
        return None
    whole, prefix, frac = m.groups()
    if prefix is None:
        return float(whole) if kind == "R" else None  # a bare number on a capacitor is ambiguous
    if prefix not in _ALLOWED[kind] or (frac and "." in whole):
        return None
    return float(f"{whole}.{frac}" if frac else whole) * _PREFIX[prefix]


_SIZE_CODES = {"0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512"}


def _tokens(text: str, kind: str) -> List[str]:
    s = str(text).replace("µ", "u").replace("μ", "u").replace("Ω", "").replace("±", "")
    s = re.sub(r"(?i)ohms?\b", "", s)
    s = re.sub(r"(\d)\s+([pnumkKMG]F?)(?![A-Za-z])", r"\1\2", s)  # "10 k" -> "10k", "1 uF" -> "1uF"
    s = re.sub(r"(?i)(\d)\s+(V|VDC)\b", r"\1V", s)  # "25 V" -> "25V"
    toks = [t for t in re.split(r"[\s/,;]+", s.strip()) if t]
    if toks and kind == "C" and toks[0][-1:] in ("F", "f"):
        toks[0] = toks[0][:-1]
    return toks


def _voltage(u: str) -> Optional[float]:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)V(?:DC)?", u) or re.fullmatch(r"(\d+)V(\d+)", u)  # 25V, 50VDC, 6V3
    if not m:
        return None
    return float(f"{m.group(1)}.{m.group(2)}") if m.lastindex == 2 else float(m.group(1))


def _tolerance(u: str) -> Optional[float]:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)%", u)
    return float(m.group(1)) if m else None


def _dielectric(u: str) -> Optional[str]:
    if u in ("NP0", "COG", "NPO"):
        return "C0G"
    return u if u in _DIELECTRICS else None


def parse_value(text: str, kind: str) -> Optional[Spec]:
    """Value field -> Spec; later tokens (16V, X7R, 1%) become requirements.

    Any other word (DNP, NTC, 1/4W, Tant…) means the value says something we can't check,
    so there is no Spec and no suggestion.
    """
    toks = _tokens(text or "", kind)
    v = _number(toks[0], kind) if toks else None
    if v is None:
        return None
    spec = Spec(v)
    for t in toks[1:]:
        u = t.upper()
        if _voltage(u) is not None:
            spec.voltage = _voltage(u)
        elif _tolerance(u) is not None:
            spec.tolerance = _tolerance(u)
        elif kind == "C" and _dielectric(u):
            spec.dielectric = _dielectric(u)
        elif u not in _SIZE_CODES:
            return None
    return spec


def generic_kind(p: Part) -> Optional[str]:
    """'R' / 'C' for a chip resistor / capacitor footprint with a matching reference."""
    size = short_footprint(p.footprint)
    if size == p.footprint:
        return None
    kind = p.footprint[0]
    prefix = re.match(r"[A-Za-z]*", p.ref).group(0).upper()
    return kind if kind in "RC" and p.footprint[1] == "_" and prefix == kind else None


def _attr(attrs: dict, key: str) -> str:
    return str(attrs.get(key, "")).replace("±", "").strip().upper()


def _entry(row: dict) -> Optional[Entry]:
    """One CSV row -> Entry, or None for anything that isn't a well-formed chip R/C row."""
    try:
        return _entry_unchecked(row)
    except Exception:  # noqa: BLE001 - a bad row must never break the export
        return None


def _entry_unchecked(row: dict) -> Optional[Entry]:
    kind = _SUBCATEGORY.get(row.get("subcategory") or "")
    pkg = row.get("package") or ""
    if not kind or not re.fullmatch(r"\d{4}", pkg) or not (row.get("lcsc") or "").isdigit():
        return None
    attrs = json.loads(row.get("attributes") or "{}")
    stock = int(float(row.get("stock") or 0))
    if not isinstance(attrs, dict):
        return None
    spec = parse_value(str(attrs.get("Resistance" if kind == "R" else "Capacitance", "")), kind)
    if spec is None:
        return None
    tol = _tolerance(_attr(attrs, "Tolerance"))
    volt = _voltage(_attr(attrs, "Voltage Rating")) if kind == "C" else None
    diel = _dielectric(_attr(attrs, "Temperature Coefficient")) if kind == "C" else None
    keys = ("Resistance", "Tolerance") if kind == "R" else (
        "Capacitance", "Voltage Rating", "Temperature Coefficient", "Tolerance")
    summary = " ".join(str(attrs[k]) for k in keys if attrs.get(k))
    return Entry("C" + row["lcsc"], kind, pkg, spec.value, volt, diel, tol,
                 row.get("library_type") == "base", stock, summary)


def parse_catalog(text: str) -> List[Entry]:
    """The community CSV -> chip R/C entries. ValueError if it isn't that CSV."""
    reader = csv.DictReader(io.StringIO(text))
    try:
        if not _COLUMNS <= set(reader.fieldnames or []):
            raise ValueError("not the JLCPCB Basic/Preferred parts list (columns missing)")
        return [e for e in (_entry(r) for r in reader) if e]
    except csv.Error as e:
        raise ValueError(f"unreadable parts list: {e}") from e


def _same(a: float, b: float) -> bool:
    return a == b or abs(a - b) <= 0.005 * max(abs(a), abs(b))


def suggest(p: Part, catalog: List[Entry]) -> Tuple[Optional[Entry], str]:
    """Best catalog part for a generic R/C, or (None, reason)."""
    kind = generic_kind(p)
    if not kind:
        return None, "not a chip resistor or capacitor"
    spec = parse_value(p.value, kind)
    if spec is None:
        return None, f"could not read the value '{p.value}'"
    pkg = short_footprint(p.footprint)
    cands = [e for e in catalog
             if e.kind == kind and e.package == pkg and _same(e.value, spec.value)
             and (spec.voltage is None or (e.voltage or 0) >= spec.voltage)
             and (spec.dielectric is None or e.dielectric == spec.dielectric)
             and (spec.tolerance is None or (e.tolerance is not None and e.tolerance <= spec.tolerance))]
    if not cands:
        return None, f"no Basic/Preferred {pkg} part matches '{p.value}'"
    return max(cands, key=lambda e: (e.stock > 0, e.basic, e.stock)), ""
