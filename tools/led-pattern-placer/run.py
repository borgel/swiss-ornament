"""SPIKE entrypoint: verifies wx + kipy work inside KiCad's plugin venv.

Replaced by the real launcher in Task 8.
"""
from __future__ import annotations

import os
import traceback

LOG = os.path.expanduser("~/led-pattern-placer-spike.log")


def log(msg: str) -> None:
    with open(LOG, "a") as f:
        f.write(msg + "\n")


try:
    import wx
except Exception:
    log("import wx failed:\n" + traceback.format_exc())
    raise

from kipy import KiCad
from kipy.board_types import FootprintInstance
from kipy.proto.board.board_types_pb2 import BoardLayer


def describe(board) -> str:
    lines = []
    for item in board.get_selection():
        if isinstance(item, FootprintInstance):
            p = item.position
            lines.append(
                f"FP {item.reference_field.text.value}: ({p.x / 1e6:.3f}, {p.y / 1e6:.3f}) mm, "
                f"orient {item.orientation.degrees:.1f}, "
                f"{'BACK' if item.layer == BoardLayer.BL_B_Cu else 'front'}, locked={item.locked}"
            )
        else:
            bb = board.get_item_bounding_box(item)
            c = bb.center() if bb else None
            lines.append(f"{type(item).__name__}: center {c}")
    return "\n".join(lines) or "(nothing selected)"


class SpikeFrame(wx.Frame):
    def __init__(self, kicad: KiCad):
        super().__init__(None, title="LED Pattern Placer — spike", size=(640, 400))
        self.kicad = kicad
        panel = wx.Panel(self)
        self.text = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY)
        refresh = wx.Button(panel, label="Refresh")
        flip = wx.Button(panel, label="Flip + move first footprint (one commit)")
        refresh.Bind(wx.EVT_BUTTON, lambda e: self.refresh())
        flip.Bind(wx.EVT_BUTTON, lambda e: self.flip_first())
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(refresh, 0, wx.ALL, 4)
        row.Add(flip, 0, wx.ALL, 4)
        col = wx.BoxSizer(wx.VERTICAL)
        col.Add(row)
        col.Add(self.text, 1, wx.EXPAND | wx.ALL, 4)
        panel.SetSizer(col)
        self.refresh()

    def refresh(self):
        try:
            board = self.kicad.get_board()
            self.text.SetValue(f"KiCad {self.kicad.get_version()}\n\n{describe(board)}")
        except Exception:
            self.text.SetValue(traceback.format_exc())

    def flip_first(self):
        try:
            board = self.kicad.get_board()
            fps = [i for i in board.get_selection() if isinstance(i, FootprintInstance)]
            if not fps:
                return
            fp = fps[0]
            commit = board.begin_commit()
            board.flip_items(fp)
            fp.position.x += 1_000_000  # also move 1 mm so we can see both land in one undo
            board.update_items(fp)
            board.push_commit(commit, "spike flip+move")
            self.refresh()
        except Exception:
            self.text.SetValue(traceback.format_exc())
            log(traceback.format_exc())


def main():
    app = wx.App()
    SpikeFrame(KiCad()).Show()
    app.MainLoop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        raise
