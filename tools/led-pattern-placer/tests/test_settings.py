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
