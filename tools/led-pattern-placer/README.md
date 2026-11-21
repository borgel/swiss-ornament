# LED Pattern Placer (KiCad 10 plugin)

Places a selected group of footprints, in designator order (D1, D2, … D10), along a
geometric pattern: grid, rings, Archimedean / golden spiral, Fibonacci sunflower,
globe (lat/long lines in orthographic projection), or a 3D-looking torus. A live
preview shows the result before anything on the board changes; **Apply** moves
everything in one undo step.

Requires **KiCad ≥ 10.0.6** (for flipping parts between sides) with the API server
enabled (Preferences → Plugins → Enable KiCad API).

## Install

```sh
./install.sh
```

This links the folder into `~/Documents/KiCad/10.0/plugins/`. Restart the PCB editor or
use Preferences → Plugins → Reload; a dot-spiral button appears in the PCB editor's
toolbar. KiCad builds the plugin's Python environment (with `kicad-python`) on first use.

## Use

1. Select the LEDs to place. Optionally also select a **marker**: draw a small circle
   (e.g. on `User.1`) where the pattern's center should go, or select a mounting hole.
2. Click the toolbar button. The dialog stays open while you work in KiCad; after
   changing the selection press **Refresh from selection**.
3. Pick a pattern, tweak settings, watch the preview, then **Apply to board**.
   Ctrl+Z in KiCad undoes the whole placement.

**Which parts move:** footprints whose designator prefix matches *Place prefix*
(defaults to the most common prefix in the selection, e.g. `D`). Everything else
selected is offered as a marker. Locked footprints are skipped and listed.

### Anchor (where the pattern's center goes)

| Mode | Center at |
|---|---|
| Selected marker item | the marker's center (footprint: its origin) |
| First footprint stays put | lowest designator keeps its position; pattern follows |
| Centroid of selection | average position of the parts being placed |
| Drill/place origin, Grid origin | the board's origin of that kind |
| Manual X/Y | typed board coordinates (mm, KiCad's Y-down) |

Every pattern's center is its geometric center: the grid's middle (or its top-left
corner with *Anchor at top-left corner*), the circle/spiral center, the sphere/torus
center.

### Orientation and side

- **Rotation**: keep current, fixed angle, face outward / inward (from the pattern
  center), or follow the path. *Extra offset* is added afterwards to account for the
  footprint's native orientation.
- **Side**: keep, all front, all back, alternate front/back, or first half front /
  second half back (*Start on back* swaps). Assignment follows path order, not
  designators.

### Patterns

| Pattern | Notes |
|---|---|
| Grid | auto columns = ⌈√N⌉; serpentine or raster; optional hex stagger |
| Ring / concentric rings | the "flat torus"; equal spacing gives outer rings more LEDs |
| Archimedean spiral | evenly spaced by arc length |
| Fibonacci / sunflower | r = R·√((k+½)/N), golden-angle divergence |
| Golden spiral | logarithmic, grows ×φ per quarter turn |
| Globe | latitude/longitude lines projected orthographically; tilt and spin; optional back side |
| Torus (3D look) | tilted donut drawn with rings around the hole and around the tube; optional back side |

The preview marks parts closer than *Min spacing* in red.

## Development

```sh
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
$KPY -m venv --system-site-packages .venv
.venv/bin/pip install kicad-python==0.8.0 pytest
.venv/bin/pytest -q
```

- `placer/` core modules (`geometry`, `ordering`, `patterns`, `placement`, `settings`)
  are pure Python 3.9 with no KiCad or wx imports. `board.py` is the only kipy code;
  `ui_wx.py` is the dialog.
- `dev/make_test_board.py OUT.kicad_pcb [N]` writes a scratch board with D1..DN, R1 and
  a marker circle. `dev/preview_gallery.py OUT_DIR [N]` renders every pattern's preview
  to PNG.
- Adding a pattern: write `generate(n, params) -> List[PathPoint]` in `patterns.py` and
  decorate it with `@register(key, label, Param(...), ...)`. The dialog builds its form
  from the `Param`s.

## Known limits

- 3D torus hides back-facing surface only; it doesn't compute occlusion by the near
  side of the tube.
- Path order for the globe is latitudes top→bottom then meridians left→right (or the
  reverse); LEDs sit along visible line segments, so where lines cross two LEDs can
  land close together (shown in red).

## Implementation notes

(Filled in from the KiCad API checks.)
