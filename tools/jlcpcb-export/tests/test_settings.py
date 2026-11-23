import json

from jlcexport import settings
from jlcexport.fab import FabOptions


def test_defaults():
    d = settings.DEFAULTS
    assert d["output_dir"] == "jlcpcb" and d["lcsc_field"] == "LCSC"
    assert d["smd_mode"] == "origin" and d["tht_mode"] == "courtyard"
    assert d["include_tht"] and not d["skip_no_lcsc"] and d["apply_rotations"]
    assert d["suggest_lcsc"] and d["use_suggestions"]
    assert d["kicad_cli"] == "" and d["x2"] and d["separate_th"] and not d["use_drill_origin"]


def test_round_trip(tmp_path):
    p = tmp_path / "s.json"
    data = {"output_dir": "fab", "tht_mode": "pads", "x2": False}
    settings.save(p, data)
    assert settings.load(p) == data


def test_bad_values_dropped(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"tht_mode": "middle", "x2": "yes", "bogus": 1, "lcsc_field": "LCSC Part #"}))
    assert settings.load(p) == {"lcsc_field": "LCSC Part #"}


def test_missing_or_corrupt(tmp_path):
    assert settings.load(tmp_path / "none.json") == {}
    (tmp_path / "c.json").write_text("{nope")
    assert settings.load(tmp_path / "c.json") == {}


def test_merged_and_fab_options():
    s = settings.merged({"x2": False})
    assert s["x2"] is False and s["lcsc_field"] == "LCSC"
    o = settings.fab_options(s)
    assert isinstance(o, FabOptions) and o.x2 is False and o.separate_th is True
