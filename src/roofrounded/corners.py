"""Round the convex corners of outlines, as Allo's roundness does to its own letters."""

from __future__ import annotations

import functools
import itertools
import math
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables._g_l_y_f import flagOnCurve, flagOverlapSimple
from fontTools.varLib.models import supportScalar

from roofsans.measure import flattened_contours
from roofsans.outline import Outline, Point
from roofsans.sampling import WantedSampler
from roofsans.variations import tuples_from_grid

AXES = ("wght", "ROND")
# Radius as a share of the ㅣ stem at ROND 0, 50 and 100 (normalized -1, 0, 1), as Allo:
# sharp, a radius of about 35% of the stem, and a half circle on a stem end.
ROUNDNESS = {-1.0: 0.0, 0.0: 0.35, 1.0: 0.5}
# Turns sharper than this count as corners; gentler joins stay as they are.
MIN_TURN = math.radians(30)
# The Hangul vowel ㅣ is one vertical stem; its width sets the radius at each weight.
REFERENCE = 0x3163
# A fillet takes at most this share of an edge, so two fillets on one edge keep a gap at
# every master and their ends cannot pass each other in between.
EDGE_SHARE = 0.45
# How far past a corner (and how far inside its edge) the exposure test looks for ink, and how
# far outside each edge (and around the corner) it looks for another stroke along the cut. Two units, not
# one: a line 1 unit off can graze another stroke's corner without crossing it (턢 at 1000).
PROBE_ALONG, PROBE_IN, PROBE_SIDE = 4.0, 1.0, 2.0
# Other ink the cut uncovers may stick out of the new curve by this much (a fraction of a pixel
# at any text size): the stem of ㄷ, flush with the bottom bar's left edge just short of the cut end.
POKE = 0.5
# Parameters for drawing the new curve, and each part of a curved edge, in straight lines.
_CURVE, _PART = np.linspace(0, 1, 33)[:, None], np.linspace(0, 1, 17)
# Between two masters strokes move in straight lines and can meet for a short stretch of
# weight (뗬 from 606 to 662; the shortest seen, 롄, 52 units), so exposure is checked this
# many times across the weight range: every 25 units.
BETWEEN = 24


# A flattened contour as numpy arrays: its points, the next point of each, and its bounds.
Poly = tuple[np.ndarray, np.ndarray, tuple[float, float, float, float]]


def _area(poly) -> float:
    p = np.asarray(poly, dtype=float).reshape(-1, 2)
    return float((np.roll(p[:, 0], 1) * p[:, 1] - p[:, 0] * np.roll(p[:, 1], 1)).sum()) / 2


def _winding(x: float, y: float, polys: Sequence[Poly]) -> int:
    w = 0
    for p, e, (x0, y0, x1, y1) in polys:
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            continue
        ay, by = p[:, 1], e[:, 1]
        c = (e[:, 0] - p[:, 0]) * (y - ay) - (x - p[:, 0]) * (by - ay)
        w += int(np.count_nonzero((ay <= y) & (y < by) & (c > 0))) - int(np.count_nonzero((by <= y) & (y < ay) & (c < 0)))
    return w


def _flat(o: Outline) -> list[Poly | None]:
    """Each contour flattened (None if it has no points)."""
    out = []
    for poly in flattened_contours(o):
        p = np.asarray(poly, dtype=float).reshape(-1, 2)
        out.append((p, np.roll(p, -1, axis=0), (*p.min(axis=0).tolist(), *p.max(axis=0).tolist())) if len(p) else None)
    return out


def _mid(a: Point, b: Point) -> Point:
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _quad(s: Point, c: Point, e: Point, t: float) -> Point:
    u = 1 - t
    return (u * u * s[0] + 2 * u * t * c[0] + t * t * e[0], u * u * s[1] + 2 * u * t * c[1] + t * t * e[1])


