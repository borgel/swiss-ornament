"""wxPython dialog: pattern form (generated from Param schemas) + live preview.

The frame is a normal top-level window in the plugin's own process, so KiCad stays
fully usable while it is open; "Refresh from selection" re-reads the board.
"""
from __future__ import annotations

import math
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import wx

from . import settings
from .patterns import REGISTRY, Param, defaults
from .placement import (
    ANCHOR_MODES,
    FIELD_LAYERS,
    FIELD_NAMES,
    FIELD_POS,
    FIELD_VIS,
    REF_TEXT,
    LINE_LAYERS,
    ROT_MODES,
    SIDE_MODES,
    Options,
    Plan,
    plan_placements,
    reference_polylines,
)

ANCHOR_LABELS = {
    "marker": "Selected marker item",
    "first": "First footprint stays put",
    "centroid": "Centroid of selection",
    "drill_origin": "Drill/place origin",
    "grid_origin": "Grid origin",
    "manual": "Manual X/Y",
}
ROT_LABELS = {
    "keep": "Keep current",
    "fixed": "Fixed angle",
    "radial_out": "Face outward",
    "radial_in": "Face inward",
    "tangent": "Follow path",
}
SIDE_LABELS = {
    "keep": "Keep current side",
    "front": "All front",
    "back": "All back",
    "alternate": "Alternate front/back",
    "split": "First half front, second half back",
}
CHOICE_LABELS = {
    "equal_pitch": "Equal spacing",
    "equal_count": "Equal count per ring",
    "lat_first": "Latitudes first",
    "lon_first": "Longitudes first",
    "major_first": "Around the hole first",
    "tube_first": "Around the tube first",
    "crossings_auto": "At crossings (auto-fit to LED count)",
    "crossings": "At crossings (my line counts)",
    "along_lines": "Along the lines",
}


def _spin_float(parent, value, lo, hi, inc=0.1, digits=2):
    c = wx.SpinCtrlDouble(parent, min=lo, max=hi, initial=value, inc=inc, size=(110, -1))
    c.SetDigits(digits)
    return c


