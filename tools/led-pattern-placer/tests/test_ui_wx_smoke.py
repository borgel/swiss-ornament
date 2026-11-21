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

    def apply(self, plan, label):
        self.applied.append((plan, label))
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
