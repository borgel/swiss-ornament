"""Persist dialog settings as JSON. Loading drops unknown keys and wrong types/choices."""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Dict

from .cpl import MODES
from .fab import FabOptions

DEFAULTS: Dict[str, Any] = {
    "output_dir": "jlcpcb",
    "lcsc_field": "LCSC",
    "include_tht": True,
    "skip_no_lcsc": False,
    "smd_mode": "origin",
    "tht_mode": "courtyard",
    "apply_rotations": True,
    "suggest_lcsc": True,
    "use_suggestions": True,
    "kicad_cli": "",
    **{f.name: f.default for f in dataclasses.fields(FabOptions)},
}
CHOICES = {"smd_mode": MODES, "tht_mode": MODES}


def _valid(key: str, value: Any) -> bool:
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str) and (key not in CHOICES or value in CHOICES[key])
    return False


def load(path) -> Dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in DEFAULTS and _valid(k, v)}


def save(path, data: Dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, sort_keys=True))


def merged(data: Dict[str, Any]) -> Dict[str, Any]:
    return {**DEFAULTS, **data}


def fab_options(s: Dict[str, Any]) -> FabOptions:
    return FabOptions(**{f.name: s[f.name] for f in dataclasses.fields(FabOptions)})
