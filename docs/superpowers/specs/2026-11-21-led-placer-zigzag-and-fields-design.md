# LED Pattern Placer: zigzag chaining and bulk field edits (short design)

Addendum to `2026-11-21-led-pattern-placer-design.md`. Approved in conversation 2026-11-21.

## Why

Addressable LEDs (SK6805-EC10 on the ornament) are daisy-chained DOUT -> DIN. On
row-based patterns the chain should snake row to row, and every LED on a row that runs
backwards should be turned 180 degrees so its data pins face along the chain, keeping
traces short. Separately, after placing 60 LEDs the user wants to tidy their fields in
bulk (e.g. hide the Value, move designators to Fab) instead of one by one.

## Goals

- **Zigzag** checkbox (common option, ordering section): "Zigzag (snake rows, flip
  reversed rows 180°)". Enabled only for patterns that have rows.
  - Grid: rows. Replaces Grid's own `serpentine` param. Old saved settings with
    `grid.serpentine = true` and pattern grid migrate to zigzag on.
  - Globe at crossings (auto-fit and my line counts): latitude rows (lat_first) or
    meridian columns (lon_first); alternate visible rows run backwards.
  - Globe along the lines, Torus (3D look): alternate runs (visible line segments) are
    walked backwards.
  - Concentric rings: alternate rings run the opposite way round.
  - Spirals, sunflower, golden: no rows; checkbox disabled.
- **Rotation with zigzag:** points on reversed rows carry a `flipped` flag.
  - Fixed / face outward / face inward: +180° for flipped points.
  - Follow path: the tangent already points along travel (patterns add 180° to a
    flipped point's tangent where it doesn't already reverse), nothing extra.
  - Keep current: order snakes but orientation is not touched (adding 180° on each
    Apply would toggle parts back and forth).
- **Reverse with zigzag:** every row's travel reverses, so all flags toggle (chain
  still follows travel). With zigzag off, Reverse behaves exactly as before.
- **Fields** section: one row each for Reference, Value, Footprint, Datasheet,
  Description (fields absent on a footprint are skipped).
  - Visibility: leave / show / hide.
  - Layer: leave / Silkscreen (side) / Fab (side) / User.Drawings / User.Comments /
    User.1..User.9. "(side)" resolves to F.* or B.* by the footprint's final side.
  - Applied only to the footprints being placed, inside the placement commit (one undo).
  - Persisted with the other options.

## Non-goals

Text size, position, upright-keeping, arbitrary user fields; zigzag for spirals.

## Approaches

- **Chosen: patterns mark their own rows.** Each row-capable pattern snakes its own
  order and sets `PathPoint.flipped`; placement applies +180°. Only the pattern knows
  where a projected, culled globe row starts and ends.
- Rejected: infer rows afterwards by clustering positions. Simpler plumbing, but breaks
  on curved/projected rows.
- Fields: in the Apply commit (chosen) vs a separate button; Apply keeps one undo step
  and one place where the board changes.

## Left to the builder

Widget layout and labels, the exact layer list order, test details. Verify on a live
board that `update_items` accepts changed field visibility/layer (kipy sends the whole
footprint, so it is expected to work).

## Addendum: center fields on the part (approved 2026-11-21)

The SK6805-EC10 library footprint puts its Reference 8.3 mm above the part, and Apply
keeps that offset. The Fields section gets a third column, **Position**: *leave* /
*center on part*. Centering sets the field's text anchor to the footprint origin
after the move/rotate, in the same commit; the text angle is left as is. Persisted
as `field_pos` alongside `field_vis` / `field_layer`.