def _param(s: Point, c: Point, e: Point, r: float, from_end: bool) -> float:
    """The parameter of the point of the quadratic s-c-e that lies ``r`` (in a straight line)
    from its end, or from its start."""
    if r <= 0:
        return 1.0 if from_end else 0.0
    target, lo, hi = (e if from_end else s), 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if (math.dist(_quad(s, c, e, mid), target) > r) == from_end:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _sub_control(s: Point, c: Point, e: Point, u: float, v: float) -> Point:
    """The control point of the part of the quadratic s-c-e from parameter u to v."""
    a, b, w = (1 - u) * (1 - v), (1 - u) * v + u * (1 - v), u * v
    return (a * s[0] + b * c[0] + w * e[0], a * s[1] + b * c[1] + w * e[1])


class _Contour:
    """One contour's points, with the segments next to an on-curve point."""

    def __init__(self, pts: Sequence[Point], on: Sequence[bool]):
        self.pts, self.on, self.n = pts, on, len(pts)

    def at(self, j: int) -> Point:
        return self.pts[j % self.n]

    def is_on(self, j: int) -> bool:
        return self.on[j % self.n]

    def segment(self, j: int) -> tuple[Point, Point, Point]:
        """The quadratic (start, control, end) of the off-curve point j; an end between two
        off-curve points is their midpoint."""
        s = self.at(j - 1) if self.is_on(j - 1) else _mid(self.at(j - 1), self.at(j))
        e = self.at(j + 1) if self.is_on(j + 1) else _mid(self.at(j), self.at(j + 1))
        return s, self.at(j), e

    def edge_length(self, k: int, step: int) -> float:
        """The straight distance from the on-curve point k to the far end of its incoming
        (step -1) or outgoing (step 1) segment."""
        if self.is_on(k + step):
            return math.dist(self.at(k), self.at(k + step))
        s, _, e = self.segment(k + step)
        return math.dist(self.at(k), s if step < 0 else e)


def find_corners(
    o: Outline,
    reach: float = 0.0,
    sides: Sequence[int] | None = None,
    only: set[int] | None = None,
    flat: list[Poly | None] | None = None,
) -> list[int]:
    """Indices of on-curve points where the ink has a convex corner sharper than MIN_TURN.

    TrueType fills the right side of an outer contour, so a right turn is a convex corner;
    a glyph whose contours mostly run the other way (one mirrored before it was flattened)
    is read the other way round. ``sides`` gives the reading per contour instead (for a
    decomposed composite whose parts run different ways). Inner corners stay sharp, as in Allo.

    Roof's Hangul and Han overlap one contour per stroke. A stroke's corner that sits on or
    inside another stroke is no corner of the filled glyph; cutting it would notch a straight
    edge (the left side of ㄷ) or open a join. So a corner counts only when there is no ink
    just past it along either edge, and no other contour's ink just outside either edge as
    far as a cut of ``reach`` can go: cutting there would bite into a join or part two
    strokes that touch. ``only`` limits the search to those point indices; ``flat`` is the
    outline flattened by ``_flat``, when the caller has it.
    """
    boxed = _flat(o) if flat is None else flat
    polys = [b for b in boxed if b]
    if sides is None:
        side = 1 if sum(_area(b[0]) for b in polys) > 0 else -1
        sides = [side] * len(o.end_pts)
    pts, out, start = o.points, [], 0
    for c, end in enumerate(o.end_pts):
        n = end - start + 1
        contour = _Contour(pts[start : end + 1], [bool(f & flagOnCurve) for f in o.flags[start : end + 1]])
        others = [b for i, b in enumerate(boxed) if b and i != c]
        for k in range(n):
            if not contour.is_on(k) or (only is not None and start + k not in only):
                continue
            (px, py), (x, y), (nx, ny) = contour.at(k - 1), contour.at(k), contour.at(k + 1)
            ax, ay, bx, by = x - px, y - py, nx - x, ny - y
            la, lb = math.hypot(ax, ay), math.hypot(bx, by)
            if not la or not lb:
                continue
            if math.atan2(ax * by - ay * bx, ax * bx + ay * by) * sides[c] <= MIN_TURN:
                continue
            ax, ay, bx, by = ax / la, ay / la, bx / lb, by / lb
            past_in = (x + PROBE_ALONG * ax + PROBE_IN * bx, y + PROBE_ALONG * ay + PROBE_IN * by)
            past_out = (x - PROBE_ALONG * bx - PROBE_IN * ax, y - PROBE_ALONG * by - PROBE_IN * ay)
            if _winding(*past_in, polys) or _winding(*past_out, polys):
                continue
            if reach and others and _touches(contour, k, (ax, ay), (bx, by), reach, others):
                continue
            out.append(start + k)
        start = end + 1
    return out


