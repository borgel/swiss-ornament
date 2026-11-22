# LED Placer Zigzag + Field Edits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a zigzag (snake + flip reversed rows 180°) option for row-based patterns, and bulk show/hide + layer edits for footprint fields applied with the placement.

**Architecture:** Row-capable patterns snake their own order and mark reversed-row points with `PathPoint.flipped`; `plan_placements` turns that into +180° for fixed/radial rotation. Field edits are pure data in `Options`, resolved per footprint side by a pure helper and written by `BoardAdapter.apply` inside the existing placement commit.

**Tech Stack:** Python 3.9 (KiCad bundled), kicad-python 0.8.0, wxPython 4.2.2, pytest.

**Spec:** `docs/superpowers/specs/2026-11-21-led-placer-zigzag-and-fields-design.md`

All paths below are relative to `tools/led-pattern-placer/`. Test command: `.venv/bin/pytest -q`.

## Global Constraints

- Core modules (`geometry`, `ordering`, `patterns`, `placement`, `settings`) stay free of kipy/wx imports.
- One undo step for placement + field edits (field edits go in the same commit).
- Zigzag off must reproduce today's output exactly for every pattern except Grid, whose old default (`serpentine=True`) maps to zigzag on.
- Fields offered: Reference, Value, Datasheet, Description (the API exposes no separate Footprint field; ruling below).

## Review Focus

1. Zigzag + Reverse + index offset together: flags must follow travel, not designators.
2. Zigzag with rotation "keep": order snakes, orientation untouched, re-apply stable.
3. Globe crossings with culled (hidden) points: alternation counts visible rows only, so the snake never has two consecutive same-direction rows.
4. Field layer "(side)" choices on LEDs flipped to the back in the same Apply resolve to B.* layers (use planned side, not current side).
5. Old settings files: `grid.serpentine` migrates; malformed field tuples fall back to defaults.

---

### Task 1: Zigzag plumbing in placement

**Files:** Modify `placer/geometry.py` (PathPoint), `placer/patterns.py` (Pattern.rows, register kw), `placer/placement.py`. Test: `tests/test_placement.py`.

**Interfaces — Produces:**
- `PathPoint(x, y, tangent_deg, flipped: bool = False)`
- `Pattern.rows: bool = False`; `register(..., rows=False)`
- `Options.zigzag: bool = False`
- `plan_placements` calls `pattern.generate(n, {**opts.params, "zigzag": opts.zigzag and pattern.rows})`.

- [ ] Tests (fake pattern registered in the test with `rows=True` returning points with mixed `flipped`):
  - `test_zigzag_fixed_adds_180_on_flipped_points`: rot_mode fixed 0 → orientations 0 / 180 by flag.
  - `test_zigzag_radial_adds_180_on_flipped_points`.
  - `test_zigzag_tangent_adds_nothing_extra`: orientation == tangent.
  - `test_zigzag_keep_leaves_orientation`.
  - `test_zigzag_reverse_toggles_flags`: reverse=True, fixed 0 → previously-unflipped points get 180.
  - `test_reverse_without_zigzag_unchanged`: no flags toggled when zigzag off.
  - `test_zigzag_param_passed_only_to_row_patterns`.
- [ ] Run, expect FAIL. Implement. Run full suite, expect PASS. Commit `feat(placer): zigzag flag plumbing`.

### Task 2: Row-capable patterns snake

**Files:** `placer/patterns.py`, `placer/geometry.py` (`distribute(..., zigzag=False)`). Tests: `tests/test_patterns_2d.py`, `tests/test_patterns_3d.py`, `tests/test_globe_crossings.py`.

- Grid: drop `serpentine` param; `backwards = p.get("zigzag") and r % 2 == 1`; flipped = backwards; tangent 180 when backwards (as today). `rows=True`.
- Ring: alternate rings (index k odd) run the opposite direction (sign flipped), flipped=True. `rows=True`.
- Globe crossings: group by row (lat index for lat_first, lon index for lon_first) in sorted order; for the 2nd, 4th… *visible* group reverse within-group order, flipped=True, tangent +180. `rows=True`.
- Globe along-lines and Torus: `distribute(runs, n, zigzag)` resamples odd-indexed runs reversed (reverse point list), flipped=True. `rows=True` on globe and torus3d.
- [ ] Tests: `test_grid_zigzag_snakes_and_flags`, `test_grid_no_zigzag_is_raster`, `test_ring_zigzag_alternates_direction`, `test_globe_crossings_zigzag_lat_rows`, `test_globe_crossings_zigzag_lon_cols`, `test_globe_crossings_zigzag_skips_hidden_rows` (tilted so a row is culled; consecutive visible rows alternate), `test_distribute_zigzag_reverses_odd_runs`, `test_spirals_not_row_patterns`, and zigzag-off equality with current output for ring/globe/torus. Update `test_grid_auto_serpentine` / stagger test for the param change.
- [ ] FAIL → implement → full suite PASS. Commit `feat(placer): zigzag ordering for row patterns`.

