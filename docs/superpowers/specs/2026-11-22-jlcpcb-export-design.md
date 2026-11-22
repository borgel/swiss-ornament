# JLCPCB Export plugin — design

Date: 2026-11-22. Status: approved in conversation ("looks good"), refined with research
into JLCPCB's current KiCad guides and two widely used exporters.

## Intent

One toolbar click in the KiCad 10 PCB editor produces everything JLCPCB's order pages
take, already in their upload formats, so nothing needs renaming or editing in a
spreadsheet:

- `<board>-gerbers.zip` — Gerbers + drill files for the PCB order page,
- `<board>-bom.csv` — BOM for the assembly page,
- `<board>-cpl.csv` — pick-and-place (CPL) for the assembly page.

Defaults are what JLCPCB asks for; every choice is exposed in a small dialog and
remembered. It lives next to the LED placer in this repo (`tools/jlcpcb-export/`) and is
built the same way (IPC API plugin, wx dialog, pure-Python core with pytest).

Why: the user orders boards with assembly from JLCPCB. KiCad's own outputs need hand
edits (column names, through-hole centroids, rotations), and mistakes there show up as
misplaced or rotated parts.

## Goals

- Files upload to JLCPCB without edits (correct names, columns, units, layer sets).
- Through-hole parts are placed at their body center, not at pin 1 (KiCad's THT
  footprint origin), with an escape hatch per part.
- Rotations follow JLCPCB's conventions (bottom side, known package offsets), with a
  per-part override, and every corrected part is listed so the user can check it in
  JLCPCB's placement preview.
- BOM and CPL always describe the same set of parts.
- Clear summary after export: what was written, what was left out and why, warnings.

## Non-goals

- LCSC part-number suggestions (evaluated separately; a possible follow-up).
- Panelization, V-score, stencils, IPC netlist, ordering/upload automation.
- Writing anything back into the design (the export never changes footprints; the only
  board side effect is the optional save).
- Assembly variants (KiCad 10 variants): the default variant is exported.
- The legacy SWIG `pcbnew` plugin API.

## Anti-goals

- Silently wrong placement data. Anything the plugin guesses (rotation table hits,
  parts without an LCSC number, inconsistent exclusion flags) is reported.
- Deleting user files. Gerbers are plotted into a temporary directory; only the three
  output files are written (overwritten) in the output folder.

## Approaches

1. **Chosen — kicad-cli for Gerbers/drill, own BOM/CPL from IPC data.** kipy 0.8 cannot
   plot. `kicad-cli` 10 can, on the saved board file. BOM/CPL are computed from the
   live board through the IPC API, which gives pad geometry for centering and footprint
   fields for LCSC numbers and overrides, and needs no schematic.
2. kicad-cli for everything, post-processing `pcb export pos`: KiCad's position file
   only has footprint origins, so THT centering would need a second data source anyway.
3. Legacy SWIG action plugin: deprecated path in KiCad 10; the repo standardises on IPC.

## JLCPCB requirements (researched 2026-11-22)

Sources: JLCPCB help "How to generate Gerber and drill files in KiCad 9" and "How To
Export BOM and Pick & Place Files From KiCad 10" (both updated 2026-11-10), "Bill of
materials for PCB assembly"; code of Bouni/kicad-jlcpcb-tools (MIT) and
bennymeg/Fabrication-Toolkit (Apache-2.0).

### Gerbers (kicad-cli pcb export gerbers)

- Layers: F.Cu, B.Cu, inner `In1.Cu … In(N-2).Cu` for N copper layers (from the board's
  copper layer count), F/B.Paste, F/B.Silkscreen, F/B.Mask, Edge.Cuts.
- Protel filename extensions on; extended X2 on; netlist attributes on (JLCPCB's
  current KiCad 9 guide ticks all three); 4.6 mm precision (`--precision 6`); refill
  zones before plotting (`--check-zones`); subtract soldermask from silkscreen on;
  plot reference designators and values on (kicad-cli plots only visible text); no
  border/title block; no drill marks.
- Every one of these is a dialog option; the defaults are the values above.

### Drill (kicad-cli pcb export drill)

