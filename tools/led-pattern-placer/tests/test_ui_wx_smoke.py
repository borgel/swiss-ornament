from collections import Counter

import pytest

wx = pytest.importorskip("wx")

from placer.board import Selection  # noqa: E402
from placer.patterns import REGISTRY  # noqa: E402
from placer.placement import ANCHOR_MODES, ROT_MODES, SIDE_MODES, Target  # noqa: E402


class FakeAdapter:
    def __init__(self, n=30):
        self.n = n
        self.applied = []

    def read_selection(self, prefix):
        return Selection(
            targets=[Target(f"D{i}", 50.0 + i, 50.0, 0.0, "front") for i in range(1, self.n + 1)],
            locked=["D99"],
            markers=[("H1", 100.0, 80.0), ("BoardCircle @ (1, 2)", 1.0, 2.0)],
            prefixes=Counter({"D": self.n, "H": 1}),
            prefix=prefix or "D",
        )

    def origin(self, kind):
        return (5.0, 6.0)

    def apply(self, plan, label, lines=None, fields=None):
        self.applied.append((plan, label))
        self.lines = lines
        self.fields = fields
        return []


@pytest.fixture(scope="module")
def app():
    try:
        a = wx.App()
    except SystemExit:
        pytest.skip("no display")
    yield a


@pytest.fixture
def frame(app, tmp_path):
    from placer.ui_wx import PlacerFrame

    f = PlacerFrame(FakeAdapter(), tmp_path / "settings.json")
    yield f
    f.Destroy()


def test_every_pattern_previews_all_targets(frame):
    for key in REGISTRY:
        frame.set_pattern(key)
        frame.recompute()
        assert len(frame.plan.placements) == 30, key


def test_every_mode_combination_runs(frame):
    for a in ANCHOR_MODES:
        for r in ROT_MODES:
            for s in SIDE_MODES:
                frame.set_modes(anchor=a, rot=r, side=s)
                frame.recompute()
                assert len(frame.plan.placements) == 30


def test_marker_anchor_uses_selected_marker(frame):
    frame.set_pattern("ring")
    frame.set_modes(anchor="marker")
    frame.marker_choice.SetSelection(0)
    frame.recompute()
    xs = [p.x for p in frame.plan.placements]
    assert abs(sum(xs) / len(xs) - 100.0) < 1e-6


def test_status_mentions_counts_and_marker(frame):
    frame.recompute()
    text = frame.status.GetLabel()
    assert "30 to place" in text and "1 locked" in text and "H1" in text


def test_apply_calls_adapter_and_saves_settings(frame, tmp_path):
    frame.set_pattern("phyllotaxis")
    frame.recompute()
    frame.on_apply(None)
    assert frame.adapter.applied and frame.adapter.applied[0][1] == REGISTRY["phyllotaxis"].label
    assert (tmp_path / "settings.json").exists()


def test_settings_restored_on_open(app, tmp_path):
    from placer.ui_wx import PlacerFrame

    f = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    f.set_pattern("globe")
    f.param_controls["tilt"].SetValue(45.0)
    f.recompute()
    f.save_settings()
    f.Destroy()
    g = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    assert g.pattern_key == "globe" and g.current_params()["tilt"] == 45.0
    g.Destroy()


@pytest.mark.parametrize("n", [0, 30])
def test_on_screen_paint_does_not_raise(app, tmp_path, monkeypatch, n):
    # Off-screen rendering hid a bug: the real EVT_PAINT path raised before drawing anything.
    import traceback

    from placer import ui_wx

    errors, calls = [], []
    orig = ui_wx.Preview.on_paint

    def spy(self, evt):
        calls.append(1)
        try:
            orig(self, evt)
        except Exception:
            errors.append(traceback.format_exc())

    monkeypatch.setattr(ui_wx.Preview, "on_paint", spy)
    f = ui_wx.PlacerFrame(FakeAdapter(n), tmp_path / "s.json")
    f.preview.Unbind(wx.EVT_PAINT)
    f.preview.Bind(wx.EVT_PAINT, lambda e: spy(f.preview, e))
    f.Show()
    f.preview.Refresh()
    f.preview.Update()
    for _ in range(20):
        wx.Yield()
    f.Destroy()
    assert calls, "preview never painted"
    assert not errors, errors[0]


def test_status_explains_empty_prefix_match(frame):
    frame.selection = Selection(markers=[("R1", 0.0, 0.0)], prefixes=Counter({"R": 1}), prefix="D")
    frame.recompute()
    assert "no D footprints in the selection (found: R×1)" in " ".join(frame.status.GetLabel().split())


def test_status_explains_empty_selection(frame):
    frame.selection = Selection(prefix="")
    frame.recompute()
    assert "select the footprints to place in the PCB editor, then Refresh" in " ".join(frame.status.GetLabel().split())


def _status(frame):
    return " ".join(frame.status.GetLabel().split())


def test_globe_auto_fit_note_in_status_and_counts_disabled(frame):
    frame.set_pattern("globe")
    frame.recompute()
    assert "auto-fit:" in _status(frame)
    assert not frame.param_controls["lat_lines"].IsEnabled()
    assert not frame.param_controls["lon_lines"].IsEnabled()


