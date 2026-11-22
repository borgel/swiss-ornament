"""Known rotation offsets between KiCad library footprints and JLCPCB's part models."""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

Rule = Tuple[str, float]
_CSV = Path(__file__).with_name("rotations.csv")


def builtin_rules() -> List[Rule]:
    """(regex, degrees) from rotations.csv, first occurrence of each pattern kept."""
    rules: List[Rule] = []
    seen = set()
    with _CSV.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pat = row["regex"].strip()
            if pat and pat not in seen:
                seen.add(pat)
                rules.append((pat, float(row["rotation"])))
    return rules


def match_rotation(footprint: str, rules: Sequence[Rule]) -> Optional[Rule]:
    """The longest pattern that matches the footprint name (most specific wins)."""
    best: Optional[Rule] = None
    for pat, deg in rules:
        if re.search(pat, footprint) and (best is None or len(pat) > len(best[0])):
            best = (pat, deg)
    return best