Excellon, millimetres, decimal zeros, oval holes in alternate mode (G85), no mirror,
full header, **separate PTH and NPTH files** (JLCPCB: "PTH and NPTH in single file"
unticked), no map or report files.

### Origin

Gerbers, drill and CPL must share one origin. Default: absolute (page) origin, which is
JLCPCB's guide setting. Option: drill/place file origin, applied to all three
(`--use-drill-file-origin`, `--drill-origin plot`, CPL offset by `BOT_DRILL` origin).

### Zip

One flat `.zip` with only the Gerber files and the two `.drl` files (no `.gbrjob`, no
maps), "English filenames and no special characters": the board stem is reduced to
`[A-Za-z0-9._-]` for every output name.

### CPL

- Header exactly `Designator,Mid X,Mid Y,Layer,Rotation`. Values in mm without unit
  suffix. Layer `top` / `bottom` (what both reference exporters write and JLCPCB
  accepts).
- `Mid X = (x − origin_x)`, `Mid Y = −(y − origin_y)` in mm (KiCad's Y axis points down,
  Gerbers point up). Bottom-side X is not mirrored.
- Rotation: top `θ`; bottom `180 − θ` (θ = KiCad footprint orientation), then
  `+ correction` (same sign on both sides, as both reference exporters do), normalised
  to `[0, 360)`.
- Numbers: X/Y rounded to 4 decimals, rotation to 2, trailing zeros and `-0` removed
  (`90`, `12.5`, `-3.175`).
- Designator uppercased (JLCPCB uppercases everything); two parts whose designators
  collide case-insensitively are an error reported in the summary.

### Placement point (the through-hole fix)

Per part, one of:
- `origin` — footprint anchor;
- `pads` — center of the bounding box of the soldered copper pads (PTH/SMD/edge pads;
  NPTH holes ignored), measured in the footprint's own frame (un-rotate by the
  footprint orientation, take the box, rotate the center back) so parts at any angle
  are centered correctly. Falls back to `origin` if the part has no soldered pads;
- `courtyard` — same, using the courtyard shapes' outline points; falls back to `pads`.

Defaults: SMD parts → `origin` (KiCad SMD footprints are centered); through-hole parts
→ `courtyard` (falls back to `pads`). Changed from `pads` during implementation: on the
real board the Keystone 2468 battery holder's pins sit at one end, so the pad center is
24 mm from the body center while the courtyard center is the body. A part counts as through-hole if its footprint type is "through hole", or if
its type is unspecified and it has any PTH pad. Both defaults are dialog options.
Per-part override field `JLC Origin` = `origin` | `pads` | `courtyard`;
Fabrication-Toolkit's `FT Origin` / `Origin` = `Anchor` | `Center` are read as
`origin` | `pads`.

### Rotation corrections

- Built-in table of footprint-name regex → degrees, taken from Fabrication-Toolkit's
  `transformations.csv` (Apache-2.0, attribution in `NOTICE`), de-duplicated, offsets
  dropped. Matched against the footprint's library item name (`SOT-353_SC-70-5`); the longest
  matching pattern wins (most specific). Option "Apply known rotation fixes", default on.
- Per-part field `JLC Rotation Offset` (also read: `FT Rotation Offset`,
  `Rotation Offset`, `RotOffset`) in degrees. When present it **replaces** the table
  value for that part (so `0` turns a table fix off).
- The summary lists every part whose rotation was corrected and by which rule, with a
  reminder to check them in JLCPCB's placement preview. The sources disagree on some
  packages (e.g. SOT-23: 180 vs −90), which is why this is reported, not hidden.

### BOM

