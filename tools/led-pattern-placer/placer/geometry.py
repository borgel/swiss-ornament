"""Path primitives: points with tangents, arc-length resampling, multi-path distribution."""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from typing import List, Sequence, Tuple

XY = Tuple[float, float]


@dataclass(frozen=True)
class PathPoint:
    """A point on a pattern path. mm, +Y up; tangent in degrees CCW from +X."""

    x: float
    y: float
    tangent_deg: float
    flipped: bool = False  # on a row that runs backwards (zigzag); +180 deg for fixed/radial rotation


def _segments(pts: Sequence[XY], closed: bool) -> List[Tuple[XY, XY]]:
    segs = list(zip(pts, pts[1:]))
    if closed and len(pts) > 1:
        segs.append((pts[-1], pts[0]))
    return segs


def polyline_length(pts: Sequence[XY], closed: bool) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in _segments(pts, closed))


def resample_polyline(pts: Sequence[XY], n: int, closed: bool) -> List[PathPoint]:
    """Return n points evenly spaced by arc length along the polyline.

    Open paths sample at L*(i+0.5)/n (so neighbouring paths never share an end
    point); closed paths sample at L*i/n starting from pts[0].
    """
    if n <= 0:
        return []
    segs = [s for s in _segments(pts, closed) if math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]) > 0]
    if not segs:
        x, y = pts[0] if pts else (0.0, 0.0)
        return [PathPoint(x, y, 0.0) for _ in range(n)]
    cum = [0.0]
    for a, b in segs:
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = cum[-1]
    out = []
    for i in range(n):
        s = total * i / n if closed else total * (i + 0.5) / n
        k = min(bisect.bisect_right(cum, s) - 1, len(segs) - 1)
        (ax, ay), (bx, by) = segs[k]
        seg_len = cum[k + 1] - cum[k]
        t = (s - cum[k]) / seg_len
        out.append(PathPoint(ax + (bx - ax) * t, ay + (by - ay) * t, math.degrees(math.atan2(by - ay, bx - ax))))
    return out


def allocate(weights: Sequence[float], n: int) -> List[int]:
    """Split integer n in proportion to weights (largest remainder; ties -> earlier).

    All-zero weights split evenly.
    """
    if not weights:
        return []
    total = sum(weights)
    if total <= 0:
        weights, total = [1.0] * len(weights), float(len(weights))
    quotas = [n * w / total for w in weights]
    counts = [int(q) for q in quotas]
    order = sorted(range(len(quotas)), key=lambda i: (-(quotas[i] - counts[i]), i))
    for i in order[: n - sum(counts)]:
        counts[i] += 1
    return counts


def distribute(polylines: Sequence[Tuple[Sequence[XY], bool]], n: int, zigzag: bool = False) -> List[PathPoint]:
    """Spread n points over several polylines in proportion to their lengths.

    Allocation uses largest remainder (ties go to the earlier polyline); output
    is concatenated in input order. With zigzag, odd-indexed polylines are walked
    backwards (closed ones from the same start point) and their points are flipped.
    """
    if n <= 0:
        return []
    lengths = [polyline_length(p, c) for p, c in polylines]
    total = sum(lengths)
    if total <= 0:
        return [PathPoint(0.0, 0.0, 0.0) for _ in range(n)]
    counts = allocate(lengths, n)
    out: List[PathPoint] = []
    for i, ((pts, closed), k) in enumerate(zip(polylines, counts)):
        if zigzag and i % 2 == 1:
            pts = list(pts)
            back = pts[:1] + pts[:0:-1] if closed else pts[::-1]
            out.extend(PathPoint(q.x, q.y, q.tangent_deg, True) for q in resample_polyline(back, k, closed))
        else:
            out.extend(resample_polyline(pts, k, closed))
    return out


def simplify_polyline(pts: Sequence[XY], tol: float) -> List[XY]:
    """Ramer–Douglas–Peucker: drop points within tol (mm) of the simplified line."""
    pts = list(pts)
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay), (bx, by) = pts[i], pts[j]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            if seg2 == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > best:
                best, idx = d, k
        if best > tol:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(pts, keep) if k]
