"""Entry point for the LED Pattern Placer.

Launched by KiCad's toolbar button (KICAD_API_SOCKET/TOKEN are set in the
environment), or from a terminal while the PCB editor is open:

    /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 run.py
"""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PLUGIN_ID = "com.github.borgel.led-pattern-placer"
LOG = Path.home() / "led-pattern-placer.log"


def _settings_path(kicad) -> Path:
    try:
        return Path(kicad.get_plugin_settings_path(PLUGIN_ID)) / "settings.json"
    except Exception:
        return Path.home() / ".config" / "led-pattern-placer" / "settings.json"


def main() -> int:
    import wx
    from kipy import KiCad

    from placer.board import BoardAdapter
    from placer.ui_wx import PlacerFrame

    app = wx.App()
    try:
        kicad = KiCad()
        board = kicad.get_board()
    except Exception as e:
        wx.MessageBox(
            f"Could not connect to the KiCad PCB editor.\n\n{e}\n\n"
            "Open a board in the PCB editor and make sure the API server is enabled "
            "(Preferences > Plugins).",
            "LED Pattern Placer",
            wx.OK | wx.ICON_ERROR,
        )
        return 1
    frame = PlacerFrame(BoardAdapter(board), _settings_path(kicad))
    frame.Show()
    app.MainLoop()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        LOG.write_text(traceback.format_exc())
        raise
