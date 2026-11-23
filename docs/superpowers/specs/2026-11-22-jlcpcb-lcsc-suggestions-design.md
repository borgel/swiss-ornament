# JLCPCB Export, phase 2: LCSC suggestions for generic parts

## Intent

Resistors and capacitors are the parts most often left without an LCSC number, and the
right number is mechanical to find: same value, same size code, a Basic part in stock.
The exporter suggests one for each generic part that has none, so the BOM uploads with
fewer parts for JLCPCB to ask about. The user stays in charge: every suggestion is
listed after export and can be turned off.

## Data source (decided)

The community Basic + Preferred list from CDFER/jlcpcb-parts-database (MIT), served at
`https://cdfer.github.io/jlcpcb-parts-database/jlcpcb-components-basic-preferred.csv`,
rebuilt daily from yaqwsx/jlcparts. About 1.3 MB and 1,600 parts, including about 290
chip resistors and 130 MLCCs in 0402/0603/0805/1206.

Bigger options, not used now, for later:

- **In-stock SQLite** from the same project (about 1 GB, every part with 5 or more in stock,
  with a full-text index). It adds Extended parts (setup fee per part type) and other
  part kinds. It is a cache-on-first-use download.
- **Full jlcparts dump** (about 10 GB, a multi-volume zip that most zip libraries can't
  read). It is not reasonable for a plugin.

## Behavior

- **Which parts get a suggestion.** A part qualifies when it has no LCSC number (configured
  field or an alias), its footprint is a chip passive with a size code (`R_0603_…`,
  `C_0402_…`), and its reference prefix matches (`R…`, `C…`).
- **Reading the part value.** The first token of the value is parsed, in plain or RKM
  form, with `µ`/`u` and an optional unit:
  - resistors: `10k`, `4k7`, `1R5`, `0`, `100`, `2.2M`, `10kΩ`, `10 kohm`;
  - capacitors: `100n`, `100nF`, `0.1u`, `4u7`, `10pF`. A bare number on a capacitor is
    ambiguous and gets no suggestion.
  - Later tokens may give a voltage (`16V`), a dielectric (`X7R`, `C0G` = `NP0`) or a
    tolerance (`1%`). Each one given is a requirement: a voltage at least that high, the
    same dielectric, and a tolerance at least that tight.
- **Choosing a candidate.** Candidates must have the same kind, the same package and a
  value within 0.5 %. Preference order: in stock, then Basic over Preferred, then the
  most stock.
- **Two settings,** both on by default:
  - "Suggest LCSC numbers for resistors and capacitors";
  - "Put suggested numbers in the BOM". When this is off, suggestions are only listed.
- **Applied before selection.** Suggestions are applied before part selection, so a part
  with a suggestion counts as having an LCSC number. That includes the "leave out parts
  without one" setting and the missing-LCSC warning.
- **Summary section.** "Suggested LCSC numbers (check these)", one line per part:
  `R5 10k 0603 -> C25804 Basic, 10kΩ ±1%` (for capacitors, with voltage and dielectric).
  Parts that qualified but found no match are listed with the reason. The list date is
  shown.
- **Cache.** The CSV is kept beside the plugin settings, with a small metadata file
  holding the ETag and the fetch time.
  - It is refreshed when older than 7 days, with a conditional GET; the request carries a
    generic User-Agent and no user data.
  - If the download fails, the stale copy is used, with a note saying so.
  - If there is no copy at all, export continues with a warning and makes no suggestions.
- **HTTPS.** KiCad's bundled Python on macOS has no CA store, so the download uses
  `certifi`, which KiCad ships (it is added to `requirements.txt` for the plugin venv),
  then the system default.

## Non-goals

- Writing numbers back to the schematic. The IPC API can't, and footprint fields written
  on the board are lost on "Update PCB from Schematic".
- Part kinds other than R and C. Diodes, LEDs and ICs need judgment the value field
  doesn't carry.
- Second-guessing parts that already have a number.

## Calls made (mine, without asking)

- Suggestions go into the BOM by default and are listed for review; JLCPCB's BOM page
  shows each matched part again before ordering.
- Basic beats tighter tolerance or higher voltage when the value doesn't ask for them.
- 7-day refresh.
