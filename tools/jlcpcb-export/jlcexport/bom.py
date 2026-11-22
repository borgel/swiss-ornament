"""BOM rows in JLCPCB's format, and the CSV writer shared with the CPL."""
from __future__ import annotations

import csv
import re
from typing import Dict, List, Tuple

from .parts import Part, lcsc_of

BOM_HEADER = ["Comment", "Designator", "Footprint", "JLCPCB Part #"]
_SIZE_CODE = re.compile(r"^(?:R|C|L|D|LED|F)_(\d{4})_")


def ascii_comment(value: str) -> str:
    s = value.replace("µ", "u").replace("μ", "u").replace("Ω", "ohm")
    return s.encode("ascii", "ignore").decode().strip()


def short_footprint(name: str) -> str:
    m = _SIZE_CODE.match(name)
    return m.group(1) if m else name


def natural_key(ref: str):
    return [int(t) if t.isdigit() else t.upper() for t in re.split(r"(\d+)", ref)]


def _chunks(refs: List[str], max_bytes: int) -> List[str]:
    cells, cur = [], ""
    for r in refs:
        cand = f"{cur},{r}" if cur else r
        if cur and len(cand.encode()) > max_bytes:
            cells.append(cur)
            cur = r
        else:
            cur = cand
    if cur:
        cells.append(cur)
    return cells


def bom_rows(parts, lcsc_field: str = "LCSC", max_cell_bytes: int = 2000) -> List[List[str]]:
    groups: Dict[Tuple[str, str, str], List[str]] = {}
    for p in parts:
        key = (ascii_comment(p.value), short_footprint(p.footprint), lcsc_of(p, lcsc_field))
        groups.setdefault(key, []).append(p.ref.upper())
    rows = []
    for (comment, fp, lcsc), refs in groups.items():
        for cell in _chunks(sorted(refs, key=natural_key), max_cell_bytes):
            rows.append([comment, cell, fp, lcsc])
    return rows


def write_csv(path, header: List[str], rows: List[List[str]]) -> None:
    """UTF-8 without a byte-order mark, CRLF line ends, minimal quoting."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