def _crosses(p: Point, q: Point, a: np.ndarray, b: np.ndarray) -> bool:
    """Whether the segment p-q crosses an edge a[i]-b[i] of a polygon."""
    (px, py), (qx, qy) = p, q
    ax, ay, bx, by = a[:, 0], a[:, 1], b[:, 0], b[:, 1]
    apart = ((qx - px) * (ay - py) - (qy - py) * (ax - px) > 0) != ((qx - px) * (by - py) - (qy - py) * (bx - px) > 0)
    across = ((bx - ax) * (py - ay) - (by - ay) * (px - ax) > 0) != ((bx - ax) * (qy - ay) - (by - ay) * (qx - ax) > 0)
    return bool(np.any(apart & across))


def _touches(contour: _Contour, k: int, a: Point, b: Point, reach: float, others) -> bool:
    """Whether other ink lies just outside either edge of the corner k, as far as its cut can
    go, where the cut would part the two; or whether the cut would uncover other ink, which then
    sticks out of the rounded corner (the apex of a heavy `A`)."""
    x, y = contour.at(k)
    # The normals that point away from the ink: off the incoming edge away from the outgoing
    # one, and off the outgoing edge along the incoming direction.
    na = (-a[1], a[0]) if -a[1] * b[0] + a[0] * b[1] < 0 else (a[1], -a[0])
    nb = (-b[1], b[0]) if -b[1] * a[0] + b[0] * a[1] > 0 else (b[1], -b[0])
    # As far as round_corners cuts: the same length along both edges, capped by the shorter.
    length = min(reach, EDGE_SHARE * contour.edge_length(k, -1), EDGE_SHARE * contour.edge_length(k, 1))
    for (dx, dy), (mx, my) in (((-a[0], -a[1]), na), (b, nb)):
        # A line just outside the edge, from the corner to where the cut can end: other ink
        # holds its start or crosses it.
        p = (x + PROBE_SIDE * mx, y + PROBE_SIDE * my)
        q = (p[0] + length * dx, p[1] + length * dy)
        x0, x1, y0, y1 = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
        near = [o for o in others if o[2][0] <= x1 and o[2][2] >= x0 and o[2][1] <= y1 and o[2][3] >= y0]
        if near and (_winding(*p, near) or any(_crosses(p, q, pp, ee) for pp, ee, _ in near)):
            return True
    if not length:
        return False
    # Nor may the largest cut leave other ink more than POKE outside this stroke's new outline:
    # ink the sharp stroke covered would stick out of the new curve or be cut loose, and ink
    # within 2 units outside the removed edges would stand apart from a stroke it seemed to
    # touch, unless the cut moves the outline away from it by no more than POKE. The cut follows
    # each segment as drawn, as round_corners cuts it (`_side`); where the new curve passes
    # outside a curved edge, it covers more, not less. The ink farthest outside is at one of its
    # points, where it crosses the removed edges, or at the point of an edge nearest to them.
    sa, ia = _side(contour, k, -1, length)
    sb, ib = _side(contour, k, 1, length)
    corner, e0, e1 = sa[0], sa[ia], sb[ib]
    t = _CURVE
    curve = (1 - t) ** 2 * e0 + 2 * t * (1 - t) * corner + t**2 * e1
    cut = np.concatenate((sa[ia::-1], sb[1 : ib + 1]))
    sharp = np.concatenate((sa[::-1], sb[1:]))
    new = np.concatenate((sa[: ia - 1 : -1], curve[1:-1], sb[ib:]))
    lo = np.minimum(cut.min(axis=0), curve.min(axis=0)) - PROBE_SIDE
    hi = np.maximum(cut.max(axis=0), curve.max(axis=0)) + PROBE_SIDE
    near = [o for o in others if o[2][0] <= hi[0] and o[2][2] >= lo[0] and o[2][1] <= hi[1] and o[2][3] >= lo[1]]
    if not near:
        return False
    # The other contours' edges that reach those bounds, each with its start point.
    pp, ee = np.concatenate([o[0] for o in near]), np.concatenate([o[1] for o in near])
    lo2, hi2 = np.minimum(pp, ee), np.maximum(pp, ee)
    keep = (lo2[:, 0] <= hi[0]) & (hi2[:, 0] >= lo[0]) & (lo2[:, 1] <= hi[1]) & (hi2[:, 1] >= lo[1])
    pp, ee = pp[keep], ee[keep]
    close, d = _nearest(cut, pp, ee)
    pts = np.concatenate((pp, _cross_points(cut[:-1], cut[1:], pp, ee), close[d <= PROBE_SIDE]))
    # Outward is a quarter turn from the direction of the contour, to the side the corner turns from.
    out = 1.0 if a[0] * b[1] - a[1] * b[0] < 0 else -1.0
    after = _signed(pts, new, out)
    pts, after = pts[after > POKE], after[after > POKE]
    if not len(pts):
        return False
    before = _signed(pts, sharp, out)
    by_cut = _nearest(pts, cut[:-1], cut[1:])[1].min(axis=1) <= PROBE_SIDE
    return bool(np.any((before <= 0) | (by_cut & (after - before > POKE))))


