# JLCPCB Export (KiCad 10 plugin)

One click in the PCB editor writes the three files JLCPCB's order pages take, already in
their upload formats:

| File | Upload to |
|---|---|
| `<board>-gerbers.zip` | PCB order page (Gerbers + separate PTH/NPTH Excellon drill files) |
| `<board>-bom.csv` | Assembly → BOM |
| `<board>-cpl.csv` | Assembly → CPL (pick and place) |

Requires **KiCad ≥ 10.0** with the API server enabled (Preferences → Plugins → Enable
KiCad API). Gerbers, drill and DRC are made with `kicad-cli`, which ships with KiCad.

## Install

```sh
./install.sh
```

Restart the PCB editor or use Preferences → Plugins → Reload; a chip-with-arrow button
appears in the toolbar.

## Use

Click the button, check the settings (they are remembered), press **Export**. The board
is **saved first**: the BOM/CPL are read from the open board and the Gerbers from the
file, and saving keeps them the same board. All three files are built in a temporary
folder and only replace the old ones if every step worked.

The summary lists what was written, every rotation correction, where each through-hole
part was placed, warnings (parts without an LCSC number, DRC errors, inconsistent
exclude flags) and every part left out with the reason. **Check the listed rotations in
JLCPCB's placement preview before ordering.**

## What goes into the BOM and CPL

Both files always contain the same parts. A footprint is left out of both if it is
unannotated, DNP, has "Exclude from BOM" or "Exclude from position files" (either one;
you get a warning if only one is set), has no pads, or is through-hole while
"Include through-hole parts" is off. Parts without an LCSC number stay in (JLCPCB will
ask about them) unless "Leave out parts without an LCSC number" is on.

**BOM** — `Comment,Designator,Footprint,JLCPCB Part #`, grouped by value + footprint +
LCSC number, designators in natural order (`D2` before `D10`). Values are made ASCII
(`µ`→`u`, `Ω`→`ohm`). Chip passives get their size code as footprint (`R_0603_…` →
`0603`). The LCSC number comes from the field named in the dialog (default `LCSC`), or
the first non-empty of `LCSC Part #`, `LCSC Part`, `LCSC PN`, `LCSC P/N`,
`LCSC Part No.`, `LCSC Part Number`, `JLCPCB Part #`, `JLCPCB Part`, `JLC`.

### LCSC suggestions for resistors and capacitors

For a chip resistor or MLCC with no LCSC number, the exporter suggests one. A part
qualifies when its reference is `R…` or `C…` and its footprint has a size code
(`R_0603_…`, `C_0402_…`).

The suggestion has the same size code and the same value within 0.5 %. The value can be
written plainly or in RKM form: `10k`, `4k7`, `1R5`, `100n`, `0.1uF`, `4u7`. A bare
number on a capacitor gets no suggestion, because the unit is ambiguous.

Extra words in the value become requirements:
- a voltage (`100n 50V`) means at least that voltage;
- a dielectric (`X7R`, `C0G`/`NP0`) means that dielectric;
- a tolerance (`10k 1%`) means at least that tight.

Among the matches, a part in stock wins, then a Basic part over a Preferred one, then
the part with the most stock.

Suggestions go into the BOM unless "Put suggested numbers in the BOM" is off. Either
way they are listed after export, with the part's specs, for you to check. To keep a
choice permanently, copy the number into the symbol's `LCSC` field. The plugin can't
write to the schematic.

The parts list is the community
[Basic + Preferred CSV](https://github.com/CDFER/jlcpcb-parts-database) (MIT, about
1.3 MB, rebuilt daily from [jlcparts](https://github.com/yaqwsx/jlcparts)). It is
downloaded on first use into the plugin settings folder and refreshed when older than
a week. If a refresh fails, the old copy is used; with no copy at all, the export runs
without suggestions.

Larger sources that could be added later:

- **In-stock SQLite** from the same project: about 1 GB, every part with 5 or more in
  stock, with a full-text index. It adds Extended parts (setup fee per part type) and
  other part kinds such as LEDs, diodes and ICs. It would be a cache-on-first-use
  download.
- **Full jlcparts dump**: about 10 GB, a multi-volume zip that most zip tools can't
  open. It is not practical for a plugin.

**CPL** — `Designator,Mid X,Mid Y,Layer,Rotation` in mm, Y up (KiCad's Y is negated),
layer `top`/`bottom`, same origin as the Gerbers.

### Placement point (through-hole fix)

KiCad's through-hole footprints put their origin on pin 1, so a plain position file puts
the part off-center. Per part type the dialog picks one of:

- **Footprint origin**: default for SMD parts (KiCad SMD footprints are centered);
- **Center of courtyard**: default for through-hole parts, falls back to the pads;
- **Center of pads**: the soldered pads' bounding box (NPTH holes ignored).

Centers are measured in the footprint's own frame, so rotated parts are handled. A
battery holder with its pins at one end is the reason the courtyard is the THT default.

Per part, a footprint field `JLC Origin` = `origin` / `pads` / `courtyard` overrides
it (Fabrication-Toolkit's `FT Origin` = `Anchor` / `Center` is read too).

### Rotation

The JLCPCB rotation is `angle + correction` on top and `180 − (angle + correction)` on
the bottom (the correction belongs to the part, so it mirrors with it). The correction is:

- a footprint field `JLC Rotation Offset` (also `FT Rotation Offset`,
  `Rotation Offset`, `RotOffset`) in degrees, which replaces any table value
  (`0` switches a table fix off for that part); otherwise
- with "Apply known rotation fixes" on, the built-in table
  (`jlcexport/rotations.csv`, from Fabrication-Toolkit, see `NOTICE`): footprint name
  regex → degrees, longest matching pattern wins.

JLCPCB's part models differ per manufacturer part, and public tables disagree on a few
packages (e.g. SOT-23), which is why every correction is listed after export.

## Gerber and drill settings

Defaults follow JLCPCB's KiCad guide: layers F/B.Cu, inner copper, F/B.Paste,
F/B.Silkscreen, F/B.Mask, Edge.Cuts; Protel extensions, X2 and netlist attributes on;
4.6 mm precision; zones refilled before plotting; soldermask subtracted from silkscreen;
reference designators and values plotted. Drill: Excellon, mm, decimal, oval holes in
alternate (G85) mode, separate PTH and NPTH files, absolute origin. The zip holds only
Gerbers and drill files (no job file or maps). Every option is in the dialog.

## Development

```sh
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
$KPY -m venv --system-site-packages .venv
.venv/bin/pip install kicad-python==0.8.0 pytest
.venv/bin/pytest -q
```

- `jlcexport/parts.py`, `cpl.py`, `rotations.py`, `bom.py`, `fab.py`, `settings.py`,
  `lcsc.py`, `catalog.py`, `pipeline.py` are pure Python 3.9 (no kipy/wx).
  `catalog.py` does the download; its tests inject the fetch. `board.py` reads the board over IPC;
  `ui_wx.py` is the dialog. `kipy_compat.py` is a copy of the LED placer's shim for
  KiCad 10 footprint reference points.
- `tests/test_fab.py` includes an end-to-end run of the real `kicad-cli` on
  `tests/fixtures/mini.kicad_pcb` (made by `dev/make_fixture.py`); it is skipped when
  `kicad-cli` is not installed.
- `dev/make_icons.py` redraws the toolbar icons.
