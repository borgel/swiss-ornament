# LED Pattern Placer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A KiCad 10 IPC-API plugin that places selected footprints, sorted by designator, along geometric patterns (grid, rings, spirals, phyllotaxis, globe, 3D torus) with a live-preview wx dialog.

**Architecture:** Pure-Python core (`patterns`, `placement`, `ordering`, `settings`) with no KiCad or GUI imports, fully unit-tested. A thin `board.py` adapter turns the core's `Placement` list into one kipy commit. `ui_wx.py` builds its form from each pattern's parameter schema and draws the preview from the same `plan_placements()` output that Apply uses.

**Tech Stack:** KiCad **≥ 10.0.6** IPC API (user is upgrading from 10.0.4; 10.0.6 is required for `Board.flip_items`), `kicad-python` (kipy) 0.8.0, KiCad-bundled Python 3.9.13, wxPython 4.2.2 (bundled), pytest.

**Spec:** `docs/superpowers/specs/2026-11-21-led-pattern-placer-design.md`

## Global Constraints

- Python **3.9** compatible: no `match`, no runtime `X | Y` unions, no `list[int]` in runtime-evaluated annotations unless `from __future__ import annotations` is at the top of the file (put it in every module).
- `placer/patterns.py`, `placement.py`, `ordering.py`, `geometry.py`, `settings.py` must import neither `kipy` nor `wx`.
- Core math in **mm, +Y up, angles in degrees CCW from +X**. Only `board.py` converts to KiCad's nm, +Y down.
- Every pattern returns **exactly N points** in path order for N ≥ 0.
- Apply = **one** `begin_commit()` / `push_commit(commit, "LED pattern: <pattern>")`; on any exception, `drop_commit(commit)` and re-raise. Never touch a footprint that isn't a placement target.
- Natural designator sort: D1, D2, …, D10.
- Dev venv: `tools/led-pattern-placer/.venv` made from KiCad's Python (`/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 -m venv --system-site-packages .venv`), with `pytest` and `kicad-python==0.8.0`. All `pytest` commands below run from `tools/led-pattern-placer/` as `.venv/bin/pytest`.

## Review Focus

1. **Locked footprints in the selection**: they should be skipped with a visible warning ("D7 is locked, not moved") and shouldn't make the commit fail. → test in Task 7 (`test_locked_targets_skipped_and_reported`).
2. **N = 0 or 1, and a point exactly at the pattern center** (phyllotaxis k=0, a single LED): radial rotation is undefined at r=0. Fall back to the tangent angle, and if that's undefined too, use 0. No NaN or crash. → tests in Tasks 3 and 5.
3. **A globe/torus tilt where only a small arc is visible**, or a near-pole latitude that becomes a closed loop: still exactly N points, and no duplicate point where a closed loop starts and ends. → Task 4 tests.
4. **Mixed prefixes in the selection** (D1..D20 plus R1 plus H1 plus a drawn circle): only the chosen prefix moves, and the others become anchor candidates. → Task 7 test.
5. **Board units/axis conversion**: a pattern point at math (+10, +10) mm must land 10 mm right of and 10 mm **above** the anchor on the board. → Task 7 test `test_math_y_up_maps_to_board_y_down`.

---

### Task 1: Spike — plugin skeleton, wx in the plugin venv, back-side orientation

**Precondition:** KiCad upgraded to ≥ 10.0.6. Check this in the spike with `KiCad().get_version()`; if it's older, stop and tell the user.

This task only records results. Later tasks branch on what it finds.

**Files:**
- Create: `tools/led-pattern-placer/plugin.json`, `requirements.txt`, `run.py`, `install.sh`, `icon.png` (24×24, any simple spiral glyph), `.gitignore` (`.venv/`, `__pycache__/`)
- Create: `tools/led-pattern-placer/SPIKE_NOTES.md`