def _cut(contour: _Contour, k: int, step: int, r: float) -> tuple[Point, float | None]:
    """Where a cut of ``r`` from the corner k ends on its incoming (step -1) or outgoing (step 1)
    segment: the point, and its parameter on that segment's quadratic (None on a line)."""
    p = contour.at(k)
    if contour.is_on(k + step):
        q = contour.at(k + step)
        d = math.dist(p, q)
        return ((p[0] + (q[0] - p[0]) * r / d, p[1] + (q[1] - p[1]) * r / d) if d else p), None
    s, c, e = contour.segment(k + step)
    t = _param(s, c, e, r, from_end=step < 0)
    return _quad(s, c, e, t), t


def _side(contour: _Contour, k: int, step: int, r: float) -> tuple[np.ndarray, int]:
    """The incoming (step -1) or outgoing (step 1) segment of the corner k as drawn, from the
    corner to its far end (a curve cut into lines), and the index of the cut of ``r`` in it."""
    cut, t = _cut(contour, k, step, r)
    if t is None:
        return np.array((contour.at(k), cut, contour.at(k + step))), 1
    s, c, e = (np.array(p) for p in contour.segment(k + step))
    corner, far = (1.0, 0.0) if step < 0 else (0.0, 1.0)
    u = np.concatenate((corner + (t - corner) * _PART, t + (far - t) * _PART[1:]))[:, None]
    return (1 - u) ** 2 * s + 2 * u * (1 - u) * c + u**2 * e, 16