def test_globe_fixed_crossings_enables_counts_and_warns_unplaced(frame):
    frame.set_pattern("globe")
    frame.param_controls["distribution"].SetSelection(1)  # crossings (my counts)
    frame.param_controls["lat_lines"].SetValue(1)
    frame.param_controls["lon_lines"].SetValue(4)
    frame.recompute()
    assert frame.param_controls["lat_lines"].IsEnabled()
    assert "not placed (pattern has 3 spots)" in _status(frame)


def test_globe_distribution_labels_are_readable(frame):
    frame.set_pattern("globe")
    labels = frame.param_controls["distribution"].GetStrings()
    assert labels == ["At crossings (auto-fit to LED count)", "At crossings (my line counts)", "Along the lines"]



def test_reference_lines_off_by_default_and_not_sent(frame):
    assert not frame.lines_cb.GetValue()
    assert not frame.lines_layer.IsEnabled() and not frame.lines_width.IsEnabled()
    frame.on_apply(None)
    assert frame.adapter.lines is None


def test_reference_lines_sent_with_layer_and_width(frame):
    frame.set_pattern("ring")
    frame.lines_cb.SetValue(True)
    frame.lines_layer.SetStringSelection("User.Drawings")
    frame.lines_width.SetValue(0.25)
    frame.recompute()
    assert frame.lines_layer.IsEnabled()
    frame.on_apply(None)
    polylines, layer, width = frame.adapter.lines
    assert layer == "User.Drawings" and width == 0.25 and len(polylines) == 1


def test_reference_line_settings_restored(app, tmp_path):
    from placer.ui_wx import PlacerFrame

    f = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    f.lines_cb.SetValue(True)
    f.lines_layer.SetStringSelection("F.Fab")
    f.lines_width.SetValue(0.3)
    f.save_settings()
    f.Destroy()
    g = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    assert g.lines_cb.GetValue() and g.lines_layer.GetStringSelection() == "F.Fab" and g.lines_width.GetValue() == 0.3
    g.Destroy()


# --- zigzag + fields -------------------------------------------------------


def test_zigzag_checkbox_enabled_only_for_row_patterns(frame):
    for key, pat in REGISTRY.items():
        frame.set_pattern(key)
        frame.recompute()
        assert frame.zigzag_cb.IsEnabled() == pat.rows, key


def test_zigzag_reaches_the_plan(frame):
    frame.set_pattern("grid")
    frame.set_modes(rot="fixed")
    frame.zigzag_cb.SetValue(True)
    frame.recompute()
    opts, _ = frame.current_options()
    assert opts.zigzag
    assert {round(p.orientation) % 360 for p in frame.plan.placements} == {0, 180}


def test_fields_default_to_leave_and_are_sent(frame):
    from placer.placement import FIELD_NAMES

    assert len(frame.field_vis_choices) == len(FIELD_NAMES) == len(frame.field_layer_choices)
    frame.on_apply(None)
    assert frame.adapter.fields == (("leave",) * 5, ("leave",) * 5, ("leave",) * 5)
    frame.field_vis_choices[1].SetStringSelection("hide")
    frame.field_layer_choices[0].SetStringSelection("Fab (side)")
    frame.on_apply(None)
    assert frame.adapter.fields[:2] == (("leave", "hide", "leave", "leave", "leave"),
                                        ("Fab (side)", "leave", "leave", "leave", "leave"))


def test_zigzag_and_fields_restored(app, tmp_path):
    from placer.ui_wx import PlacerFrame

    f = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    f.set_pattern("globe")
    f.zigzag_cb.SetValue(True)
    f.field_vis_choices[1].SetStringSelection("hide")
    f.field_layer_choices[0].SetStringSelection("User.3")
    f.save_settings()
    f.Destroy()
    g = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    assert g.zigzag_cb.GetValue()
    assert g.field_vis_choices[1].GetStringSelection() == "hide"
    assert g.field_layer_choices[0].GetStringSelection() == "User.3"
    g.Destroy()


def test_field_position_column_sent_and_restored(app, tmp_path):
    from placer.ui_wx import PlacerFrame

    f = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    assert len(f.field_pos_choices) == 5
    f.field_pos_choices[0].SetStringSelection("center")
    f.on_apply(None)
    assert f.adapter.fields[2] == ("center", "leave", "leave", "leave", "leave")
    f.save_settings()
    f.Destroy()
    g = PlacerFrame(FakeAdapter(), tmp_path / "s.json")
    assert g.field_pos_choices[0].GetStringSelection() == "center"
    g.Destroy()


def test_reference_text_row_has_no_visibility_control(frame):
    from placer.placement import FIELD_NAMES, REF_TEXT

    k = FIELD_NAMES.index(REF_TEXT)
    assert not frame.field_vis_choices[k].IsEnabled()
    assert all(c.IsEnabled() for i, c in enumerate(frame.field_vis_choices) if i != k)
    assert frame.field_layer_choices[k].IsEnabled() and frame.field_pos_choices[k].IsEnabled()
