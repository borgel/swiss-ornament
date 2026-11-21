# LED Pattern Placer — Design

Date: 2026-11-21
Status: draft, awaiting approval

## Intent

The transparent-ornament PCB will carry many LEDs whose arrangement *is* the
artwork. Hand-placing dozens of LEDs along a spiral or a globe's lat/long lines
is tedious and imprecise. We want a KiCad tool that takes a selected group of
footprints, orders them by designator, and places them along a chosen
geometric pattern, with a live preview and adjustable settings, so patterns can
be iterated on quickly.

Because the ornament is flat and clear, "3D" patterns (globe, optionally torus)
should be flat placements that *look* three-dimensional — orthographic
projections where lines bunch up toward the silhouette edges.

## Goals

- Place N selected footprints along a pattern, in natural designator order
  (D1, D2, …, D10 — not D1, D10, D2).
- Patterns (v1):
  - **Grid** — rows × cols (auto from N or user-set), pitch X/Y, optional
    hex/staggered offset, serpentine vs. raster ordering.
  - **Circle / ring** — N points on a circle (radius, start angle, direction).
    Also "flat torus": multiple concentric rings with configurable count of
    rings and per-ring distribution.
  - **Archimedean spiral** — r = a + bθ; parameters: start radius, end radius
    (or pitch per turn), turns; points spaced **evenly by arc length**, not by
    angle.
  - **Fibonacci / phyllotaxis (sunflower)** — rₙ = c·√n, θₙ = n·137.508°;
    parameter: outer radius (c derived from N) or spacing c, golden-angle
    override.
  - **Golden (logarithmic) spiral** — r = a·φ^(2θ/π), even arc-length spacing,
    turns / outer radius.
  - **Globe** — orthographic projection of a sphere: L latitude lines and M
    longitude lines, tilt (rotation about X) and spin (rotation about vertical
    axis). LEDs are distributed along the visible portions of those lines. Only
    the front hemisphere is used (back-face points are culled). Distribution
    mode: spread N evenly by projected arc length across all visible lines, so
    density looks uniform on the board.
  - **3D torus (optional look)** — orthographic projection of a torus (major
    radius R, minor radius r, tilt), distributed along its rings/meridians or
    as an even surface sampling; front-facing points only.
- Each pattern produces exactly N points (N = number of selected footprints).
  If a pattern's own structure implies a different count (e.g. a grid of
  rows×cols > N), it fills in order and leaves the remainder empty; if
  structure < N, the UI warns and the extra footprints are left untouched.
