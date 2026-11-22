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
| Centroid of selection | keeps the parts' average position where it is (re-applying never drifts) |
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
| Grid | auto columns = ⌈√N⌉; raster, or snaking with *Zigzag rows*; optional hex stagger |
| Ring / concentric rings | the "flat torus"; equal spacing gives outer rings more LEDs |
| Archimedean spiral | evenly spaced by arc length |
| Fibonacci / sunflower | r = R·√((k+½)/N), golden-angle divergence |
| Golden spiral | logarithmic, grows ×φ per quarter turn |
| Globe | orthographic sphere with tilt and spin. **LEDs go**: *at crossings, auto-fit* (default: picks the smallest lat × long grid whose visible crossings cover your LED count, preferring square cells), *at crossings, my line counts* (extra LEDs stay put and are listed), or *along the lines*. Longitude count is all the way around (12 → 6 visible). Optional back side. The preview draws the wireframe. |
| Torus (3D look) | tilted donut drawn with rings around the hole and around the tube; optional back side |

The preview marks parts closer than *Min spacing* in red.

### Zigzag rows (chaining addressable LEDs)

For parts wired in a chain (DOUT → DIN), tick **Zigzag rows**: numbering snakes
row to row, and parts on rows that run backwards turn 180° so their data pins keep
facing along the chain. Available on Grid (rows), Concentric rings (alternate rings
run the other way), Globe at crossings (latitude rows, or meridian columns with
*Path order* lon-first; hidden rows don't count), and Globe along the lines / Torus
(alternate line segments run backwards). Spirals and the sunflower have no rows.

- *Fixed angle* and *Face outward/inward* add 180° on backward rows.
- *Follow path* already points along the travel direction.
- *Keep current* only snakes the order (it never changes orientation).
- *Reverse order* reverses the chain, so the turned rows swap too.

Settings saved by older versions with Grid's *Serpentine order* on open with
**Zigzag rows** ticked; with fixed or outward/inward rotation, that now also turns
every other row 180° (untick it for the old serpentine-without-turning layout).

### Fields on placed footprints

Per field (Reference, Value, Datasheet, Description, and **${REFERENCE} text**, the
free text copies of the designator many footprints carry, e.g. on Fab): *show/hide*
(fields only: KiCad 9.0.1+ text items are always visible, so move one to an unused
layer to get it out of the way), a layer, and
*Position → center* to put the text on the part's origin (e.g. a library footprint
that parks its designator several mm away).
"Silkscreen (side)" and "Fab (side)" become F.* or B.* to match each part's final
side. Applied together with the placement (same undo step); *leave* keeps whatever
the footprint has. (The footprint name shown on parts is normally the Value field.)

### Reference lines on the board

Tick **Draw reference lines on board** to draw what the preview shows (globe/torus
wireframe, ring circles, the smooth spiral, or the line through the LEDs for grid and
sunflower) on the chosen layer and width. The segments are grouped as **"LED pattern
guides"**; re-applying replaces that group, and with the box unticked it is left alone.

Right after an Apply with lines, undo takes **two** steps: the first ungroups the lines,
the second undoes the placement and lines together. (KiCad 10.0.8's API cannot create a
group over items made in the same, still-open commit.)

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

- Zigzag at steep globe tilts (≳45°): latitude rows project as rings and meridians as
  spokes; the snake follows x order, so it can jump across the ring/pole.
- KiCad 10 reference points inside footprints are kept and moved with the footprint
  (kipy 0.8.0 can't decode them; `placer/kipy_compat.py` carries them through). Other
  item types kipy can't decode are kept but not moved, and Apply warns about them.

- 3D torus hides back-facing surface only; it doesn't compute occlusion by the near
  side of the tube.
- Path order for the globe is latitudes top→bottom then meridians left→right (or the
  reverse); LEDs sit along visible line segments, so where lines cross two LEDs can
  land close together (shown in red).

## Troubleshooting

- **Button does nothing / "No module named kipy"**: KiCad builds the plugin's Python
  environment on first load but the `kicad-python` install can fail silently. Install it
  by hand:

  ```sh
  ~/Library/Caches/KiCad/10.0/python-environments/com.github.borgel.led-pattern-placer/bin/python \
      -m pip install -r requirements.txt
  ```
- Errors at startup are written to `~/led-pattern-placer.log`.
- Running from a terminal works too (`.venv/bin/python run.py`); it finds the PCB
  editor's API socket under `/tmp/kicad/` (the standalone PCB editor serves its own
  `api-<pid>.sock`).

## Implementation notes

Measured on KiCad 10.0.8 with `dev/api_checks.py` (scratch board):

- Plugin environments are created from KiCad's bundled Python 3.9.13 with
  `include-system-site-packages = true`, so the bundled wxPython 4.2.2 is importable.
- `Board.flip_items` and `update_items` work inside one `begin_commit`/`push_commit`, so a
  placement that also flips sides is still a single undo step. Flips are issued first,
  because flipping changes orientation, then the final position/orientation are set.
- For back-side footprints, the reported orientation equals the on-screen direction of
  the footprint's local +X (pad 1 → pad 2), exactly as on the front, so
  `kicad_orientation()` is the identity (normalized to (-180, 180]) for both sides.
- `update_items` drops the updated footprints from KiCad's selection, so `apply` re-selects
  them; otherwise the dialog's post-Apply refresh would find nothing to place.
- End-to-end check: 30 LEDs placed in a ring around a marker circle landed within 1 nm
  of plan, with matching orientations and alternating sides.
