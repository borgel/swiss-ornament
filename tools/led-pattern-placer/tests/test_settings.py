from placer import settings
from placer.patterns import defaults


def test_roundtrip(tmp_path):
    path = tmp_path / "s.json"
    data = {
        "pattern": "ring",
        "params": {"ring": {**defaults("ring"), "radius": 12.5}},
        "options": {"rot_mode": "radial_out", "min_spacing": 1.5},
    }
    settings.save(path, data)
    assert settings.load(path) == data


def test_missing_file_returns_empty(tmp_path):
    assert settings.load(tmp_path / "nope.json") == {}


def test_corrupt_json_returns_empty(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json")
    assert settings.load(p) == {}


def test_wrong_type_param_falls_back_to_default(tmp_path):
    p = tmp_path / "s.json"
    settings.save(p, {"pattern": "ring", "params": {"ring": {"radius": "big", "rings": 3, "bogus": 1}}})
    loaded = settings.load(p)
    assert loaded["params"]["ring"] == {"rings": 3}
    opts = settings.options_from(loaded, "ring")
    assert opts.params["radius"] == 20.0 and opts.params["rings"] == 3


def test_int_accepted_for_float_param(tmp_path):
    p = tmp_path / "s.json"
    settings.save(p, {"params": {"ring": {"radius": 15}}})
    assert settings.options_from(settings.load(p), "ring").params["radius"] == 15


def test_unknown_pattern_and_option_dropped(tmp_path):
    p = tmp_path / "s.json"
    settings.save(p, {"pattern": "nope", "params": {"nope": {}}, "options": {"rot_mode": "radial_in", "x": 1, "anchor_mode": 5}})
    loaded = settings.load(p)
    assert "pattern" not in loaded and loaded["params"] == {} and loaded["options"] == {"rot_mode": "radial_in"}


def test_options_from_empty_uses_defaults():
    o = settings.options_from({}, "grid")
    assert o.pattern == "grid" and o.params == defaults("grid") and o.rot_mode == "keep"


# --- zigzag + fields -------------------------------------------------------

import json

import pytest

from placer.placement import FIELD_LAYERS, FIELD_NAMES, FIELD_VIS, Options, resolve_field_layer


def test_zigzag_option_round_trips(tmp_path):
    p = tmp_path / "s.json"
    settings.save(p, {"pattern": "globe", "options": {"zigzag": True}})
    assert settings.load(p)["options"] == {"zigzag": True}


def test_old_grid_serpentine_migrates_to_zigzag(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"pattern": "grid", "params": {"grid": {"serpentine": True, "cols": 4}}}))
    loaded = settings.load(p)
    assert loaded["options"]["zigzag"] is True
    assert loaded["params"]["grid"] == {"cols": 4}


def test_old_grid_serpentine_does_not_override_saved_zigzag(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"pattern": "grid", "params": {"grid": {"serpentine": True}}, "options": {"zigzag": False}}))
    assert settings.load(p)["options"]["zigzag"] is False


def test_field_defaults_leave_everything():
    o = Options("grid", {})
    assert o.field_vis == ("leave",) * len(FIELD_NAMES)
    assert o.field_layer == ("leave",) * len(FIELD_NAMES)
    assert FIELD_NAMES == ("Reference", "Value", "Datasheet", "Description", "${REFERENCE} text")
    assert FIELD_VIS == ("leave", "show", "hide")
    assert FIELD_LAYERS[:3] == ("leave", "Silkscreen (side)", "Fab (side)")


def test_field_tuples_round_trip(tmp_path):
    p = tmp_path / "s.json"
    opts = {"field_vis": ["leave", "hide", "leave", "show", "hide"],
            "field_layer": ["Fab (side)", "leave", "User.2", "leave", "Fab (side)"]}
    settings.save(p, {"pattern": "grid", "options": opts})
    loaded = settings.load(p)["options"]
    assert loaded == {k: tuple(v) for k, v in opts.items()}
    assert Options("grid", {}, **loaded).field_vis[1] == "hide"


@pytest.mark.parametrize("bad", [["leave", "nope", "leave", "leave"], ["leave", "hide"], "hide", [1, 2, 3, 4]])
def test_field_tuple_with_bad_value_dropped(tmp_path, bad):
    p = tmp_path / "s.json"
    settings.save(p, {"pattern": "grid", "options": {"field_vis": bad}})
    assert "field_vis" not in settings.load(p).get("options", {})


@pytest.mark.parametrize(
    "choice,side,want",
    [
        ("leave", "front", None),
        ("Silkscreen (side)", "front", "F.Silkscreen"),
        ("Silkscreen (side)", "back", "B.Silkscreen"),
        ("Fab (side)", "front", "F.Fab"),
        ("Fab (side)", "back", "B.Fab"),
        ("User.3", "back", "User.3"),
    ],
)
def test_resolve_field_layer(choice, side, want):
    assert resolve_field_layer(choice, side) == want


def test_field_pos_defaults_and_round_trip(tmp_path):
    from placer.placement import FIELD_POS

    assert FIELD_POS == ("leave", "center")
    assert Options("grid", {}).field_pos == ("leave",) * 5
    p = tmp_path / "s.json"
    settings.save(p, {"pattern": "grid", "options": {"field_pos": ["center", "leave", "leave", "leave", "center"]}})
    assert settings.load(p)["options"]["field_pos"] == ("center", "leave", "leave", "leave", "center")
    settings.save(p, {"pattern": "grid", "options": {"field_pos": ["middle", "leave", "leave", "leave", "leave"]}})
    assert "field_pos" not in settings.load(p).get("options", {})


def test_four_field_settings_from_previous_version_gain_a_leave(tmp_path):
    p = tmp_path / "s.json"
    old = {"field_vis": ["leave", "hide", "leave", "leave"], "field_layer": ["Fab (side)", "leave", "leave", "leave"],
           "field_pos": ["center", "leave", "leave", "leave"]}
    settings.save(p, {"pattern": "grid", "options": old})
    loaded = settings.load(p)["options"]
    assert loaded == {k: tuple(v) + ("leave",) for k, v in old.items()}