- **Anchor options** (where the pattern's center/origin goes on the board):
  1. A **marker item**: any selected item that is *not* one of the placed
     footprints — e.g. a small circle drawn on a User layer, or a fiducial /
     mounting-hole footprint. Its center is the anchor. The user drops a point
     in the middle, selects it together with the LEDs, and runs the tool.
  2. **First footprint stays put**: the lowest designator keeps its position
     and the pattern's first point is aligned to it.
  3. **Selection centroid**: centroid of the selected footprints' current
     positions.
  4. **Drill/place (aux) origin** or **grid origin** of the board.
  5. **Manual X/Y** in mm (board coordinates).
- Global transform options for every pattern: overall rotation, mirror X,
  reverse order, and starting index offset (rotate which LED is "first").
- **Rotation options** for the footprints:
  - Keep current rotation
  - Fixed angle (all the same)
  - Radial: face outward from the anchor (+ offset angle)
  - Radial inward
  - Tangent: follow the path direction (+ offset angle)
  - Plus a global offset angle applied after any mode, to account for the
    LED footprint's native orientation.
- **Live preview** in the dialog: points drawn with designator labels
  (toggleable), the path/lines faintly drawn, anchor marked, scale in mm,
  overlap warning (points closer than a user-set minimum spacing, default
  derived from footprint courtyard size or a numeric value) highlighted in red.
- **Apply** moves the footprints in a single KiCad commit, so one Ctrl+Z undoes
  the whole placement.
- Dialog is **non-modal**: user can change the selection on the board and hit
  "Refresh from selection" without restarting the tool.
- Settings persist between runs (last pattern + its parameters).

## Non-goals

- Routing, net assignment, or any change other than footprint position,
  orientation, and side (front/back).
- Editing schematics or annotations.
- Arbitrary user-supplied curves (SVG import etc.) — possible later.
- Supporting KiCad < 9 (the IPC API didn't exist).

## Anti-goals

- Must not silently move footprints the user didn't select.
- Must not leave the board half-updated: either all moves land in one commit or
  none do.
- Must not require the user to hand-edit config or run a terminal for the normal
  path (plugin button in PCB editor).

## Constraints / environment (verified)

- KiCad **≥ 10.0.6** required (user upgrading from 10.0.4; `Board.flip_items` landed in 10.0.6) on macOS; IPC API server **enabled**
  (`~/Library/Preferences/kicad/10.0/kicad_common.json`), interpreter = KiCad's
  bundled Python 3.9.13.
- Bundled Python has **wxPython 4.2.2** and **Tk 8.6**. System Python 3.14 has
  Tk 9.0. `kicad-python` (`kipy`) is not installed system-wide; KiCad creates a
  per-plugin venv from `requirements.txt`.
- Code must remain compatible with Python 3.9 (no `match`, no `X | Y` types at
  runtime).
- The project board currently has zero footprints (KiCad 5 format); testing
  needs a scratch board with some LED footprints.

## Approaches considered

- **A. IPC-API plugin with wxPython dialog** — *chosen.* Toolbar button in PCB
  editor, native look, no separate launch.
  Risk: wx must be importable inside KiCad's per-plugin venv.
- **B. Standalone Tk app connecting over the API socket** — *fallback.* Easiest
  to debug; must be launched manually.
- **C. Local web UI** — rejected: two moving parts and a browser tab for a
  placement dialog.

Decision (user): A, with fallback to B. The pattern math lives in a pure-Python
module with no KiCad/GUI imports so both front ends share it and it is
unit-testable.

## Architecture

```
tools/led-pattern-placer/
  plugin.json              KiCad IPC plugin manifest (pcb scope, toolbar button)
  requirements.txt         kicad-python
  icon.png / icon-dark.png
  placer/
    patterns.py            pure math: pattern registry, params schema, generate(N, params) -> [Point(x, y, tangent_deg)]
    transforms.py          anchor, rotation, mirror, reverse, index offset, footprint-rotation modes
    ordering.py            natural designator sort
    board.py               kipy adapter: read selection, classify targets vs marker, anchors, apply in one commit
    ui_wx.py               wx dialog (params form generated from schema + preview canvas)
    ui_tk.py               Tk fallback with the same structure
    settings.py            JSON persistence of last-used params
  run.py                   entry: try wx, else Tk; also runnable standalone from terminal
  tests/                   pytest for patterns/transforms/ordering (no KiCad needed)
```

- **Pattern registry**: each pattern declares its parameter schema (name, type,
  default, min/max, unit, label) and a `generate(n, params)` returning points in
  mm relative to the pattern origin, in path order, each with a path tangent
  angle. The UI builds its form from the schema, so adding a pattern = adding
  one function + schema.
- **Coordinate convention**: math in mm, +Y up; the board adapter converts to
  KiCad's nm with +Y down. Rotations reported in degrees CCW as seen on the
  board, matching KiCad's displayed orientation.
- **Even arc-length spacing** for curves: densely sample the curve, build a
  cumulative-length table, then interpolate N positions.
- **Globe distribution**: build polylines for each latitude/longitude line,
  rotate in 3D (tilt/spin), drop z, clip to front-facing segments (z ≥ 0),
  then distribute N points across the concatenated visible polylines by
  projected length. Path order = latitude lines top→bottom, then longitude
  lines left→right (configurable: "lat first" / "long first").
- **Apply** uses `board.begin_commit()` / `board.push_commit()` with
  `update_items` for all moved footprints.

## Installation

Plugin source lives in this repo at `tools/led-pattern-placer/`; it is
installed by symlinking into `~/Documents/KiCad/10.0/plugins/` (a small
`install.sh` does this). KiCad builds the venv on first load.

## Decisions from builder check (author's calls unless noted)

- **Which footprints get placed vs. which is the marker**: the dialog has a
  "Place footprints with prefix" field (default: the most common reference
  prefix in the selection, e.g. `D`). Selected footprints matching it are
  placed; everything else selected (graphic shapes or other footprints) is an
  anchor candidate. If there is more than one candidate, a dropdown chooses one.
  The dialog lists the counts ("24 to place, marker: H1") before Apply.
- **Tk fallback**: the plan starts with a spike that confirms wx imports and a
  non-modal dialog works inside the plugin venv. `ui_tk.py` only gets built
  if that spike fails. Either way `run.py` can be launched from a terminal
  (standalone mode, approach B) using KiCad's bundled Python.
- **3D torus**: in v1, as the last pattern milestone. It's distributed along
  rings and meridians only (same machinery as the globe); even surface
  sampling is deferred.
- **Radial rotation** always measures from the pattern's own center, whatever
  the anchor mode.
- **"First footprint stays put"** pins the lowest designator. Reverse and index
  offset are applied first, then the whole pattern is translated so that
  footprint's assigned point lands on its current position.
- **Anchor reference point**: every pattern's anchor is its geometric center:
  the grid's center, the circle/spiral center, the sphere/torus center (not
  the centroid of the visible points). The grid also gets an option to
  anchor at its top-left corner.
- **Back-side footprints** (user: "add an option for the user to select
  either"): a **Side** setting with these choices: *Keep each footprint's
  current side* (default), *Front*, *Back*, *Alternate* (path order: 1st front,
  2nd back, 3rd front, …), and *Split halves* (first ⌈N/2⌉ in path order on
  the front, the rest on the back). Alternate and Split halves each get a
  "start on back" toggle that swaps the sides. Side is assigned by **path
  order** (after reverse and index offset), not by designator, so the split
  follows the shape. The preview shows front and back points in different
  styles (filled vs. hollow). Any footprint not already on its target side is
  flipped in the same single commit. Rotation modes are
  computed so the LED looks right when the board is viewed from the front: for
  back-side parts, the angle given to KiCad compensates for KiCad's mirroring
  (the sign flips and the angle is reflected about the Y axis). Tests cover
  both sides.

## Open to the builder

- Exact widget layout of the dialog (form left, preview right is the default).
- Preview rendering details (colors, label font), as long as it is readable in
  light and dark OS themes.
- Precise default parameter values per pattern (sensible for ~20–100 LEDs at
  ~3–5 mm pitch).
- Whether the Tk fallback is triggered automatically on wx import failure
  (default: yes) or also by a flag (also yes: `--tk`).

## Addendum (2026-11-21): reference lines on the board

User request: "add a checkbox to render the reference lines connecting the LEDs on a
specified layer on the board". Approved design, with one change the user chose after a
live API probe:

- Dialog: **Draw reference lines on board** checkbox, **Layer** (User.1–User.9,
  User.Drawings, User.Comments, F/B.Silkscreen, F/B.Fab; default User.1), **Width**
  (default 0.1 mm).
- What is drawn = what the preview shows, at board position: globe/torus wireframe;
  ring → full circles; Archimedean/golden → the smooth spiral; grid and sunflower → the
  line through the LEDs in placement order. Polylines are simplified (Ramer–Douglas–
  Peucker, 0.02 mm tolerance) before becoming board segments.
- Lines are created in the same commit as the placement. **KiCad 10.0.8's API will not
  create a group over items created in the same open commit** (probed three ways), so a
  second commit groups them as "LED pattern guides" (user chose this over ungrouped lines
  tracked by ID). Undo right after Apply therefore takes two steps: ungroup, then
  placement + lines.
- Re-applying with lines on deletes the previous "LED pattern guides" group and its items
  inside the main commit. With the checkbox off, existing guide groups are left alone.
