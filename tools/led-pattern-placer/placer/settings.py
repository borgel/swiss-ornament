"""Persist the last-used pattern, its parameters and the placement options as JSON.

Loading is forgiving: a missing or corrupt file yields {}, and any key that is unknown
or has the wrong type is dropped so defaults fill in.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Dict

from .patterns import REGISTRY, Param, defaults
from .placement import ANCHOR_MODES, FIELD_LAYERS, FIELD_POS, FIELD_VIS, LINE_LAYERS, ROT_MODES, SIDE_MODES, Options

_OPTION_CHOICES = {
    "anchor_mode": ANCHOR_MODES,
    "rot_mode": ROT_MODES,
    "side_mode": SIDE_MODES,
    "lines_layer": LINE_LAYERS,
    "field_vis": FIELD_VIS,
    "field_layer": FIELD_LAYERS,
    "field_pos": FIELD_POS,
}
_OPTION_DEFAULTS = {
    f.name: f.default for f in dataclasses.fields(Options) if f.name not in ("pattern", "params")
}


_FIELD_OPTIONS = ("field_vis", "field_layer", "field_pos")


def _type_ok(value: Any, default: Any, choices=()) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str) and (not choices or value in choices)
    if isinstance(default, tuple):
        return (
            isinstance(value, (list, tuple))
            and len(value) == len(default)
            and all(_type_ok(v, d, choices) for v, d in zip(value, default))
        )
    return False


def _param_ok(value: Any, prm: Param) -> bool:
    return _type_ok(value, prm.default, prm.choices)


def _clean(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    if raw.get("pattern") in REGISTRY:
        out["pattern"] = raw["pattern"]
    params = raw.get("params")
    if isinstance(params, dict):
        out["params"] = {
            key: {
                name: val
                for name, val in vals.items()
                for prm in REGISTRY[key].params
                if prm.name == name and _param_ok(val, prm)
            }
            for key, vals in params.items()
            if key in REGISTRY and isinstance(vals, dict)
        }
    opts = raw.get("options")
    if isinstance(opts, dict):
        # Settings from before the "${REFERENCE} text" row had one entry per field fewer.
        opts = {
            k: (list(v) + ["leave"] if k in _FIELD_OPTIONS and isinstance(v, list)
                and len(v) == len(_OPTION_DEFAULTS[k]) - 1 else v)
            for k, v in opts.items()
        }
        out["options"] = {
            k: (tuple(v) if isinstance(v, list) else v)
            for k, v in opts.items()
            if k in _OPTION_DEFAULTS and _type_ok(v, _OPTION_DEFAULTS[k], _OPTION_CHOICES.get(k, ()))
        }
    # Grid's old "serpentine" param (default on) became the common zigzag option.
    old_grid = params.get("grid") if isinstance(params, dict) else None
    if (
        out.get("pattern") == "grid"
        and isinstance(old_grid, dict)
        and old_grid.get("serpentine") is True
        and "zigzag" not in out.get("options", {})
    ):
        out.setdefault("options", {})["zigzag"] = True
    return out


def load(path: Path) -> Dict[str, Any]:
    try:
        return _clean(json.loads(Path(path).read_text()))
    except (OSError, ValueError):
        return {}


def save(path: Path, data: Dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def options_from(data: Dict[str, Any], pattern_key: str) -> Options:
    params = {**defaults(pattern_key), **data.get("params", {}).get(pattern_key, {})}
    return Options(pattern=pattern_key, params=params, **data.get("options", {}))
