"""Natural (human) ordering of reference designators: D1, D2, ..., D10."""
from __future__ import annotations

import re
from typing import Iterable, List, Tuple, Union

_RUN = re.compile(r"(\d+)")


def natural_key(ref: str) -> Tuple[Union[str, int], ...]:
    """Split a designator into alternating text / integer runs for sorting."""
    parts = _RUN.split(ref)
    return tuple(int(p) if p.isdigit() else p.lower() for p in parts)


def sort_refs(refs: Iterable[str]) -> List[str]:
    return sorted(refs, key=natural_key)


def common_prefix(ref: str) -> str:
    """Leading letters of a designator: "LED12" -> "LED"."""
    m = re.match(r"[A-Za-z_]*", ref)
    return m.group(0) if m else ""
