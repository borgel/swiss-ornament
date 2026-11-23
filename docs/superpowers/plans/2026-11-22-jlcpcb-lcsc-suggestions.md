# LCSC Suggestions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Suggest LCSC numbers for chip resistors and capacitors that have none, using the community Basic and Preferred CSV.

**Architecture:**
- `lcsc.py` is pure: it parses values and catalog rows and picks a match.
- `catalog.py` owns the cached download, with the fetch function injected.
- `pipeline.run_export` applies the suggestions before part selection and adds a section to the summary.

**Tech Stack:** Python 3.9 standard library (`csv`, `urllib`, `ssl`) plus `certifi`; pytest.

**Spec:** `docs/superpowers/specs/2026-11-22-jlcpcb-lcsc-suggestions-design.md`

## Global Constraints

- Python 3.9 only; no new dependencies except `certifi`.
- The download sends no user data and uses User-Agent `kicad-jlcpcb-export`.
- A failed download never fails the export.

## Review Focus

- A value with a tolerance or voltage suffix (`10k 1%`, `100n/50V`): the suffix must become a requirement and must not break parsing.
- `M` versus `m` (mega versus milli) on resistors.
- A cache file that is truncated or has the wrong columns: treated as missing, with no crash.
- The "leave out parts without LCSC" setting combined with suggestions that are only listed: such parts are still left out.
- A suggestion for a part that is later excluded (for example DNP): it must not be listed.

---

### Task 1: `jlcexport/lcsc.py`: values, catalog rows, matching

**Files:** Create `jlcexport/lcsc.py`, `tests/test_lcsc.py`, and `tests/fixtures/basic-preferred-sample.csv` (the real header plus real rows: 10k and 4.7k resistors in 0603, 100nF and 10uF MLCCs, and one diode).

**Interfaces (produces):**
- `parse_value(text: str, kind: str) -> Optional[Spec]`, where `Spec(value: float, voltage: Optional[float], dielectric: Optional[str], tolerance: Optional[float])` and `kind` is `"R"` or `"C"`.
- `generic_kind(part: Part) -> Optional[str]`.
- `Entry(lcsc, kind, package, value, voltage, dielectric, tolerance, basic, stock, summary)`.
- `parse_catalog(text: str) -> List[Entry]`. It raises `ValueError` if the needed columns are missing.
- `suggest(part, catalog) -> Tuple[Optional[Entry], str]`, where the string is the reason when nothing matches.

Tests (RED first, then implement):
- `parse_value`:
  - `10k`, `4k7` and `10kΩ` give 10000; `1R5` gives 1.5; `0` gives 0; `2.2M` gives 2.2e6; `100m` gives 0.1 for R.
  - `100n` and `0.1u` give 1e-7; `4u7` gives 4.7e-6.
  - `100n 50V X7R` and `100n/50V` keep the voltage and dielectric; `NP0` becomes `C0G`; `10k 1%` keeps the tolerance.
  - A bare `100` for C gives None; `DNP` gives None.
- `generic_kind`:
  - `R_0603_1608Metric` with ref `R3` gives R; `C_0402…` with `C1` gives C.
  - `R_0603` with ref `FB1` gives None, and `CP_Elec_…` gives None.
- `parse_catalog` on the fixture: it keeps only R and C, the lcsc is `C`+number, the packages are right, and `basic` is True for library_type `base`.
- `suggest`:
  - 10k 0603 picks the Basic part.
  - A value with no match gives (None, "no 0603 10kΩ…" style reason).
  - A voltage requirement above every candidate gives None.
  - An out-of-stock Basic part loses to an in-stock Preferred one.

Commit: `feat(jlc): match generic R/C to LCSC Basic/Preferred parts`

### Task 2: `jlcexport/catalog.py`: cached download

**Interfaces (produces):** `load_catalog(cache_dir: Path, fetch=_fetch, now=time.time, max_age_days=7) -> Tuple[List[Entry], List[str]]`, which returns the entries and notes for the summary. `_fetch(url, etag) -> (status:int, body:bytes, etag:str)`.

Tests:
- With no cache, it fetches and writes both the CSV and the metadata.
- A fresh cache doesn't fetch.
- A stale cache sends the etag; a 304 response keeps the file and updates the fetch time.
- A stale cache with a failing fetch uses the old copy and adds a note containing "could not refresh".
- No cache and a failing fetch give `[]` and a note.
- A corrupt cached file is re-fetched; if that also fails, it gives `[]` and a note.
- The notes always include the list date.

Commit: `feat(jlc): download and cache the community Basic/Preferred list`

### Task 3: wire into export, settings, dialog, docs

**Files:** Modify `settings.py` (add `suggest_lcsc`, `use_suggestions`, both True), `pipeline.py` (`run_export(..., catalog_fn=None)`), `ui_wx.py` (pass `catalog_fn` built from the settings folder, and two checkboxes under Assembly), `README.md`, and `requirements.txt` (add `certifi`). Tests go in `test_pipeline.py` and `test_settings.py`.

Pipeline tests:
- A suggested part ends up in the BOM row with the C number and is listed under "Suggested LCSC numbers".
- With `use_suggestions` off, the part is only listed and the BOM cell stays empty.
- A DNP part with no LCSC gets no suggestion line.
- A failing `catalog_fn` (one that returns [] and a note) still exports, and the note shows in Warnings.
- `suggest_lcsc` off means `catalog_fn` is never called.

Commit: `feat(jlc): LCSC suggestions in the export and dialog`
