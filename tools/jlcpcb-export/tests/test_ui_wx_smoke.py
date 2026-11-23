import json

import pytest

wx = pytest.importorskip("wx")

from jlcexport import settings  # noqa: E402


@pytest.fixture(scope="module")
def app():
    try:
        a = wx.App()
    except SystemExit:
        pytest.skip("no display")
    yield a


class FakeAdapter:
    def board_file(self):
        from pathlib import Path
        return Path("/proj/b.kicad_pcb")


def test_frame_builds_loads_settings_and_exports(app, tmp_path):
    from jlcexport.ui_wx import ExportFrame

    path = tmp_path / "s.json"
    settings.save(path, {"tht_mode": "pads", "x2": False, "output_dir": "fab"})
    seen = {}

    def fake_run(adapter, s, catalog_fn=None):
        seen.update(s)
        seen["catalog_fn"] = catalog_fn
        return True, "Exported 3 parts"

    f = ExportFrame(FakeAdapter(), path, run_fn=fake_run)
    try:
        cur = f.current_settings()
        assert cur["tht_mode"] == "pads" and cur["x2"] is False and cur["output_dir"] == "fab"
        assert set(cur) == set(settings.DEFAULTS)
        f.controls["skip_no_lcsc"].SetValue(True)
        f.on_export(None)
        assert seen["skip_no_lcsc"] is True and seen["tht_mode"] == "pads"
        assert callable(seen["catalog_fn"]) and seen["suggest_lcsc"] is True
        assert "Exported 3 parts" in f.summary.GetValue()
        assert json.loads(path.read_text())["skip_no_lcsc"] is True
    finally:
        f.Destroy()
