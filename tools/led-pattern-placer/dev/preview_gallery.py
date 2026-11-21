"""Render the preview for every pattern with fake targets into PNGs (visual sanity check).

Usage: python dev/preview_gallery.py OUT_DIR [N]
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import wx  # noqa: E402

from placer.board import Selection  # noqa: E402
from placer.patterns import REGISTRY  # noqa: E402
from placer.placement import Target  # noqa: E402
from placer.ui_wx import PlacerFrame  # noqa: E402


class Fake:
    def __init__(self, n):
        self.n = n

    def read_selection(self, prefix):
        t = [Target(f"D{i}", 0.0, 0.0, 0.0, "front") for i in range(1, self.n + 1)]
        return Selection(targets=t, prefixes=Counter({"D": self.n}), prefix="D")

    def origin(self, kind):
        return (0.0, 0.0)

    def apply(self, plan, label, lines=None):
        return []


def main(out, n=60, extra=()):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    app = wx.App()
    f = PlacerFrame(Fake(n), None)
    f.set_modes(anchor="manual", rot="radial_out")
    f.labels_cb.SetValue(False)
    for key in REGISTRY:
        f.set_pattern(key)
        for name, val in extra:
            if name in f.param_controls:
                f.param_controls[name].SetValue(val)
        f.recompute()
        f.preview.render_bitmap(500, 500).SaveFile(str(out / f"{key}.png"), wx.BITMAP_TYPE_PNG)
    f.Destroy()
    print("wrote", sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 60)
