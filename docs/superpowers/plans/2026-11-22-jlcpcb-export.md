# JLCPCB Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A KiCad 10 IPC plugin that exports a JLCPCB-ready Gerber zip, BOM CSV and CPL CSV from the open board, with a settings dialog.

**Architecture:** Pure-Python core (`jlcexport/parts.py`, `cpl.py`, `rotations.py`, `bom.py`, `fab.py`, `settings.py`) works on a plain `Part` dataclass and is unit tested. `board.py` converts kipy footprints into `Part`s. `fab.py` drives `kicad-cli` for Gerbers/drill/DRC and assembles all three outputs in a temp dir, moving them together. `ui_wx.py` is the dialog; `run.py` the entry point (copied pattern from the LED placer).

**Tech Stack:** Python 3.9 (KiCad bundled), kicad-python 0.8.0, wxPython 4.2, kicad-cli 10, pytest.

**Spec:** `docs/superpowers/specs/2026-11-22-jlcpcb-export-design.md`

## Global Constraints

- Python 3.9 syntax only (`from __future__ import annotations`, `typing.List/Optional`).
- Core modules import neither `kipy` nor `wx`.
- All plugin code under `tools/jlcpcb-export/`; tests in `tools/jlcpcb-export/tests/`.
- Test command (from `tools/jlcpcb-export/`): `.venv/bin/pytest -q`. Venv: `$KPY -m venv --system-site-packages .venv && .venv/bin/pip install kicad-python==0.8.0 pytest` with `KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3`. `.venv` is git-ignored.
- Exact strings: CPL header `Designator,Mid X,Mid Y,Layer,Rotation`; BOM header `Comment,Designator,Footprint,JLCPCB Part #`; layers `top`/`bottom`.
- Plugin identifier `com.github.borgel.jlcpcb-export`.

## Review Focus

1. Bottom-side parts at non-90° angles: rotation `180 − θ` normalised, pad-center computed in the local frame.
2. Export failure halfway (kicad-cli error): no output file in the output folder is replaced.
3. Board name with spaces/non-ASCII: every output name ASCII-safe.
4. Footprints containing KiCad 10 reference points: board read must not crash (kipy_compat).
5. Parts with exactly one of the two exclude flags: dropped from both files with a warning.

---

### Task 1: Scaffold, `Part` model and assembled-part selection

**Files:**
- Create: `tools/jlcpcb-export/{plugin.json,install.sh,requirements.txt,.gitignore}`, `jlcexport/__init__.py`, `jlcexport/parts.py`, `tests/conftest.py`, `tests/test_parts.py`

**Interfaces — Produces:**
```python
@dataclass
class Part:
    ref: str; value: str; footprint: str          # footprint = lib item name, e.g. "SOT-353_SC-70-5"
    x: float; y: float; angle: float              # mm, KiCad board coords (Y down), degrees
    side: str                                     # "top" | "bottom"
    tht: bool
    pads: List[Tuple[float, float]]               # soldered-pad outline points, board mm
    courtyard: List[Tuple[float, float]]          # courtyard outline points, board mm
    fields: Dict[str, str]
    dnp: bool = False; no_bom: bool = False; no_pos: bool = False; has_pads: bool = True

@dataclass
class Selection:
    kept: List[Part]; excluded: List[Tuple[str, str]]; warnings: List[str]; errors: List[str]

LCSC_ALIASES: Tuple[str, ...]   # spec list, in order
def lcsc_of(part: Part, field_name: str) -> str
def select_assembled(parts, include_tht=True, skip_no_lcsc=False, lcsc_field="LCSC") -> Selection
```

