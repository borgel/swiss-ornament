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
from typing import List, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

PLUGIN_ID = "com.github.borgel.led-pattern-placer"
LOG = Path.home() / "led-pattern-placer.log"


def candidate_sockets(env: Mapping[str, str], sock_dir: Path = Path("/tmp/kicad")) -> List[str]:
    """API sockets to try: the one KiCad hands the plugin, else the default and per-process ones.

    The standalone PCB editor serves its own socket (api-<pid>.sock), so a terminal launch
    must look past the default api.sock that the project manager owns.
    """
    if env.get("KICAD_API_SOCKET"):
        return [env["KICAD_API_SOCKET"]]
    found = [sock_dir / "api.sock"] if (sock_dir / "api.sock").exists() else []
    found += sorted(sock_dir.glob("api-*.sock"))
    return [f"ipc://{p}" for p in found]


def connect():
    """Return (kicad, board) for the first socket with an open PCB."""
    from kipy import KiCad

    errors = []
    for sock in candidate_sockets(os.environ) or [None]:
        try:
            kicad = KiCad(socket_path=sock) if sock else KiCad()
            return kicad, kicad.get_board()
        except Exception as e:
            errors.append(f"{sock}: {e}")
    raise RuntimeError("\n".join(errors) or "no KiCad API socket found")


def _settings_path(kicad) -> Path:
    try:
        return Path(kicad.get_plugin_settings_path(PLUGIN_ID)) / "settings.json"
    except Exception:
        return Path.home() / ".config" / "led-pattern-placer" / "settings.json"


def main() -> int:
    import wx

    from placer.board import BoardAdapter
    from placer.ui_wx import PlacerFrame

    app = wx.App()
    try:
        kicad, board = connect()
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