**Interfaces:**
- Produces: plugin identifier `com.github.borgel.led-pattern-placer`; action identifier `place-pattern`; `run.py` as entrypoint. Results in `SPIKE_NOTES.md`: `WX_IN_PLUGIN_VENV` (yes/no), `FLIP_IN_COMMIT` (yes/no), `BACK_ORIENTATION_RULE` (how a back-side footprint's KiCad orientation maps to its on-screen direction of local +X).

- [ ] **Step 1:** Write `plugin.json` following the KiCad IPC plugin schema (`https://go.kicad.org/api/schemas/v1`): `runtime.type = "python"`, one action with `scopes: ["pcb"]`, `show-button: true`, `entrypoint: "run.py"`, `icons-light`/`icons-dark: ["icon.png"]`. `requirements.txt`: `kicad-python==0.8.0`.
- [ ] **Step 2:** Write `install.sh`: `ln -sfn "$(cd "$(dirname "$0")" && pwd)" "$HOME/Documents/KiCad/10.0/plugins/led-pattern-placer"` and echo a reminder to restart the PCB editor (or use Preferences → Plugins → Reload).
- [ ] **Step 3:** Write a spike `run.py`: connect with `KiCad()`, read `get_board().get_selection()`, and open a non-modal `wx.Frame` listing the selected items' types, references, positions, orientations and layers. Add a **Refresh** button and a **Flip first footprint** button that calls `board.flip_items(fp)` inside a `begin_commit()`/`push_commit()` (and checks that one Ctrl+Z undoes it). If `import wx` fails, write the traceback to `~/led-pattern-placer-spike.log`.
- [ ] **Step 4:** Run `./install.sh`, then open a scratch board with ~5 LED footprints (for example `LED_SMD:LED_0603_1608Metric`) at orientation 0. Click the toolbar button. Check the venv KiCad built (`~/Library/Caches/KiCad/10.0/python-environments/com.github.borgel.led-pattern-placer/`) for `pyvenv.cfg` → `include-system-site-packages`.
- [ ] **Step 5:** Record in `SPIKE_NOTES.md`:
  - `WX_IN_PLUGIN_VENV`. If no, try adding `wxPython==4.2.2` to `requirements.txt` and reloading. If that still fails, mark Tk fallback (Task 9) as **required**.
  - `FLIP_IN_COMMIT`: whether `flip_items` works inside a commit together with `update_items` (so one undo covers both), or whether flips have to be a separate step. Also whether the result matches KiCad's own **F** flip (the pads are mirrored).
  - `BACK_ORIENTATION_RULE`: flip an LED at orientation 0, then press **R** once in KiCad. Record the reported orientation before and after, and which way the anode pad points on screen. State the rule as `visual_deg = f(kicad_deg)`.
- [ ] **Step 6:** Commit: `git add tools/led-pattern-placer && git commit -m "spike: plugin skeleton and API checks"`

**Branches:** If `WX_IN_PLUGIN_VENV` is no and pip wx fails, Task 9 becomes mandatory and Task 8 targets Tk instead. If `FLIP_IN_COMMIT` is no, `apply` does the flips in their own commit first and the moves in a second one, and the README notes that undo takes two steps.

---

### Task 2: Geometry helpers and natural ordering

**Files:**
- Create: `placer/__init__.py`, `placer/geometry.py`, `placer/ordering.py`
- Test: `tests/test_geometry.py`, `tests/test_ordering.py`, plus a dev venv with `pytest`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class PathPoint: x: float; y: float; tangent_deg: float` (mm, +Y up)
  - `resample_polyline(pts: Sequence[Tuple[float,float]], n: int, closed: bool) -> List[PathPoint]`: evenly spaced by arc length. Open: positions at `L*(i+0.5)/n`, except n==1 → the midpoint. Closed: `L*i/n` starting at pts[0]. Tangent = direction of the segment containing the sample.
  - `distribute(polylines: Sequence[Tuple[Sequence[Tuple[float,float]], bool]], n: int) -> List[PathPoint]`: allocates n across polylines in proportion to length using largest remainder (ties go to the earlier polyline), resamples each, and concatenates in input order. Zero total length → n copies of `PathPoint(0,0,0)`.
  - `natural_key(ref: str) -> Tuple`: splits into alpha and int runs. `sort_refs(refs) -> List[str]`.
  - `common_prefix(ref: str) -> str`: the leading letters (`"LED12"` → `"LED"`).

- [ ] **Step 1: Write failing tests**

```python
def test_sort_refs_natural():
    assert sort_refs(["D10", "D2", "D1", "D100", "D3"]) == ["D1", "D2", "D3", "D10", "D100"]

def test_prefix():
    assert common_prefix("LED12") == "LED" and common_prefix("D1") == "D"

def test_resample_open_line_even_spacing():
    pts = resample_polyline([(0, 0), (10, 0)], 5, closed=False)
    assert [round(p.x, 6) for p in pts] == [1, 3, 5, 7, 9]
    assert all(abs(p.tangent_deg) < 1e-9 for p in pts)

def test_resample_closed_square_no_duplicate_endpoint():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    pts = resample_polyline(sq, 4, closed=True)
    assert [(round(p.x), round(p.y)) for p in pts] == [(0, 0), (10, 0), (10, 10), (0, 10)]

def test_distribute_proportional_and_exact_count():
    a = ([(0, 0), (30, 0)], False); b = ([(0, 5), (10, 5)], False)
    pts = distribute([a, b], 4)
    assert len(pts) == 4 and sum(1 for p in pts if p.y == 0) == 3

def test_distribute_zero_and_degenerate():
    assert distribute([([(0, 0), (10, 0)], False)], 0) == []
    assert len(distribute([([(1, 1), (1, 1)], False)], 3)) == 3
```

- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_geometry.py tests/test_ordering.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3:** Implement the interfaces above.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: geometry resampling and natural ref ordering`

---

### Task 3: Pattern registry and 2D patterns

**Files:**
- Create: `placer/patterns.py`
- Test: `tests/test_patterns_2d.py`

**Interfaces:**
- Consumes: `PathPoint`, `resample_polyline`, `distribute` (Task 2)
- Produces:
  - `@dataclass(frozen=True) class Param: name: str; label: str; kind: str  # 'float'|'int'|'bool'|'choice'`; `default: Any`; `min: Optional[float]=None`; `max: Optional[float]=None`; `unit: str=""`; `choices: Tuple[str,...]=()`
  - `@dataclass(frozen=True) class Pattern: key: str; label: str; params: Tuple[Param,...]; generate: Callable[[int, Dict[str,Any]], List[PathPoint]]`
  - `REGISTRY: Dict[str, Pattern]` (insertion order = UI order); `defaults(key) -> Dict[str,Any]`
  - Every `generate` returns points centered on the pattern's geometric center (0,0).

Patterns and params (name: default):

| key | params | math |
|---|---|---|
| `grid` | `cols: 0` (0 = auto ⌈√n⌉), `pitch_x: 5.0`, `pitch_y: 5.0`, `stagger: False` (odd rows shift +pitch_x/2), `serpentine: True`, `anchor_corner: False` | rows = ⌈n/cols⌉. Row 0 at top (largest y). Center = center of the full rows×cols bbox, or its top-left corner if `anchor_corner`. Tangent = row direction (0° or 180° for serpentine-reversed rows). |
| `ring` | `radius: 20.0`, `rings: 1`, `ring_spacing: 5.0`, `start_angle: 90.0`, `clockwise: True`, `distribution: "equal_pitch"` (`equal_pitch`\|`equal_count`) | Rings from outer (`radius`) inward by `ring_spacing`. `equal_pitch` gives each ring a share of n proportional to circumference (largest remainder). Points start at `start_angle`. Tangent = direction of travel. |
| `archimedean` | `inner_radius: 3.0`, `outer_radius: 30.0`, `turns: 3.0`, `clockwise: False` | Polyline r = inner + (outer−inner)·t, θ = 2π·turns·t, sampled at ≥ 200·turns points, then `resample_polyline(open)`. |
| `phyllotaxis` | `outer_radius: 30.0`, `angle: 137.508` | r_k = outer·√((k+0.5)/n), θ_k = k·angle. Tangent = θ_k+90 (the direction along the spiral arm). |
| `golden` | `inner_radius: 2.0`, `outer_radius: 30.0`, `clockwise: False` | r = inner·φ^(2θ/π), θ ∈ [0, (π/2)·ln(outer/inner)/ln φ], dense polyline → `resample_polyline(open)`. |

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("key", ["grid", "ring", "archimedean", "phyllotaxis", "golden"])
@pytest.mark.parametrize("n", [0, 1, 2, 7, 64])
def test_exact_count_and_finite(key, n):
    pts = REGISTRY[key].generate(n, defaults(key))
    assert len(pts) == n
    assert all(math.isfinite(v) for p in pts for v in (p.x, p.y, p.tangent_deg))

def test_grid_auto_serpentine():
    pts = REGISTRY["grid"].generate(6, {**defaults("grid"), "cols": 3, "pitch_x": 10, "pitch_y": 10})
    assert [(round(p.x), round(p.y)) for p in pts] == [(-10, 5), (0, 5), (10, 5), (10, -5), (0, -5), (-10, -5)]

def test_ring_single_evenly_spaced_from_top_clockwise():
    pts = REGISTRY["ring"].generate(4, {**defaults("ring"), "radius": 10})
    assert [(round(p.x), round(p.y)) for p in pts] == [(0, 10), (10, 0), (0, -10), (-10, 0)]

def test_phyllotaxis_within_radius_and_no_point_at_origin():
    pts = REGISTRY["phyllotaxis"].generate(100, defaults("phyllotaxis"))
    rs = [math.hypot(p.x, p.y) for p in pts]
    assert max(rs) <= 30.0 + 1e-9 and min(rs) > 0

def test_archimedean_even_arc_spacing():
    pts = REGISTRY["archimedean"].generate(50, defaults("archimedean"))
    gaps = [math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(pts, pts[1:])]
    assert max(gaps) / min(gaps) < 1.1
```

- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_patterns_2d.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `patterns.py` with the registry and the five patterns.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: pattern registry with grid, ring, spirals, phyllotaxis`

---

### Task 4: Projected patterns — globe and 3D torus

**Files:**
- Modify: `placer/patterns.py` (register `globe`, `torus3d` after `golden`)
- Test: `tests/test_patterns_3d.py`

**Interfaces:**
- Consumes: `distribute`, `REGISTRY`, `Param`
- Produces: `project_visible(points3d: Sequence[Tuple[float,float,float]], closed: bool, tilt_deg: float, spin_deg: float, normals: Optional[Sequence[Tuple[float,float,float]]] = None) -> List[Tuple[List[Tuple[float,float]], bool]]`. It rotates about +Y by spin, then about +X by tilt (positive tilt brings the north pole toward the viewer), and keeps the runs where the visibility value (z of the rotated point, or of the rotated normal if given) is ≥ 0. It returns 2D (x, y) polylines with a closed flag, and a closed input stays closed only if it's entirely visible.

| key | params | lines |
|---|---|---|
| `globe` | `radius: 30.0`, `lat_lines: 5`, `lon_lines: 6`, `tilt: 20.0`, `spin: 0.0`, `order: "lat_first"` (`lat_first`\|`lon_first`) | Latitudes φ_i = −90 + 180·(i+1)/(lat_lines+1), as closed circles. Meridians at λ_j = 360·j/lon_lines, as open pole-to-pole half circles. Sphere point = R·(cosφ·sinλ, sinφ, cosφ·cosλ), so z faces the viewer. Latitude lines are ordered top→bottom by their projected center y, and meridians left→right by the projected x of their equator crossing. |
| `torus3d` | `major_radius: 25.0`, `minor_radius: 8.0`, `tilt: 60.0`, `tube_rings: 8`, `major_rings: 3`, `order: "major_first"` | Major rings: circles around the hole at tube angle v_k = 360·k/major_rings. Tube rings: small circles at u_k = 360·k/tube_rings. Visibility uses the surface normal (back-face culling only; occlusion is ignored in v1). |

- [ ] **Step 1: Write failing tests**

```python
def test_globe_points_inside_disc_and_exact_count():
    for tilt in (0, 20, 89):
        pts = REGISTRY["globe"].generate(60, {**defaults("globe"), "tilt": tilt})
        assert len(pts) == 60
        assert all(math.hypot(p.x, p.y) <= 30 + 1e-6 for p in pts)

def test_globe_tilt_zero_latitudes_project_to_horizontal_lines():
    params = {**defaults("globe"), "lat_lines": 1, "lon_lines": 0, "tilt": 0}
    pts = REGISTRY["globe"].generate(10, params)
    assert all(abs(p.y) < 1e-6 for p in pts)

def test_globe_latitude_lines_bunch_toward_poles():
    # orthographic: lat lines at -60,-30,0,30,60 deg project to y = R*sin(lat)
    params = {**defaults("globe"), "lat_lines": 5, "lon_lines": 0, "tilt": 0}
    ys = sorted({round(p.y, 3) for p in REGISTRY["globe"].generate(50, params)})
    assert ys == [-25.981, -15.0, 0.0, 15.0, 25.981]

def test_globe_drops_zero_length_runs():
    # lambda=180 meridian touches z=0 only at the poles: must not yield points
    params = {**defaults("globe"), "lat_lines": 0, "lon_lines": 2, "tilt": 0}
    pts = REGISTRY["globe"].generate(10, params)
    assert all(abs(p.x) < 1e-6 for p in pts)   # only the lambda=0 meridian (x=0) remains

def test_project_visible_full_circle_stays_closed():
    circle = [(10 * math.cos(t), 10 * math.sin(t), 5) for t in [i * math.pi / 50 for i in range(100)]]
    (poly, closed), = project_visible(circle, True, 0, 0)
    assert closed

def test_torus3d_count_and_finite():
    pts = REGISTRY["torus3d"].generate(80, defaults("torus3d"))
    assert len(pts) == 80 and all(math.isfinite(p.x) for p in pts)
```

- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_patterns_3d.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `project_visible`, `globe`, `torus3d`.
- [ ] **Step 4:** Run `.venv/bin/pytest -v` (all tests). Expected: PASS.
- [ ] **Step 5:** Commit `feat: globe and 3D torus projected patterns`

---

### Task 5: Placement pipeline — order, transforms, rotation, side, anchor, overlaps

**Files:**
- Create: `placer/placement.py`
- Test: `tests/test_placement.py`

**Interfaces:**
- Consumes: `REGISTRY`, `PathPoint`, `sort_refs`
- Produces:

```python
@dataclass(frozen=True)
class Target:            # a footprint to place, as read from the board
    ref: str; x: float; y: float   # board mm, +Y DOWN
    orientation: float; side: str  # 'front'|'back'; orientation = KiCad degrees

@dataclass
class Options:
    pattern: str; params: Dict[str, Any]
    rotation_deg: float = 0.0; mirror_x: bool = False
    reverse: bool = False; index_offset: int = 0
    anchor_mode: str = "marker"     # 'marker'|'first'|'centroid'|'drill_origin'|'grid_origin'|'manual'
    anchor_xy: Tuple[float, float] = (0.0, 0.0)  # board mm; resolved by the caller for marker/origins/manual
    rot_mode: str = "keep"          # 'keep'|'fixed'|'radial_out'|'radial_in'|'tangent'
    rot_fixed: float = 0.0; rot_offset: float = 0.0
    side_mode: str = "keep"         # 'keep'|'front'|'back'|'alternate'|'split'
    side_start_back: bool = False
    min_spacing: float = 2.0

@dataclass(frozen=True)
class Placement:
    ref: str; x: float; y: float; orientation: float; side: str   # board mm, +Y down, KiCad deg
    px: float; py: float                                           # pattern-frame mm (+Y up) for preview

@dataclass
class Plan:
    placements: List[Placement]; overlaps: List[Tuple[str, str]]; warnings: List[str]

def plan_placements(targets: Sequence[Target], opts: Options) -> Plan
def kicad_orientation(visual_deg: float, side: str) -> float   # rule from SPIKE_NOTES BACK_ORIENTATION_RULE; result normalized to (-180, 180]
```

Pipeline order (this is a decision; follow it exactly):
1. Sort targets by `sort_refs`.
2. `pts = generate(n, params)`.
3. Apply `reverse`, then roll by `index_offset % n`.
4. Rotate every point and tangent by `rotation_deg` about (0,0). If `mirror_x`, then x → −x and tangent → 180 − tangent.
5. Visual angle per mode: `keep` → the target's current orientation (skip step 7 for it); `fixed` → `rot_fixed`; `radial_out` → atan2(y, x) in degrees, or the tangent if hypot < 1e-9; `radial_in` → radial_out + 180; `tangent` → tangent. Then add `rot_offset`.
6. Side by path index i: `keep` → current; `front`/`back`; `alternate` → front if i even; `split` → front if i < ⌈n/2⌉. `side_start_back` swaps front and back.
7. orientation = `kicad_orientation(visual, side)`.
8. Anchor: `first` → the anchor is chosen so sorted target 0 lands on its current (x, y). `centroid` → the mean of the targets' current positions. Others → `anchor_xy`. Board coords: `X = ax + px`, `Y = ay − py`.
9. Overlaps: every pair with distance < `min_spacing`, as (refA, refB).

- [ ] **Step 1: Write failing tests**

```python
T = lambda ref, x=0, y=0, o=0, s="front": Target(ref, x, y, o, s)

def test_sorted_by_designator_and_anchor_translate():
    o = Options("ring", {**defaults("ring"), "radius": 10}, anchor_mode="manual", anchor_xy=(100, 50), rot_mode="fixed")
    plan = plan_placements([T("D2"), T("D10"), T("D1"), T("D3")], o)
    assert [p.ref for p in plan.placements] == ["D1", "D2", "D3", "D10"]
    assert (round(plan.placements[0].x), round(plan.placements[0].y)) == (100, 40)  # top of ring: +Y up -> smaller board Y

def test_first_footprint_stays_put_after_reverse():
    o = Options("ring", defaults("ring"), anchor_mode="first", reverse=True)
    plan = plan_placements([T("D1", 7, 9), T("D2"), T("D3")], o)
    d1 = plan.placements[0]
    assert (round(d1.x, 6), round(d1.y, 6)) == (7, 9)

def test_radial_out_on_ring():
    o = Options("ring", {**defaults("ring"), "radius": 10}, rot_mode="radial_out", anchor_mode="manual")
    angles = [p.orientation for p in plan_placements([T(f"D{i}") for i in range(1, 5)], o).placements]
    assert [round(a) for a in angles] == [90, 0, -90, 180]

def test_radial_at_center_is_finite():
    o = Options("phyllotaxis", defaults("phyllotaxis"), rot_mode="radial_out", anchor_mode="manual")
    assert all(math.isfinite(p.orientation) for p in plan_placements([T("D1")], o).placements)

def test_side_alternate_and_split():
    refs = [T(f"D{i}") for i in range(1, 6)]
    alt = plan_placements(refs, Options("grid", defaults("grid"), side_mode="alternate", anchor_mode="manual"))
    assert [p.side for p in alt.placements] == ["front", "back", "front", "back", "front"]
    sp = plan_placements(refs, Options("grid", defaults("grid"), side_mode="split", side_start_back=True, anchor_mode="manual"))
    assert [p.side for p in sp.placements] == ["back", "back", "back", "front", "front"]

def test_overlaps_reported():
    o = Options("grid", {**defaults("grid"), "pitch_x": 1, "pitch_y": 1}, min_spacing=2, anchor_mode="manual")
    assert plan_placements([T("D1"), T("D2")], o).overlaps == [("D1", "D2")]

def test_empty_targets():
    assert plan_placements([], Options("grid", defaults("grid"))).placements == []
```

Add `test_kicad_orientation_back` that asserts the exact mapping recorded in `SPIKE_NOTES.md` for visual 0, 90 and 30 degrees.

- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_placement.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `placement.py` following the pipeline above.
- [ ] **Step 4:** Run `.venv/bin/pytest -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: placement pipeline with rotation, side and anchor modes`

---

### Task 6: Settings persistence

**Files:**
- Create: `placer/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces: `load(path: Path) -> Dict[str, Any]` and `save(path: Path, data: Dict[str, Any]) -> None`. `data` has the shape `{"pattern": str, "params": {pattern_key: {...}}, "options": {non-pattern Options fields}}`. `load` returns `{}` if the file is missing or corrupt, and drops unknown keys and keys whose type doesn't match the `Param` default. `options_from(data, pattern_key) -> Options` fills in defaults. The default path is `Path(KiCad().get_plugin_settings_path("com.github.borgel.led-pattern-placer")) / "settings.json"`, resolved by the caller, not here.

- [ ] **Step 1:** Tests: `test_roundtrip`, `test_missing_file_returns_empty`, `test_corrupt_json_returns_empty`, `test_wrong_type_param_falls_back_to_default` (`"radius": "big"` → default 20.0).
- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_settings.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: persist last-used pattern settings`

---

### Task 7: Board adapter (kipy)

**Files:**
- Create: `placer/board.py`
- Test: `tests/test_board.py` (uses fakes; no live KiCad)

**Interfaces:**
- Consumes: `Target`, `Placement`, `Plan`, `common_prefix`, `FLIP_IN_COMMIT` from `SPIKE_NOTES.md`
- Produces:

```python
@dataclass
class Selection:
    targets: List[Target]; locked: List[str]
    markers: List[Tuple[str, float, float]]    # (label, x_mm, y_mm) board coords; label e.g. "H1" or "Circle @ (12.0, 4.5)"
    prefixes: Counter                           # prefix -> count among selected footprints

class BoardAdapter:
    def __init__(self, board): ...              # kipy Board
    def read_selection(self, prefix: Optional[str]) -> Selection
    def origin(self, kind: str) -> Tuple[float, float]   # 'drill'|'grid' via board.get_origin(BOT_DRILL|BOT_GRID)
    def apply(self, plan: Plan) -> List[str]    # returns warnings; one commit

```

- `read_selection`: `board.get_selection()`. Footprints (`FootprintInstance`) whose `common_prefix(reference_field.text.value) == prefix` become targets; the default prefix is the most common one. Locked targets go to `locked` and are not targets. Every other selected item is a marker; its point is `board.get_item_bounding_box(item).center()`. nm → mm is `/1e6`. Side comes from `fp.layer == BoardLayer.BL_B_Cu`.
- `apply`: refetch footprints by ref, set `position = Vector2.from_xy_mm(x, y)` and `orientation = Angle.from_degrees(o)`, then `board.flip_items(...)` for those whose side differs, all inside one commit (or two if `FLIP_IN_COMMIT` is no). `update_items` is called once with every changed footprint. On exception: `drop_commit` and re-raise.

- [ ] **Step 1: Write failing tests** using small fake classes that mimic the kipy attributes used (`reference_field.text.value`, `position`, `orientation`, `layer`, `locked`), and a `FakeBoard` that records `begin_commit/update_items/push_commit/drop_commit` calls.

```python
def test_mixed_selection_classifies_prefix_and_markers(): ...
    # D1..D3, R1, H1 footprints + a shape -> 3 targets, markers labels include "R1","H1" and the shape
def test_locked_targets_skipped_and_reported(): ...
def test_math_y_up_maps_to_board_y_down():
    # plan placement px=10, py=10 with anchor (50, 50) -> fp.position == Vector2.from_xy_mm(60, 40)
def test_apply_single_commit_and_drop_on_error(): ...
    # update_items raises -> drop_commit called once, push_commit never
```

- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_board.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `.venv/bin/pytest -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: kipy board adapter with single-commit apply`

---

### Task 8: wx dialog with live preview, and the real `run.py`

**Files:**
- Create: `placer/ui_wx.py`
- Modify: `run.py` (replaces the spike)

**Interfaces:**
- Consumes: `REGISTRY`, `Options`, `plan_placements`, `BoardAdapter`, `settings`
- Produces: `run.py` CLI: no args → wx (Tk if `import wx` fails or `--tk` is passed and Task 9 exists). It connects with `KiCad()` using the env socket/token when launched by KiCad, or the default socket when run from a terminal.

Layout (form on the left, preview on the right; the frame isn't modal, so KiCad stays usable):
- **Top bar:** Pattern choice, prefix field, "Refresh from selection" button, and a status line like "24 to place · 2 locked skipped · marker: H1".
- **Pattern params:** generated from the `Param`s (`float` → `SpinCtrlDouble` step 0.1, `int` → `SpinCtrl`, `bool` → `CheckBox`, `choice` → `Choice`). The panel is rebuilt when the pattern changes, and each pattern keeps its own values.
- **Placement box:** anchor mode (with a marker dropdown when there's more than one marker; X/Y fields when manual), rotation, mirror X, reverse, index offset.
- **LED orientation box:** rot_mode, fixed angle, offset.
- **Side box:** side_mode, start-on-back.
- **Preview** (`wx.Panel`, `wx.GCDC`): auto-fit with a 10% margin and a "10 mm" scale bar. A faint path polyline joins consecutive points; a cross marks the anchor. Each point is a short tick showing its visual orientation, filled for front and hollow for back. Refs are labelled if "Show labels" is checked. Overlapping points are red. Colors come from `wx.SystemSettings` so dark mode works.
- **Buttons:** Apply (writes settings, calls `adapter.apply`, then refreshes so a second Apply stacks correctly), Close.
- Recompute on any change, debounced 100 ms with `wx.CallLater`.

- [ ] **Step 1:** Add a smoke test `tests/test_ui_wx_smoke.py`. It is skipped if `wx` can't create an App (headless). It builds the frame with a fake adapter that returns 30 targets, switches through every `REGISTRY` key, and asserts the preview's last plan has 30 placements each time.
- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_ui_wx_smoke.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `ui_wx.py` and `run.py`.
- [ ] **Step 4:** Run `.venv/bin/pytest -v`. Expected: PASS.
- [ ] **Step 5:** Manual check in KiCad on the scratch board: select 30 LEDs plus a circle drawn on User.1, and run the plugin. Go through every pattern and Apply each, then confirm one Ctrl+Z undoes it. Also check that the dialog stays open while you reselect on the board and press Refresh.
- [ ] **Step 6:** Commit `feat: wx placement dialog with live preview`

---

### Task 9 (only if Task 1 says wx is unavailable): Tk fallback

**Files:** Create `placer/ui_tk.py`, matching Task 8's layout with `tkinter`/`ttk` and a `Canvas` preview. `run.py --tk` forces it.

- [ ] **Step 1:** Write the same smoke test as Task 8, against Tk (skipped if there's no display).
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `.venv/bin/pytest -v`. Expected: PASS.
- [ ] **Step 5:** Run the same manual KiCad check as Task 8.
- [ ] **Step 6:** Commit.

---

### Task 10: README and cleanup

**Files:** Create `tools/led-pattern-placer/README.md` (install with `./install.sh`, the "drop a marker" workflow, a table of patterns and settings, known limits: no occlusion for the 3D torus; requires KiCad ≥ 10.0.6). Delete `SPIKE_NOTES.md` after moving its findings into the README's "Implementation notes".

- [ ] **Step 1:** Write the README and delete `SPIKE_NOTES.md`.
- [ ] **Step 2:** Run `.venv/bin/pytest -v`. Expected: all PASS.
- [ ] **Step 3:** Commit `docs: led-pattern-placer README`