- [ ] Step 1: tests in `test_parts.py`: excluded reasons for empty ref, `R?`, `REF**`, dnp, both flags, one flag (+ warning naming the ref), no pads, THT with include_tht False, missing LCSC with skip on; missing LCSC with skip off → kept + warning listing it; `lcsc_of` falls back to `LCSC Part #` when `LCSC` empty and ignores `MPN`; `D1` and `d1` → error mentioning both; empty kept → error "no parts to assemble".
- [ ] Step 2: run, expect ImportError failures.
- [ ] Step 3: implement; create plugin.json (copy placer's, action `export-jlcpcb`, name "JLCPCB Export", entrypoint run.py), install.sh (dest `jlcpcb-export`), requirements `kicad-python==0.8.0`, `.gitignore` with `.venv/` and `__pycache__/`; create the venv.
- [ ] Step 4: tests pass. Step 5: commit `feat(jlc): part model and assembled-part selection`.

### Task 2: CPL rows and rotation corrections

**Files:** Create `jlcexport/rotations.py`, `jlcexport/rotations.csv`, `tools/jlcpcb-export/NOTICE`, `jlcexport/cpl.py`, `tests/test_cpl.py`

**Interfaces — Consumes:** `Part`. **Produces:**
```python
def builtin_rules() -> List[Tuple[str, float]]            # (regex, degrees), de-duplicated, file order
def match_rotation(footprint: str, rules) -> Optional[Tuple[str, float]]
def fmt_num(v: float, decimals: int) -> str               # 90.0->"90", -0.0->"0", 12.50->"12.5"
def local_box_center(points, cx, cy, angle_deg) -> Optional[Tuple[float, float]]
def placement_point(part, smd_mode="origin", tht_mode="pads") -> Tuple[float, float, str]
def cpl_rotation(part, rules, apply_table=True) -> Tuple[float, Optional[str]]  # (deg, note)
@dataclass
class CplResult: rows: List[List[str]]; notes: List[str]
def cpl_rows(parts, origin=(0.0, 0.0), smd_mode="origin", tht_mode="pads", apply_table=True) -> CplResult
CPL_HEADER = ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]
```
rotations.csv: Fabrication-Toolkit `transformations.csv` rows (from the research hand-back), columns `regex,rotation`, duplicates removed, `^qfn-` row dropped (dup of QFN in lowercase). NOTICE credits Fabrication-Toolkit (Apache-2.0, Copyright 2022 Benny Megidish).

Rules: per-part override field `JLC Origin` (`origin|pads|courtyard`) or `FT Origin`/`Origin` (`Anchor`→origin, `Center`→pads, case-insensitive). `pads` with no pad points → origin; `courtyard` with none → pads. `local_box_center`: rotate points by −angle about (cx,cy), axis-aligned box, center, rotate back by +angle. KiCad angles are counter-clockwise on screen with Y down, so "rotate by a" on board coords is `x' = cx + dx·cos a + dy·sin a`, `y' = cy − dx·sin a + dy·cos a`. Rotation: base `θ` top, `180 − θ` bottom; correction = override field (`JLC Rotation Offset`, `FT Rotation Offset`, `Rotation Offset`, `RotOffset`, first parseable) else table hit if apply_table else 0; result `% 360`. Note text `"{ref}: +{c}° ({source})"` for non-zero corrections. Row: `[ref.upper(), fmt(x−ox,4), fmt(−(y−oy),4), side, fmt(rot,2)]`.

- [ ] Step 1: tests: fmt_num cases; `SOT-353_SC-70-5` matches 180, `R_0603_1608Metric` no match; top part θ=90 → "90"; bottom θ=30 → "150"; bottom θ=−90 + SOT-23 table → "90" ((270+180)%360); override `0` beats table; override `"abc"` ignored; THT part at origin (0,0) angle 0 with pads at (0,0),(2.54,0),(0,−7.62) etc → center; same part rotated 30° → center rotated consistently (compare against rotating the 0° answer); `JLC Origin=origin` on THT → origin; `FT Origin=Center` on SMD → pads center; Y negated and origin offset applied; designator uppercased.
- [ ] Step 2: run → fail. Step 3: implement. Step 4: pass. Step 5: commit `feat(jlc): CPL rows with THT centering and rotation fixes`.

### Task 3: BOM rows and CSV writer

**Files:** Create `jlcexport/bom.py`, `tests/test_bom.py`

**Produces:**
```python
BOM_HEADER = ["Comment", "Designator", "Footprint", "JLCPCB Part #"]
def ascii_comment(value: str) -> str          # µ/μ->u, Ω->ohm, other non-ASCII dropped
def short_footprint(name: str) -> str         # ^(R|C|L|D|LED|F)_(\d{4})_ -> size code
def natural_key(ref: str)
def bom_rows(parts, lcsc_field="LCSC", max_cell_bytes=2000) -> List[List[str]]
def write_csv(path, header, rows) -> None     # utf-8 no BOM, csv defaults (CRLF)
```
- [ ] Step 1: tests: grouping by (comment, footprint, lcsc); `D2` before `D10`; `4.7µF`→`4.7uF`, `10kΩ`→`10kohm`; `R_0603_1608Metric`→`0603`, `SOT-353_SC-70-5` unchanged; 700 parts in one group split into rows each ≤2000 bytes covering all refs once; written file starts with `Comment,Designator` bytes (no `\xef\xbb\xbf`) and lines end `\r\n`.
- [ ] Step 2–4 red/green. Step 5: commit `feat(jlc): BOM rows and CSV writer`.

### Task 4: kicad-cli fabrication and the all-or-nothing export pipeline

**Files:** Create `jlcexport/fab.py`, `tests/test_fab.py`, `tests/fixtures/mini.kicad_pcb` (2-layer, Edge.Cuts rectangle, one THT and one SMD footprint with pads, one NPTH hole)

**Produces:**
```python
@dataclass
class FabOptions:
    use_drill_origin: bool = False; protel_ext: bool = True; x2: bool = True; netlist: bool = True
    subtract_mask: bool = True; plot_refs: bool = True; plot_values: bool = True
    check_zones: bool = True; separate_th: bool = True; run_drc: bool = True
def safe_stem(name: str) -> str                         # [A-Za-z0-9._-], others -> "_", empty -> "board"
def gerber_layers(copper_count: int) -> List[str]
def find_kicad_cli(configured: str = "", env=os.environ, exists=os.path.exists, which=shutil.which, exe=sys.executable) -> Optional[str]
def gerber_cmd(cli, board, outdir, layers, o: FabOptions) -> List[str]
def drill_cmd(cli, board, outdir, o: FabOptions) -> List[str]
def drc_cmd(cli, board, report) -> List[str]            # --format json --severity-error
def zip_members(files: List[str]) -> List[str]          # gerbers (.g*, .gm1, .gko, .gbr) + .drl; no .gbrjob, no map
def drc_error_count(report_json: dict) -> int
@dataclass
class ExportResult: written: List[str]; warnings: List[str]; errors: List[str]
def export(board_file, out_dir, stem, copper_count, bom_rows, cpl_rows, o: FabOptions, cli, run=subprocess.run) -> ExportResult
```
`export` builds `<stem>-bom.csv`, `<stem>-cpl.csv`, `<stem>-gerbers.zip` inside a `tempfile.TemporaryDirectory`; only when all steps succeed does it create `out_dir` and `os.replace` each into it. Any non-zero kicad-cli exit → errors include the command name and stderr tail, nothing moved. DRC failure count → warning only.

- [ ] Step 1: unit tests: safe_stem("my board ü.kicad_pcb"→ "my_board__"…, define exact expected), layers for 2 and 4 copper; gerber_cmd contains `--subtract-soldermask --check-zones --precision 6` by default and `--no-x2`/`--no-netlist`/`--no-protel-ext`/`--use-drill-file-origin`/`--exclude-refdes` only when toggled; drill_cmd has `--excellon-separate-th --excellon-oval-format alternate --excellon-units mm --excellon-zeros-format decimal --drill-origin absolute` (plot when toggled), no `--generate-map`; zip_members filter; find_kicad_cli order (configured > env KICAD_CLI > PATH > platform path) with injected fakes; export with fake `run` that fails gerbers → out_dir has no files and pre-existing file untouched.
- [ ] Step 2 red. Step 3 implement + fixture. Step 4: e2e test (skip if no kicad-cli): export fixture → zip lists `.gtl .gbl .gto .gbo .gts .gbs .gtp .gbp .gm1` and `-PTH.drl`, `-NPTH.drl`, no `.gbrjob`. Step 5 commit `feat(jlc): kicad-cli gerbers/drill/DRC and atomic export`.

### Task 5: Board adapter (kipy → Part)

**Files:** Create `jlcexport/kipy_compat.py` (copy of placer's), `jlcexport/board.py`, `tests/test_board.py`

**Produces:**
```python
def part_from_footprint(fp) -> Part
class BoardAdapter:
    def __init__(self, board)
    def board_file(self) -> Path          # project.path / board.name
    def save(self) -> None
    def copper_count(self) -> int
    def drill_origin(self) -> Tuple[float, float]
    def parts(self) -> List[Part]
```
Pads: for each pad that is not NPTH (`pad_type != PT_NPTH`), outline points = 4 corners of the first copper layer's `size` rotated by the pad's padstack angle about `pad.position` (offset ignored). Courtyard: points of `BoardShape`s on `BL_F_CrtYd`/`BL_B_CrtYd` (segment start/end, rectangle corners, circle center±r, polygon outline points, arc start/mid/end). `tht = mounting_style == FMS_THROUGH_HOLE or (mounting_style in (UNSPECIFIED, UNKNOWN) and any PTH pad)`. Fields: every Field name→text. Footprint name: `fp.definition.id.name`. Side from layer `BL_B_Cu`. `has_pads = any pads`.

- [ ] Step 1: tests build `FootprintInstance`s like the placer's tests (ref, value, LCSC field, pads PTH/SMD/NPTH, attributes), assert Part fields incl. pad points excluding NPTH and tht detection; and a footprint carrying an unknown ReferencePoint Any unwraps (compat installed).
- [ ] Steps 2–4 red/green. Step 5 commit `feat(jlc): read board footprints into parts`.

### Task 6: Settings, dialog, entry point, README

**Files:** Create `jlcexport/settings.py`, `jlcexport/ui_wx.py`, `run.py`, `README.md`, icons (`icon.png`, `icon-dark.png`, 24px, drawn with wx in a dev script or copied style), `tests/test_settings.py`, `tests/test_ui_wx_smoke.py`

**Produces:** `settings.load(path) -> dict`, `settings.save(path, data)`, `DEFAULTS` dict (output_dir "jlcpcb", lcsc_field "LCSC", include_tht True, skip_no_lcsc False, smd_mode "origin", tht_mode "pads", apply_rotations True, kicad_cli "", plus every FabOptions field). Load drops unknown keys and wrong types/choices. `ExportFrame(adapter, settings_path)` with controls per spec, **Export** runs: save → parts → select → cpl/bom → find cli → export → summary text; **Open folder**. A summary formatter `summary_text(selection, cpl_notes, result) -> str` lives in a core module (`jlcexport/report.py`) and is unit-tested.

- [ ] Step 1: tests: settings round-trip, bad values dropped; summary lists written files, excluded refs with reasons, rotation notes and warnings; UI smoke: frame builds with a fake adapter, Export with fake export function populates summary and saves settings.
- [ ] Steps 2–4 red/green. Step 5: run on the real board via `run.py` while KiCad is open if possible (manual check: CPL row for BT3 is at pad center, not pin 1). Commit `feat(jlc): settings dialog, entry point and README`.