def _cross_points(p: np.ndarray, q: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The points where the segments p[i]-q[i] cross the segments a[j]-b[j]."""
    r, s, w = (q - p)[:, None], (b - a)[None], a[None] - p[:, None]
    den = r[..., 0] * s[..., 1] - r[..., 1] * s[..., 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (w[..., 0] * s[..., 1] - w[..., 1] * s[..., 0]) / den
        u = (w[..., 0] * r[..., 1] - w[..., 1] * r[..., 0]) / den
    hit = (den != 0) & (t > 0) & (t < 1) & (u > 0) & (u < 1)
    i, j = np.nonzero(hit)
    return p[i] + t[i, j, None] * r[i, 0]


def _nearest(pts: np.ndarray, a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each point and each segment a[i]-b[i]: the segment's point nearest to it, and the distance."""
    d = b - a
    t = np.clip(((pts[:, None, :] - a) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-12), 0, 1)
    near = a + t[..., None] * d
    return near, np.linalg.norm(pts[:, None, :] - near, axis=-1)


def _signed(pts: np.ndarray, line: np.ndarray, out: float) -> np.ndarray:
    """Each point's distance from the polyline ``line`` (drawn along the contour), positive on the
    side a quarter turn ``out`` (1 or -1, counterclockwise first) from its direction. Where the
    nearest point is a point of the line, the side is read against both segments' normals added
    (a point straight past the corner, on the line of one edge, is outside)."""
    seg = line[1:] - line[:-1]
    normal = out * np.stack((-seg[:, 1], seg[:, 0]), axis=1) / np.maximum(np.hypot(seg[:, 0], seg[:, 1]), 1e-12)[:, None]
    joint = np.concatenate((normal[:1], normal[:-1] + normal[1:], normal[-1:]))
    near, d = _nearest(pts, line[:-1], line[1:])
    i, j = np.arange(len(pts)), d.argmin(axis=1)
    q = near[i, j]
    n = np.where(np.isclose(q, line[j]).all(axis=1)[:, None], joint[j], normal[j])
    n = np.where(np.isclose(q, line[j + 1]).all(axis=1)[:, None], joint[j + 1], n)
    side = ((pts - q) * n).sum(axis=1)
    return np.where(side > 0, d[i, j], -d[i, j])


def round_corners(o: Outline, corners: Sequence[int], radius: float) -> Outline:
    """Replace each corner point P with an on-curve point, P as the off-curve control, and
    another on-curve point, each ``r`` (in a straight line) along one edge from P. ``r`` is
    ``radius`` or 45% of the shorter edge, so neighboring corners never cross.

    A curved edge is cut along the curve: its control point moves to that of the part that
    stays, so the rest of the curve keeps its shape. A curve end between two off-curve points
    is then written out as an on-curve point, so the curve before it keeps its shape too.
    """
    pts, todo = o.points, set(corners)
    coords, flags, end_pts, start = [], [], [], 0
    for end in o.end_pts:
        n = end - start + 1
        contour = _Contour(pts[start : end + 1], [bool(f & flagOnCurve) for f in o.flags[start : end + 1]])
        cuts: dict[tuple[int, int], Point] = {}
        trims: dict[int, list[float]] = {}  # off-curve index -> [u, v], the part that stays
        for k in range(n):
            if start + k not in todo:
                continue
            r = min(radius, EDGE_SHARE * contour.edge_length(k, -1), EDGE_SHARE * contour.edge_length(k, 1))
            for step in (-1, 1):
                cuts[(k, step)], t = _cut(contour, k, step, r)
                if t is not None:
                    trims.setdefault((k + step) % n, [0.0, 1.0])[0 if step > 0 else 1] = t
        for k in range(n):
            x, y = contour.at(k)
            if (k, -1) in cuts:
                coords += [cuts[(k, -1)], (x, y), cuts[(k, 1)]]
                flags += [1, 0, 1]
            elif contour.is_on(k):
                coords.append((x, y))
                flags.append(1)
            else:
                coords.append(_sub_control(*contour.segment(k), *trims[k]) if k in trims else (x, y))
                flags.append(0)
                if not contour.is_on(k + 1) and (k in trims or (k + 1) % n in trims):
                    coords.append(_mid(contour.at(k), contour.at(k + 1)))
                    flags.append(1)
        end_pts.append(len(coords) - 1)
        start = end + 1
    if o.flags and o.flags[0] & flagOverlapSimple:
        flags[0] |= flagOverlapSimple
    return Outline(coords + list(o.coords[-4:]), end_pts, flags)


def round_masters(
    masters: Mapping[float, Outline], corners: Sequence[int], radius_at: Callable[[float], float]
) -> dict[float, Outline]:
    """Round every master at ``corners`` (found on the default one), so all keep the same points.

    Masters with the same points get the same result, so a held weight range (Pretendard's
    Han from 930 to 1000) stays held.
    """
    done: dict[tuple, Outline] = {}
    out = {}
    for t in sorted(masters):
        key = tuple((round(x, 3), round(y, 3)) for x, y in masters[t].coords)
        if key not in done:
            done[key] = round_corners(masters[t], corners, radius_at(t))
        out[t] = done[key]
    return out


class RoundSampler(WantedSampler):
    """Outlines at normalized (wght, ROND) locations of a font with both axes."""

    def _scalar(self, support: dict, loc) -> float:
        return supportScalar(loc if isinstance(loc, dict) else {"wght": loc}, support)

    def outline_at(self, name: str, norm: float, rond: float = 0.0) -> Outline:
        return self._outline(name, {"wght": norm, "ROND": rond})


def master_locations(tvs) -> list[float]:
    """Every weight where a glyph with these gvar tuples has a breakpoint."""
    locs = {0.0, 1.0}
    for tv in tvs:
        locs |= {v for v in tv.axes.get("wght", ()) if v >= 0}
    return sorted(locs)


def _neighbors(o: Outline, i: int) -> tuple[int, int]:
    start = 0
    for end in o.end_pts:
        if i <= end:
            n = end - start + 1
            return start + (i - start - 1) % n, start + (i - start + 1) % n
        start = end + 1
    raise IndexError(i)


def _between(masters: Mapping[float, Outline], flats: Mapping[float, list[Poly | None]]):
    """The outlines between neighboring masters (linear in between), at most 1/BETWEEN of the
    weight range apart and at least 4 steps per interval, each with the heavier master's weight and
    its flattening (each curve is cut into a fixed number of lines, so it is linear too). The
    bounds of a contour are those of both masters together, which hold it all the way."""
    locs = sorted(masters)
    for a, b in zip(locs, locs[1:]):
        lo, hi = masters[a], masters[b]
        moves = [
            None if p is None else (p[0], q[0] - p[0], p[1], q[1] - p[1], (*map(min, p[2][:2], q[2][:2]), *map(max, p[2][2:], q[2][2:])))
            for p, q in zip(flats[a], flats[b])
        ]
        n = max(4, math.ceil((b - a) * BETWEEN))
        for i in range(1, n):
            u = i / n
            coords = [(x0 + (x1 - x0) * u, y0 + (y1 - y0) * u) for (x0, y0), (x1, y1) in zip(lo.coords, hi.coords)]
            flat = [None if m is None else (m[0] + m[1] * u, m[2] + m[3] * u, m[4]) for m in moves]
            yield b, Outline(coords, lo.end_pts, lo.flags), flat


def pick_corners(
    masters: Mapping[float, Outline],
    reach_at: Callable[[float], float] | None = None,
    sides: Sequence[int] | None = None,
) -> list[int]:
    """The convex corners exposed at every master and all along the way between them,
    whose two edges stay at least a unit long at every master. A corner that runs into
    another stroke at some weight would open that join; where an edge vanishes there is
    nothing to round, and its collapsed fillets fold over by rounding error. ``reach_at``
    gives the largest cut at each weight (see ``find_corners``)."""
    reach_at = reach_at or (lambda t: 0.0)
    flats = {t: _flat(o) for t, o in masters.items()}
    if sides is None:
        side = 1 if sum(_area(p[0]) for p in flats[0.0] if p) > 0 else -1
        sides = [side] * len(masters[0.0].end_pts)
    exposed = None
    for t, o, flat in itertools.chain(((t, o, flats[t]) for t, o in masters.items()), _between(masters, flats)):
        exposed = set(find_corners(o, reach_at(t), sides, exposed, flat))
        if not exposed:
            break
    pts = {t: o.points for t, o in masters.items()}
    return [
        i
        for i in sorted(exposed)
        if all(math.dist(p[i], p[j]) >= 1.0 for p in pts.values() for j in _neighbors(masters[0.0], i))
    ]


def radius_function(font: TTFont, roundness: float) -> Callable[[float], float]:
    sampler = WantedSampler(font)
    name = font.getBestCmap()[REFERENCE]
    lo, hi = (sampler.outline(name, w).bounds() for w in (400, 1000))
    s0, s1 = lo[2] - lo[0], hi[2] - hi[0]
    return lambda t: roundness * (s0 + (s1 - s0) * t)


def _tree(glyf, name: str) -> list[str]:
    """``name`` and every glyph its components use, at any depth."""
    return [name, *(n for c in glyf[name].components for n in _tree(glyf, c.glyphName))] if glyf[name].isComposite() else [name]


def _leaves(glyf, name: str) -> list[str]:
    """The simple glyphs a composite draws, in its contour order."""
    return [n for n in _tree(glyf, name) if not glyf[n].isComposite() and glyf[n].numberOfContours > 0]


def plan(font: TTFont, sampler: WantedSampler, name: str, reach_at: Callable[[float], float]):
    """(weight masters, corners, per-contour sides) of a glyph drawn by itself; a composite is
    decomposed, each part read by its own winding."""
    glyf, gvar = font["glyf"], font["gvar"].variations
    locs = sorted({t for n in _tree(glyf, name) for t in master_locations(gvar.get(n, []))})
    masters = {t: sampler.outline_at(name, t) for t in locs}
    sides = None
    if glyf[name].isComposite():
        flat, sides, i = flattened_contours(masters[0.0]), [], 0
        for leaf in _leaves(glyf, name):
            count = glyf[leaf].numberOfContours
            sides += [1 if sum(_area(p) for p in flat[i : i + count]) > 0 else -1] * count
            i += count
    return masters, pick_corners(masters, reach_at, sides), sides


def round_font(font: TTFont) -> int:
    """Round the convex corners of every simple glyph at each ROND master; return how many
    changed. At ROND 0 the new points sit on the corner, so the glyph keeps its sharp shape.

    Composite glyphs follow their rounded components, unless a part covers or touches
    another part's corner (a cedilla that meets the stem of ḩ at heavy weights): such a
    composite is decomposed and rounded as one glyph, so that join stays as Roof Sans draws it.
    """
    radii = {r: radius_function(font, k) for r, k in ROUNDNESS.items()}
    sampler = WantedSampler(font)
    glyf, gvar, hmtx = font["glyf"], font["gvar"].variations, font["hmtx"].metrics
    plans = {}
    for name in font.getGlyphOrder():
        if not glyf[name].isComposite() and glyf[name].numberOfContours > 0:
            plans[name] = plan(font, sampler, name, radii[1.0])

    def drawn(name: str) -> tuple[list[int], int]:
        """The corners a glyph is drawn with, as indices into its decomposed points, and how
        many points it has; a composite that stays one draws its components' corners."""
        if name in plans:
            return plans[name][1], len(plans[name][0][0.0].points)
        corners, count = [], 0
        for c in glyf[name].components if glyf[name].isComposite() else ():
            cs, n = drawn(c.glyphName)
            corners += [count + i for i in cs]
            count += n
        return corners, count

    @functools.cache
    def depth(name: str) -> int:
        g = glyf[name]
        return 1 + max(depth(c.glyphName) for c in g.components) if g.isComposite() else 0

    # Components first, so a composite that only places a decomposed one stays a composite.
    for name in sorted((n for n in font.getGlyphOrder() if glyf[n].isComposite()), key=depth):
        masters, corners, sides = plan(font, sampler, name, radii[1.0])
        if corners != drawn(name)[0]:
            plans[name] = masters, corners, sides
    changed = 0
    for name, (masters, corners, _) in plans.items():
        composite = glyf[name].isComposite()
        # A decomposed composite is written out even when it keeps every corner sharp.
        if not corners and not composite:
            continue
        grid = {
            (t, r): o
            for r, radius_at in radii.items()
            for t, o in round_masters(masters, corners, radius_at).items()
        }
        coords = {k: list(o.coords) for k, o in grid.items()}
        # Only the stored default is rounded; the deltas round themselves, so the phantom
        # points (the advance) keep their deltas exactly.
        coords[(0.0, 0.0)] = [(otRound(x), otRound(y)) for x, y in coords[(0.0, 0.0)]]
        new = grid[(0.0, 0.0)]
        glyf[name] = Outline(coords[(0.0, 0.0)], new.end_pts, new.flags).to_glyph()
        tvs = tuples_from_grid(coords, new.end_pts, AXES)
        if composite:
            # The advance keeps the composite's own tuples: on the union of its parts' masters
            # the deltas are rounded at extra masters, and advances in between move by a unit (Ơ).
            n = len(new.points)
            for tv in tvs:
                tv.coordinates[n:] = [None] * 4
            tvs = [tv for tv in tvs if any(c is not None for c in tv.coordinates)]
            tvs += [TupleVariation(tv.axes, [None] * n + list(tv.coordinates[-4:])) for tv in gvar.get(name, []) if any(d != (0, 0) for d in tv.coordinates[-4:])]
        gvar[name] = tvs
        hmtx[name] = (hmtx[name][0], glyf[name].xMin)
        changed += 1
    return changed