- Header exactly `Comment,Designator,Footprint,JLCPCB Part #` (JLCPCB's KiCad 10 guide).
- One row per (Comment, Footprint, LCSC#) group. Designators natural-sorted
  (`D2` before `D10`) and joined with `,`. A row whose designator cell would exceed
  2000 bytes is split into several rows of the same part.
- Comment = footprint Value, made ASCII: `µ`/`μ` → `u`, `Ω` → `ohm`, other non-ASCII
  dropped.
- Footprint = library item name, shortened to the size code for chip passives
  (`R_0603_1608Metric` → `0603`; pattern `^(R|C|L|D|LED|F)_(\d{4})_`).
- LCSC number from the field named in settings (default `LCSC`); if that field is
  missing or empty, the first non-empty of: `LCSC Part #`, `LCSC Part`, `LCSC PN`,
  `LCSC P/N`, `LCSC Part No.`, `LCSC Part Number`, `JLCPCB Part #`, `JLCPCB Part`,
  `JLC`. (`MPN` is deliberately not an alias: it is a manufacturer number, not LCSC's.)
- CSV: UTF-8 (no byte-order mark), comma separated, CRLF line ends, quoted only when
  needed (Python `csv` defaults).

### Which parts are assembled (shared by BOM and CPL)

A footprint is left out of **both** files, and listed in the summary with the reason,
if any of:
- its reference is empty or unannotated (contains `?` or `**`);
- it is marked DNP;
- it has "Exclude from BOM" or "Exclude from position files" (if only one of the two is
  set, the summary warns that it was dropped from both so the files agree);
- it has no pads at all (logos, graphics);
- it is through-hole and "Include through-hole parts" is off (default on: JLCPCB
  assembles THT);
- it has no LCSC number and "Skip parts without an LCSC number" is on (default off).
Parts kept without an LCSC number are listed as a warning (JLCPCB will ask about them).
On the current board U1 (XIAO), H1 and H2 carry both exclude flags and are left out; BT3
(battery holder, through-hole) is kept and flagged for having no LCSC number.

## Run sequence

1. Read settings; connect (same socket discovery as the placer).
2. Always `board.save()` first (builder's call, not an option): BOM/CPL come from the
   live board and Gerbers from the file, so saving is what keeps them the same board.
3. Read footprints over IPC → BOM/CPL rows (pure code) → write the two CSVs.
4. Optionally run `kicad-cli pcb drc` (default on) and report the error count as a
   warning (JLCPCB asks for zero DRC errors; export still proceeds).
5. Plot Gerbers and drill into a temp dir with kicad-cli, zip the expected files, move
   the zip into the output folder.
   All three files are built in a temporary folder and moved into the output folder
   together only if every step succeeded (all or nothing, builder's call), so a fresh
   CPL never sits next to an old zip. Errors that stop the export: kicad-cli missing or
   failing, case-insensitive designator collisions, no assembled parts. Everything else
   is a warning.
6. Show the summary in the dialog (files written, parts per side, excluded parts and
   reasons, rotation fixes, warnings). Errors from kicad-cli are shown with its stderr.

`kicad-cli` location: dialog setting (blank = auto). Auto tries `KICAD_CLI` env var,
`PATH`, then the platform install paths (macOS
`/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`, Windows
`%ProgramFiles%\KiCad\10.0\bin\kicad-cli.exe`, Linux `/usr/bin/kicad-cli`), plus a path
derived from the running interpreter inside a KiCad bundle.

## Dialog

One window (not a wizard): output folder (default `jlcpcb`, relative to the board's
folder), LCSC field name; Assembly: include THT, skip parts without LCSC, SMD placement
point, THT placement point, apply known rotation fixes; Fabrication: origin, the Gerber
checkboxes, separate PTH/NPTH; Run: run DRC, kicad-cli path; buttons
**Export** and **Open folder**; a read-only summary pane. Settings persist like the
placer's (plugin settings path, JSON, validated on load).

## Constraints

- KiCad ≥ 10.0 with the API server on; kicad-python 0.8.0; Python 3.9 (KiCad's bundled
  interpreter) — no newer syntax.
- Core modules (parts selection, CPL, BOM, rotations, kicad-cli command building, zip
  selection, settings) are pure Python with no kipy/wx imports and are unit tested.
- kipy 0.8 cannot unwrap KiCad 10 footprint reference points: reuse the placer's
  `kipy_compat` shim (copied; each plugin is installed on its own).
- One end-to-end test plots a small fixture board with the real kicad-cli (skipped when
  kicad-cli is absent) and checks the zip's file list and extensions.

## Left to the builder

Module split and names, dialog layout details, the exact fixture board, how the
summary is formatted, how auto-discovery of kicad-cli is ordered after the env var.