class Preview(wx.Panel):
    def __init__(self, parent, frame: "PlacerFrame"):
        super().__init__(parent, style=wx.FULL_REPAINT_ON_RESIZE)
        self.frame = frame
        self.SetMinSize((460, 460))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.Bind(wx.EVT_PAINT, self.on_paint)

    def on_paint(self, _evt):
        dc = wx.BufferedPaintDC(self)  # a MemoryDC subclass, which wx.GCDC accepts (AutoBufferedPaintDC is not, on macOS)
        self.draw(dc, *self.GetClientSize())

    def render_bitmap(self, w: int, h: int) -> wx.Bitmap:
        """Render the preview off-screen (used by dev/preview_gallery.py)."""
        bmp = wx.Bitmap(w, h)
        dc = wx.MemoryDC(bmp)
        self.draw(dc, w, h)
        dc.SelectObject(wx.NullBitmap)
        return bmp

    def draw(self, dc: wx.DC, w: int, h: int):
        gc = wx.GCDC(dc)
        bg = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)
        fg = wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)
        faint = wx.Colour((bg.Red() + fg.Red()) // 2, (bg.Green() + fg.Green()) // 2, (bg.Blue() + fg.Blue()) // 2)
        gc.SetBackground(wx.Brush(bg))
        gc.Clear()
        plan: Optional[Plan] = self.frame.plan
        if not plan or not plan.placements:
            gc.SetTextForeground(fg)
            gc.DrawText("Select footprints in the PCB editor, then Refresh.", 12, 12)
            return
        xs = [p.px for p in plan.placements] + [0.0]
        ys = [p.py for p in plan.placements] + [0.0]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
        scale = 0.8 * min(w, h) / span
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2

        def to_px(x: float, y: float) -> Tuple[int, int]:
            return int(w / 2 + (x - cx) * scale), int(h / 2 - (y - cy) * scale)

        # guide curves (globe/torus wireframe) if the pattern has them, else the path order
        gc.SetPen(wx.Pen(faint, 1))
        for line in plan.guides or [plan.path]:
            pts = [to_px(x, y) for x, y in line]
            if len(pts) > 1:
                gc.DrawLines(pts)
        # anchor (pattern origin)
        ax, ay = to_px(0.0, 0.0)
        gc.SetPen(wx.Pen(wx.Colour(0, 150, 220), 2))
        gc.DrawLine(ax - 8, ay, ax + 9, ay)
        gc.DrawLine(ax, ay - 8, ax, ay + 9)
        # points
        overlapping = {r for pair in plan.overlaps for r in pair}
        dot = max(3, min(8, int(self.frame.min_spacing_ctrl.GetValue() * scale / 2)))
        show_labels = self.frame.labels_cb.GetValue()
        gc.SetFont(wx.Font(wx.FontInfo(8)))
        for p in plan.placements:
            x, y = to_px(p.px, p.py)
            colour = wx.Colour(220, 40, 40) if p.ref in overlapping else fg
            gc.SetPen(wx.Pen(colour, 2))
            gc.SetBrush(wx.Brush(colour) if p.side == "front" else wx.TRANSPARENT_BRUSH)
            gc.DrawCircle(x, y, dot)
            t = math.radians(p.visual_deg)
            gc.DrawLine(x, y, int(x + math.cos(t) * dot * 2), int(y - math.sin(t) * dot * 2))
            if show_labels:
                gc.SetTextForeground(colour)
                gc.DrawText(p.ref, x + dot + 2, y - dot - 10)
        # scale bar: 10 mm
        bar = 10 * scale
        gc.SetPen(wx.Pen(fg, 2))
        gc.DrawLine(12, h - 16, int(12 + bar), h - 16)
        gc.SetTextForeground(fg)
        gc.DrawText("10 mm", 12, h - 34)
        legend = "filled = front · hollow = back · tick = LED +X · red = closer than min spacing"
        gc.SetTextForeground(faint)
        gc.DrawText(legend, 12, 8)


class PlacerFrame(wx.Frame):
    def __init__(self, adapter, settings_path: Optional[Path]):
        super().__init__(None, title="LED Pattern Placer", size=(1040, 720))
        self.adapter = adapter
        self.settings_path = settings_path
        self.data: Dict[str, Any] = settings.load(settings_path) if settings_path else {}
        self.params: Dict[str, Dict[str, Any]] = {k: defaults(k) for k in REGISTRY}
        for k, v in self.data.get("params", {}).items():
            self.params[k].update(v)
        self.pattern_key = self.data.get("pattern", next(iter(REGISTRY)))
        self.param_controls: Dict[str, wx.Window] = {}
        self.selection = None
        self.plan: Optional[Plan] = None
        self._pending = None
        self._build()
        self._load_options(self.data.get("options", {}))
        self.refresh_selection()

    # ---- layout ---------------------------------------------------------

    def _build(self):
        root = wx.Panel(self)
        left = wx.ScrolledWindow(root, style=wx.VSCROLL)
        left.SetScrollRate(0, 12)
        col = wx.BoxSizer(wx.VERTICAL)

        top = wx.FlexGridSizer(2, 4, 4)
        self.pattern_choice = wx.Choice(left, choices=[p.label for p in REGISTRY.values()])
        self.pattern_choice.SetSelection(list(REGISTRY).index(self.pattern_key))
        self.prefix_ctrl = wx.TextCtrl(left, size=(80, -1), style=wx.TE_PROCESS_ENTER)
        refresh = wx.Button(left, label="Refresh from selection")
        top.AddMany([(wx.StaticText(left, label="Pattern")), (self.pattern_choice, 0, wx.EXPAND)])
        top.AddMany([(wx.StaticText(left, label="Place prefix")), (self.prefix_ctrl,)])
        col.Add(top, 0, wx.ALL | wx.EXPAND, 6)
        col.Add(refresh, 0, wx.LEFT | wx.RIGHT, 6)
        self.status = wx.StaticText(left, label="")
        col.Add(self.status, 0, wx.ALL, 6)

        self.param_box = wx.StaticBoxSizer(wx.VERTICAL, left, "Pattern settings")
        self.param_grid = wx.FlexGridSizer(2, 4, 6)
        self.param_box.Add(self.param_grid, 0, wx.ALL, 4)
        col.Add(self.param_box, 0, wx.ALL | wx.EXPAND, 6)

        pl = wx.StaticBoxSizer(wx.VERTICAL, left, "Placement")
        g = wx.FlexGridSizer(2, 4, 6)
        sb = pl.GetStaticBox()
        self.anchor_choice = wx.Choice(sb, choices=[ANCHOR_LABELS[m] for m in ANCHOR_MODES])
        self.marker_choice = wx.Choice(sb)
        self.manual_x = _spin_float(sb, 0.0, -10000, 10000)
        self.manual_y = _spin_float(sb, 0.0, -10000, 10000)
        self.rotation_ctrl = _spin_float(sb, 0.0, -360, 360, 1.0, 1)
        self.mirror_cb = wx.CheckBox(sb, label="Mirror X")
        self.reverse_cb = wx.CheckBox(sb, label="Reverse order")
        self.zigzag_cb = wx.CheckBox(sb, label="Zigzag rows (turn backward rows 180°)")
        self.zigzag_cb.SetToolTip("For chained parts like addressable LEDs: each row continues where the last "
                                  "ended and parts on backward rows turn around. Row patterns only.")
        self.offset_ctrl = wx.SpinCtrl(sb, min=-10000, max=10000, initial=0, size=(110, -1))
        self.min_spacing_ctrl = _spin_float(sb, 2.0, 0, 100)
        for label, ctrl in [
            ("Anchor", self.anchor_choice),
            ("Marker", self.marker_choice),
            ("X (mm)", self.manual_x),
            ("Y (mm)", self.manual_y),
            ("Rotate pattern (deg)", self.rotation_ctrl),
            ("", self.mirror_cb),
            ("", self.reverse_cb),
            ("", self.zigzag_cb),
            ("Start index offset", self.offset_ctrl),
            ("Min spacing (mm)", self.min_spacing_ctrl),
        ]:
            g.Add(wx.StaticText(sb, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(ctrl)
        pl.Add(g, 0, wx.ALL, 4)
        col.Add(pl, 0, wx.ALL | wx.EXPAND, 6)

        ro = wx.StaticBoxSizer(wx.VERTICAL, left, "LED orientation and side")
        g = wx.FlexGridSizer(2, 4, 6)
        sb = ro.GetStaticBox()
        self.rot_choice = wx.Choice(sb, choices=[ROT_LABELS[m] for m in ROT_MODES])
        self.rot_fixed_ctrl = _spin_float(sb, 0.0, -360, 360, 1.0, 1)
        self.rot_offset_ctrl = _spin_float(sb, 0.0, -360, 360, 1.0, 1)
        self.side_choice = wx.Choice(sb, choices=[SIDE_LABELS[m] for m in SIDE_MODES])
        self.side_back_cb = wx.CheckBox(sb, label="Start on back")
        for label, ctrl in [
            ("Rotation", self.rot_choice),
            ("Fixed angle (deg)", self.rot_fixed_ctrl),
            ("Extra offset (deg)", self.rot_offset_ctrl),
            ("Side", self.side_choice),
            ("", self.side_back_cb),
        ]:
            g.Add(wx.StaticText(sb, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(ctrl)
        ro.Add(g, 0, wx.ALL, 4)
        col.Add(ro, 0, wx.ALL | wx.EXPAND, 6)

        fb = wx.StaticBoxSizer(wx.VERTICAL, left, "Fields on placed footprints")
        sb = fb.GetStaticBox()
        g = wx.FlexGridSizer(4, 4, 6)
        for text in ("Field", "Visibility", "Layer", "Position"):
            g.Add(wx.StaticText(sb, label=text))
        self.field_vis_choices: List[wx.Choice] = []
        self.field_layer_choices: List[wx.Choice] = []
        self.field_pos_choices: List[wx.Choice] = []
        for name in FIELD_NAMES:
            vis = wx.Choice(sb, choices=list(FIELD_VIS))
            lay = wx.Choice(sb, choices=list(FIELD_LAYERS))
            pos = wx.Choice(sb, choices=list(FIELD_POS))
            for c in (vis, lay, pos):
                c.SetSelection(0)
            if name == REF_TEXT:
                vis.Disable()  # KiCad >= 9.0.1 text items are always visible
                vis.SetToolTip("Text items can't be hidden in KiCad 9.0.1+; move it to an unused layer instead.")
            g.Add(wx.StaticText(sb, label=name), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(vis)
            g.Add(lay)
            g.Add(pos)
            self.field_vis_choices.append(vis)
            self.field_layer_choices.append(lay)
            self.field_pos_choices.append(pos)
        fb.Add(g, 0, wx.ALL, 4)
        fb.Add(wx.StaticText(sb, label="Applied with the placement. \"(side)\" picks F.* or B.* per part;\n"
                                       "\"center\" puts the text on the part's origin."), 0, wx.ALL, 4)
        col.Add(fb, 0, wx.ALL | wx.EXPAND, 6)

        rl = wx.StaticBoxSizer(wx.VERTICAL, left, "Board reference lines")
        sb = rl.GetStaticBox()
        self.lines_cb = wx.CheckBox(sb, label="Draw reference lines on board")
        self.lines_layer = wx.Choice(sb, choices=list(LINE_LAYERS))
        self.lines_layer.SetSelection(0)
        self.lines_width = _spin_float(sb, 0.1, 0.01, 5.0, 0.05, 2)
        rl.Add(self.lines_cb, 0, wx.ALL, 4)
        g = wx.FlexGridSizer(2, 4, 6)
        for label, ctrl in [("Layer", self.lines_layer), ("Width (mm)", self.lines_width)]:
            g.Add(wx.StaticText(sb, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            g.Add(ctrl)
        rl.Add(g, 0, wx.ALL, 4)
        rl.Add(wx.StaticText(sb, label="Re-applying replaces the previous lines. Right after Apply,\n"
                                       "undo takes two steps (ungroup, then placement + lines)."), 0, wx.ALL, 4)
        col.Add(rl, 0, wx.ALL | wx.EXPAND, 6)

        self.labels_cb = wx.CheckBox(left, label="Show designators in preview")
        self.labels_cb.SetValue(True)
        col.Add(self.labels_cb, 0, wx.ALL, 6)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        apply_btn = wx.Button(left, label="Apply to board")
        close_btn = wx.Button(left, label="Close")
        buttons.Add(apply_btn, 0, wx.RIGHT, 6)
        buttons.Add(close_btn)
        col.Add(buttons, 0, wx.ALL, 6)
        left.SetSizer(col)

        self.preview = Preview(root, self)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(left, 0, wx.EXPAND)
        row.Add(self.preview, 1, wx.EXPAND | wx.ALL, 6)
        root.SetSizer(row)
        left.SetMinSize((440, -1))

        self._rebuild_params()

        self.pattern_choice.Bind(wx.EVT_CHOICE, lambda e: self.set_pattern(list(REGISTRY)[e.GetSelection()]))
        refresh.Bind(wx.EVT_BUTTON, lambda e: self.refresh_selection())
        self.prefix_ctrl.Bind(wx.EVT_TEXT_ENTER, lambda e: self.refresh_selection())
        apply_btn.Bind(wx.EVT_BUTTON, self.on_apply)
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.Close())
        self.Bind(wx.EVT_CLOSE, self.on_close)
        for c in (self.anchor_choice, self.marker_choice, self.rot_choice, self.side_choice):
            c.Bind(wx.EVT_CHOICE, self.schedule)
        self.lines_layer.Bind(wx.EVT_CHOICE, self.schedule)
        self.lines_width.Bind(wx.EVT_SPINCTRLDOUBLE, self.schedule)
        for c in (self.mirror_cb, self.reverse_cb, self.zigzag_cb, self.side_back_cb, self.labels_cb, self.lines_cb):
            c.Bind(wx.EVT_CHECKBOX, self.schedule)
        for c in (self.manual_x, self.manual_y, self.rotation_ctrl, self.min_spacing_ctrl,
                  self.rot_fixed_ctrl, self.rot_offset_ctrl):
            c.Bind(wx.EVT_SPINCTRLDOUBLE, self.schedule)
            c.Bind(wx.EVT_TEXT, self.schedule)
        self.offset_ctrl.Bind(wx.EVT_SPINCTRL, self.schedule)
        self.offset_ctrl.Bind(wx.EVT_TEXT, self.schedule)
        self.left = left

    def _make_param_control(self, parent, prm: Param, value: Any) -> wx.Window:
        if prm.kind == "float":
            c = _spin_float(parent, float(value), prm.min if prm.min is not None else -1e6,
                            prm.max if prm.max is not None else 1e6,
                            1.0 if prm.unit == "deg" else 0.5, 3 if prm.name == "angle" else 2)
            c.Bind(wx.EVT_SPINCTRLDOUBLE, self.schedule)
            c.Bind(wx.EVT_TEXT, self.schedule)
        elif prm.kind == "int":
            c = wx.SpinCtrl(parent, min=int(prm.min or 0), max=int(prm.max or 100000), initial=int(value),
                            size=(110, -1))
            c.Bind(wx.EVT_SPINCTRL, self.schedule)
            c.Bind(wx.EVT_TEXT, self.schedule)
        elif prm.kind == "bool":
            c = wx.CheckBox(parent)
            c.SetValue(bool(value))
            c.Bind(wx.EVT_CHECKBOX, self.schedule)
        elif prm.kind == "choice":
            c = wx.Choice(parent, choices=[CHOICE_LABELS.get(ch, ch) for ch in prm.choices])
            c.SetSelection(prm.choices.index(value))
            c.Bind(wx.EVT_CHOICE, self.schedule)
        else:
            raise ValueError(prm.kind)
        return c

    def _rebuild_params(self):
        parent = self.param_box.GetStaticBox()
        self.param_grid.Clear(delete_windows=True)
        self.param_controls = {}
        for prm in REGISTRY[self.pattern_key].params:
            label = prm.label + (f" ({prm.unit})" if prm.unit else "")
            self.param_grid.Add(wx.StaticText(parent, label=label), 0, wx.ALIGN_CENTER_VERTICAL)
            ctrl = self._make_param_control(parent, prm, self.params[self.pattern_key][prm.name])
            self.param_controls[prm.name] = ctrl
            self.param_grid.Add(ctrl)
        self.param_box.GetStaticBox().GetParent().Layout()
        if hasattr(self, "left"):
            self.left.FitInside()

    # ---- state <-> controls ---------------------------------------------

    def current_params(self) -> Dict[str, Any]:
        out = {}
        for prm in REGISTRY[self.pattern_key].params:
            c = self.param_controls[prm.name]
            if prm.kind == "float":
                out[prm.name] = float(c.GetValue())
            elif prm.kind == "int":
                out[prm.name] = int(c.GetValue())
            elif prm.kind == "bool":
                out[prm.name] = bool(c.GetValue())
            else:
                out[prm.name] = prm.choices[max(c.GetSelection(), 0)]
        return out

    def set_pattern(self, key: str):
        if self.param_controls:
            self.params[self.pattern_key] = self.current_params()
        self.pattern_key = key
        self.pattern_choice.SetSelection(list(REGISTRY).index(key))
        self._rebuild_params()
        self.schedule()

    def set_modes(self, anchor: Optional[str] = None, rot: Optional[str] = None, side: Optional[str] = None):
        if anchor is not None:
            self.anchor_choice.SetSelection(ANCHOR_MODES.index(anchor))
        if rot is not None:
            self.rot_choice.SetSelection(ROT_MODES.index(rot))
        if side is not None:
            self.side_choice.SetSelection(SIDE_MODES.index(side))
        self.schedule()

    def _load_options(self, o: Dict[str, Any]):
        d = Options("grid", {})
        self.anchor_choice.SetSelection(ANCHOR_MODES.index(o.get("anchor_mode", d.anchor_mode)))
        self.manual_x.SetValue(o.get("anchor_xy", d.anchor_xy)[0])
        self.manual_y.SetValue(o.get("anchor_xy", d.anchor_xy)[1])
        self.rotation_ctrl.SetValue(o.get("rotation_deg", d.rotation_deg))
        self.mirror_cb.SetValue(o.get("mirror_x", d.mirror_x))
        self.reverse_cb.SetValue(o.get("reverse", d.reverse))
        self.zigzag_cb.SetValue(o.get("zigzag", d.zigzag))
        for ctrls, key in ((self.field_vis_choices, "field_vis"), (self.field_layer_choices, "field_layer"),
                           (self.field_pos_choices, "field_pos")):
            for c, v in zip(ctrls, o.get(key, getattr(d, key))):
                c.SetStringSelection(v)
        self.offset_ctrl.SetValue(o.get("index_offset", d.index_offset))
        self.min_spacing_ctrl.SetValue(o.get("min_spacing", d.min_spacing))
        self.rot_choice.SetSelection(ROT_MODES.index(o.get("rot_mode", d.rot_mode)))
        self.rot_fixed_ctrl.SetValue(o.get("rot_fixed", d.rot_fixed))
        self.rot_offset_ctrl.SetValue(o.get("rot_offset", d.rot_offset))
        self.side_choice.SetSelection(SIDE_MODES.index(o.get("side_mode", d.side_mode)))
        self.side_back_cb.SetValue(o.get("side_start_back", d.side_start_back))
        self.lines_cb.SetValue(o.get("draw_lines", d.draw_lines))
        self.lines_layer.SetStringSelection(o.get("lines_layer", d.lines_layer))
        self.lines_width.SetValue(o.get("lines_width", d.lines_width))

    def current_options(self) -> Tuple[Options, List[str]]:
        notes: List[str] = []
        anchor = ANCHOR_MODES[max(self.anchor_choice.GetSelection(), 0)]
        manual = (float(self.manual_x.GetValue()), float(self.manual_y.GetValue()))
        anchor_xy = manual
        if anchor == "marker":
            markers = self.selection.markers if self.selection else []
            i = self.marker_choice.GetSelection()
            if markers and 0 <= i < len(markers):
                anchor_xy = markers[i][1:]
            else:
                anchor = "centroid"
                notes.append("no marker selected: using centroid")
        elif anchor in ("drill_origin", "grid_origin"):
            try:
                anchor_xy = self.adapter.origin("drill" if anchor == "drill_origin" else "grid")
            except Exception as e:  # board went away
                notes.append(f"origin unavailable: {e}")
        opts = Options(
            pattern=self.pattern_key,
            params=self.current_params(),
            rotation_deg=float(self.rotation_ctrl.GetValue()),
            mirror_x=self.mirror_cb.GetValue(),
            reverse=self.reverse_cb.GetValue(),
            zigzag=self.zigzag_cb.GetValue(),
            field_vis=tuple(c.GetStringSelection() or FIELD_VIS[0] for c in self.field_vis_choices),
            field_layer=tuple(c.GetStringSelection() or FIELD_LAYERS[0] for c in self.field_layer_choices),
            field_pos=tuple(c.GetStringSelection() or FIELD_POS[0] for c in self.field_pos_choices),
            index_offset=int(self.offset_ctrl.GetValue()),
            anchor_mode=anchor,
            anchor_xy=anchor_xy,
            rot_mode=ROT_MODES[max(self.rot_choice.GetSelection(), 0)],
            rot_fixed=float(self.rot_fixed_ctrl.GetValue()),
            rot_offset=float(self.rot_offset_ctrl.GetValue()),
            side_mode=SIDE_MODES[max(self.side_choice.GetSelection(), 0)],
            side_start_back=self.side_back_cb.GetValue(),
            draw_lines=self.lines_cb.GetValue(),
            lines_layer=self.lines_layer.GetStringSelection() or LINE_LAYERS[0],
            lines_width=float(self.lines_width.GetValue()),
            min_spacing=float(self.min_spacing_ctrl.GetValue()),
        )
        return opts, notes

    def _update_enabled(self):
        anchor = ANCHOR_MODES[max(self.anchor_choice.GetSelection(), 0)]
        self.marker_choice.Enable(anchor == "marker")
        self.manual_x.Enable(anchor == "manual")
        self.manual_y.Enable(anchor == "manual")
        rot = ROT_MODES[max(self.rot_choice.GetSelection(), 0)]
        self.rot_fixed_ctrl.Enable(rot == "fixed")
        self.rot_offset_ctrl.Enable(rot != "keep")
        side = SIDE_MODES[max(self.side_choice.GetSelection(), 0)]
        self.side_back_cb.Enable(side in ("alternate", "split"))
        self.lines_layer.Enable(self.lines_cb.GetValue())
        self.lines_width.Enable(self.lines_cb.GetValue())
        self.zigzag_cb.Enable(REGISTRY[self.pattern_key].rows)
        # Auto-fit chooses the globe's line counts itself.
        dist = self.param_controls.get("distribution")
        if self.pattern_key == "globe" and dist is not None:
            prm = next(q for q in REGISTRY["globe"].params if q.name == "distribution")
            auto = prm.choices[max(dist.GetSelection(), 0)] == "crossings_auto"
            for name in ("lat_lines", "lon_lines"):
                self.param_controls[name].Enable(not auto)

    # ---- actions --------------------------------------------------------

    def schedule(self, _evt=None):
        if self._pending is not None and self._pending.IsRunning():
            self._pending.Restart(100)
        else:
            self._pending = wx.CallLater(100, self.recompute)

    def refresh_selection(self):
        prefix = self.prefix_ctrl.GetValue().strip() or None
        try:
            self.selection = self.adapter.read_selection(prefix)
        except Exception as e:
            self.selection = None
            self.status.SetLabel(f"Could not read selection: {e}")
            return
        self.prefix_ctrl.ChangeValue(self.selection.prefix)
        prev = self.marker_choice.GetStringSelection()
        self.marker_choice.Set([m[0] for m in self.selection.markers])
        if self.selection.markers:
            idx = self.marker_choice.FindString(prev)
            self.marker_choice.SetSelection(idx if idx != wx.NOT_FOUND else 0)
        self.recompute()

    def recompute(self):
        self._update_enabled()
        if self.selection is None:
            self.plan = None
            self.preview.Refresh()
            return
        opts, notes = self.current_options()
        try:
            self.plan = plan_placements(self.selection.targets, opts)
        except Exception as e:
            self.plan = None
            notes.append(f"error: {e}")
        parts = [f"{len(self.selection.targets)} to place"]
        if not self.selection.targets:
            if self.selection.prefixes:
                found = ", ".join(f"{k or '?'}×{v}" for k, v in self.selection.prefixes.most_common())
                parts.append(f"no {self.selection.prefix} footprints in the selection (found: {found})")
            else:
                parts.append("select the footprints to place in the PCB editor, then Refresh")
        if self.selection.locked:
            parts.append(f"{len(self.selection.locked)} locked skipped ({', '.join(self.selection.locked[:5])})")
        if opts.anchor_mode == "marker" and self.selection.markers:
            parts.append(f"marker: {self.marker_choice.GetStringSelection()}")
        if self.plan:
            parts.extend(self.plan.warnings)
        if self.plan and self.plan.overlaps:
            parts.append(f"{len(self.plan.overlaps)} pairs too close")
        self.status.SetLabel(" · ".join(parts + notes))
        self.status.Wrap(420)
        self.left.Layout()
        self.preview.Refresh()

    def save_settings(self):
        if not self.settings_path:
            return
        self.params[self.pattern_key] = self.current_params()
        opts, _ = self.current_options()
        options = {
            k: getattr(opts, k)
            for k in ("rotation_deg", "mirror_x", "reverse", "index_offset", "rot_mode", "rot_fixed",
                      "rot_offset", "side_mode", "side_start_back", "min_spacing", "draw_lines", "lines_layer",
                      "lines_width", "zigzag", "field_vis", "field_layer", "field_pos")
        }
        options["anchor_mode"] = ANCHOR_MODES[max(self.anchor_choice.GetSelection(), 0)]
        options["anchor_xy"] = [float(self.manual_x.GetValue()), float(self.manual_y.GetValue())]
        try:
            settings.save(self.settings_path, {"pattern": self.pattern_key, "params": self.params, "options": options})
        except OSError:
            pass

    def on_apply(self, _evt):
        self.recompute()
        if not self.plan or not self.plan.placements:
            self.status.SetLabel("Nothing to place: select footprints in the PCB editor and Refresh.")
            return
        self.save_settings()
        try:
            opts, _ = self.current_options()
            lines = (reference_polylines(self.plan), opts.lines_layer, opts.lines_width) if opts.draw_lines else None
            warnings = self.adapter.apply(self.plan, REGISTRY[self.pattern_key].label, lines=lines,
                                          fields=(opts.field_vis, opts.field_layer, opts.field_pos))
        except Exception as e:
            wx.MessageBox(f"Placement failed; the board was not changed.\n\n{e}\n\n{traceback.format_exc()}",
                          "LED Pattern Placer", wx.OK | wx.ICON_ERROR, self)
            return
        self.refresh_selection()
        if warnings:
            self.status.SetLabel(self.status.GetLabel() + " · " + " · ".join(warnings))
            self.status.Wrap(420)

    def on_close(self, evt):
        if self._pending is not None:
            self._pending.Stop()
        self.save_settings()
        evt.Skip()
