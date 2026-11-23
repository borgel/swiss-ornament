"""The export dialog: every setting, an Export button and a summary pane."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import wx

from . import catalog, settings
from .cpl import MODES
from .pipeline import run_export

_MODE_LABELS = {"origin": "Footprint origin", "pads": "Center of pads", "courtyard": "Center of courtyard"}

# (key, label, tooltip) per section; the widget type follows the default's type.
SECTIONS = [
    ("Output", [
        ("output_dir", "Output folder", "Relative paths are inside the board's folder"),
        ("lcsc_field", "LCSC part # field", "Footprint field holding the LCSC number; common aliases are also read"),
    ]),
    ("Assembly (BOM + CPL)", [
        ("include_tht", "Include through-hole parts", "JLCPCB can assemble through-hole parts"),
        ("skip_no_lcsc", "Leave out parts without an LCSC number", ""),
        ("smd_mode", "SMD placement point", "Per part: field 'JLC Origin' = origin / pads / courtyard"),
        ("tht_mode", "Through-hole placement point", "KiCad THT footprints put the origin on pin 1"),
        ("apply_rotations", "Apply known rotation fixes", "Built-in table; per part: field 'JLC Rotation Offset'"),
        ("suggest_lcsc", "Suggest LCSC numbers for resistors and capacitors without one",
         "Matched by value and size code against JLCPCB's Basic/Preferred parts list "
         "(downloaded once, refreshed weekly)"),
        ("use_suggestions", "Put suggested numbers in the BOM", "Off: only list them in the summary"),
    ]),
    ("Fabrication (Gerbers + drill)", [
        ("use_drill_origin", "Use drill/place file origin (Gerbers, drill and CPL)", ""),
        ("protel_ext", "Protel filename extensions", ""),
        ("x2", "Extended X2 format", ""),
        ("netlist", "Netlist attributes", ""),
        ("subtract_mask", "Subtract soldermask from silkscreen", ""),
        ("plot_refs", "Plot reference designators", ""),
        ("plot_values", "Plot footprint values", ""),
        ("check_zones", "Refill zones before plotting", ""),
        ("separate_th", "Separate PTH and NPTH drill files", "JLCPCB recommends separate files"),
    ]),
    ("Run", [
        ("run_drc", "Run DRC and warn about errors", ""),
        ("kicad_cli", "kicad-cli path (blank = find it)", ""),
    ]),
]


class ExportFrame(wx.Frame):
    def __init__(self, adapter, settings_path: Optional[Path], run_fn=run_export):
        super().__init__(None, title="JLCPCB Export", size=(620, 820))
        self.adapter = adapter
        self.settings_path = settings_path
        self.run_fn = run_fn
        self.controls: Dict[str, wx.Window] = {}
        self._build()
        self._load(settings.merged(settings.load(settings_path) if settings_path else {}))

    def _build(self):
        panel = wx.ScrolledWindow(self)
        panel.SetScrollRate(0, 10)
        outer = wx.BoxSizer(wx.VERTICAL)
        for title, rows in SECTIONS:
            box = wx.StaticBoxSizer(wx.VERTICAL, panel, title)
            grid = wx.FlexGridSizer(cols=2, vgap=4, hgap=8)
            grid.AddGrowableCol(1)
            for key, label, tip in rows:
                default = settings.DEFAULTS[key]
                if isinstance(default, bool):
                    ctrl = wx.CheckBox(box.GetStaticBox(), label=label)
                    grid.Add((0, 0))
                elif key in settings.CHOICES:
                    ctrl = wx.Choice(box.GetStaticBox(), choices=[_MODE_LABELS[m] for m in MODES])
                    grid.Add(wx.StaticText(box.GetStaticBox(), label=label), 0, wx.ALIGN_CENTER_VERTICAL)
                else:
                    ctrl = wx.TextCtrl(box.GetStaticBox())
                    grid.Add(wx.StaticText(box.GetStaticBox(), label=label), 0, wx.ALIGN_CENTER_VERTICAL)
                if tip:
                    ctrl.SetToolTip(tip)
                grid.Add(ctrl, 1, wx.EXPAND)
                self.controls[key] = ctrl
            box.Add(grid, 0, wx.EXPAND | wx.ALL, 6)
            outer.Add(box, 0, wx.EXPAND | wx.ALL, 6)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.export_btn = wx.Button(panel, label="Export")
        self.open_btn = wx.Button(panel, label="Open folder")
        reset_btn = wx.Button(panel, label="Restore defaults")
        self.export_btn.Bind(wx.EVT_BUTTON, self.on_export)
        self.open_btn.Bind(wx.EVT_BUTTON, self.on_open)
        reset_btn.Bind(wx.EVT_BUTTON, lambda e: self._load(dict(settings.DEFAULTS)))
        buttons.Add(self.export_btn, 0, wx.RIGHT, 6)
        buttons.Add(self.open_btn, 0, wx.RIGHT, 6)
        buttons.Add(reset_btn)
        outer.Add(buttons, 0, wx.ALL, 6)

        self.summary = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL, size=(-1, 220))
        self.summary.SetFont(wx.Font(wx.FontInfo(11).Family(wx.FONTFAMILY_TELETYPE)))
        outer.Add(self.summary, 1, wx.EXPAND | wx.ALL, 6)
        panel.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, self.on_close)

    def _load(self, s: Dict[str, Any]):
        for key, ctrl in self.controls.items():
            v = s[key]
            if isinstance(ctrl, wx.CheckBox):
                ctrl.SetValue(bool(v))
            elif isinstance(ctrl, wx.Choice):
                ctrl.SetSelection(MODES.index(v))
            else:
                ctrl.SetValue(v)

    def current_settings(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for key, ctrl in self.controls.items():
            if isinstance(ctrl, wx.CheckBox):
                out[key] = ctrl.GetValue()
            elif isinstance(ctrl, wx.Choice):
                out[key] = MODES[ctrl.GetSelection()]
            else:
                out[key] = ctrl.GetValue().strip()
        return out

    def save_settings(self):
        if self.settings_path:
            try:
                settings.save(self.settings_path, self.current_settings())
            except OSError:
                pass

    def _out_dir(self) -> Path:
        out = Path(self.current_settings()["output_dir"] or "jlcpcb").expanduser()
        return out if out.is_absolute() else Path(self.adapter.board_file()).parent / out

    def on_export(self, _evt):
        self.save_settings()
        s = self.current_settings()
        if not s["output_dir"]:
            s["output_dir"] = settings.DEFAULTS["output_dir"]
        self.summary.SetValue("Exporting…")
        wx.Yield()
        try:
            with wx.BusyCursor():
                ok, text = self.run_fn(self.adapter, s, catalog_fn=self._catalog)
        except Exception as e:  # noqa: BLE001 - surface anything unexpected in the dialog
            ok, text = False, f"Export failed unexpectedly: {e!r}"
        self.summary.SetValue(text)

    def _catalog(self):
        cache = self.settings_path.parent if self.settings_path else Path.home() / ".cache" / "jlcpcb-export"
        self.summary.SetValue("Checking the JLCPCB parts list…")
        wx.Yield()
        return catalog.load_catalog(cache)

    def on_open(self, _evt):
        path = self._out_dir()
        if not path.exists():
            wx.MessageBox(f"{path} does not exist yet. Export first.", "JLCPCB Export")
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])

    def on_close(self, evt):
        self.save_settings()
        evt.Skip()
