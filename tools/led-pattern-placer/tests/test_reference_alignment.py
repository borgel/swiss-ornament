"""Every placed LED must sit on the reference lines drawn for it (within simplify tolerance)."""
import math

import pytest

from placer.patterns import REGISTRY, defaults
from placer.placement import Options, Target, plan_placements, reference_polylines

# grid/phyllotaxis lines go through the LEDs by construction; the rest use guide curves
KEYS = list(REGISTRY)


def _dist(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _max_offset(plan):
    lines = reference_polylines(plan)
    return max(
        min(_dist((p.x, p.y), a, b) for line in lines for a, b in zip(line, line[1:])) for p in plan.placements
    )


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"rotation_deg": 33.0},
        {"mirror_x": True, "reverse": True, "index_offset": 3},
        {"anchor_mode": "first"},
        {"anchor_mode": "centroid"},
    ],
)
def test_leds_lie_on_reference_lines(key, extra):
    targets = [Target(f"D{i}", 100.0 + 3 * i, 80.0 - i, 0.0, "front") for i in range(1, 31)]
    opts = Options(key, defaults(key), **{"anchor_mode": "manual", "anchor_xy": (120.0, 100.0), **extra})
    plan = plan_placements(targets, opts)
    assert _max_offset(plan) < 0.05


@pytest.mark.parametrize("dist", ["crossings_auto", "crossings", "along_lines"])
@pytest.mark.parametrize("tilt,spin", [(20.0, 0.0), (35.0, 15.0), (-50.0, 200.0)])
def test_globe_leds_lie_on_wireframe(dist, tilt, spin):
    targets = [Target(f"D{i}", 0.0, 0.0, 0.0, "front") for i in range(1, 31)]
    params = {**defaults("globe"), "distribution": dist, "tilt": tilt, "spin": spin}
    plan = plan_placements(targets, Options("globe", params, anchor_mode="manual", anchor_xy=(120.0, 100.0)))
    assert _max_offset(plan) < 0.05