### Task 3: Settings for zigzag and fields

**Files:** `placer/placement.py` (constants + Options), `placer/settings.py`. Test: `tests/test_settings.py`.

**Produces:** in placement.py
- `FIELD_NAMES = ("Reference", "Value", "Datasheet", "Description")`
- `FIELD_VIS = ("leave", "show", "hide")`
- `FIELD_LAYERS = ("leave", "Silkscreen (side)", "Fab (side)", "User.Drawings", "User.Comments", "User.1" … "User.9")`
- `Options.field_vis: Tuple[str, ...] = ("leave",)*4`, `Options.field_layer: Tuple[str, ...] = ("leave",)*4`
- `resolve_field_layer(choice: str, side: str) -> Optional[str]` → None for leave; "F.Silkscreen"/"B.Silkscreen", "F.Fab"/"B.Fab" by side; other names as-is.

- [ ] Tests: `test_zigzag_option_round_trips`, `test_old_grid_serpentine_migrates_to_zigzag` (pattern grid + params.grid.serpentine true, no zigzag key → zigzag True), `test_field_tuples_round_trip`, `test_field_tuple_with_bad_choice_dropped`, `test_resolve_field_layer_*` (front/back/leave/user).
- [ ] FAIL → implement (tuple options validate each element against `_OPTION_CHOICES`) → PASS. Commit `feat(placer): persist zigzag and field edit options`.

### Task 4: Field edits applied in the placement commit

**Files:** `placer/board.py`. Test: `tests/test_board.py`.

**Produces:** `BoardAdapter.apply(plan, label, lines=None, fields=None)` where `fields: Optional[Tuple[Tuple[str,...], Tuple[str,...]]]` = (field_vis, field_layer) aligned with FIELD_NAMES. For each moved footprint, before `update_items`: Reference→`reference_field`, Value→`value_field`, Datasheet→`datasheet_field`, Description→`description_field`; set `.visible` for show/hide; set `.layer = LAYERS[resolve_field_layer(choice, p.side)]`.

- [ ] Tests: `test_apply_hides_value_and_moves_reference_to_fab_by_side` (one front, one flipped-to-back footprint → F.Fab/B.Fab), `test_apply_fields_leave_changes_nothing`, `test_apply_fields_in_same_single_update` (calls show one begin/update/push).
- [ ] FAIL → implement → PASS. Commit `feat(placer): bulk field visibility/layer on apply`.

### Task 5: Dialog controls

**Files:** `placer/ui_wx.py`. Test: `tests/test_ui_wx_smoke.py`.

- Zigzag checkbox in "Placement" box; enabled iff `REGISTRY[pattern].rows`; part of Options/save/load.
- "Fields" box: FlexGrid with a row per FIELD_NAMES: label, visibility Choice, layer Choice. Saved/loaded; passed to `adapter.apply(..., fields=(opts.field_vis, opts.field_layer))`.
- [ ] Tests (smoke, existing style): `test_zigzag_checkbox_enabled_only_for_row_patterns`, `test_fields_controls_round_trip_options`, `test_apply_passes_fields_to_adapter`.
- [ ] FAIL → implement → PASS. Commit `feat(placer): zigzag and fields controls`.

### Task 6: Docs + live check

- README: Patterns table (grid line), new "Zigzag" and "Fields" sections.
- Live: with the user's board, verify a field change via `update_items` round-trips (read back after the user's Apply). Preview gallery renders zigzag grid/globe.
- Commit `docs(placer): zigzag and field edits`.

## Rulings at planning time

- No "Footprint" field: the kipy 0.8.0 FootprintInstance proto exposes only reference/value/datasheet/description fields; "footprint name" on these LEDs is the Value field. Cost if wrong: user can't toggle a separate Footprint field; add later if KiCad exposes it.
