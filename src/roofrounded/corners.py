"""Round the convex corners of outlines, as Allo's roundness does to its own letters."""

from __future__ import annotations

import functools
import math
from collections.abc import Callable, Collection, Mapping, Sequence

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
# A corner whose largest cut would touch other ink is cut only as far as it can go without; a cut
# shorter than this at every master is not worth two points, so the corner stays sharp.
MIN_CUT = 2.0
# Halvings in the search for that shorter cut: to within 1/128 of the largest (1.4 units at 1000).
CUT_STEPS = 7
# Between two weight masters the font moves every point in a straight line, but the end of a cut
# that grows from nothing, or of one along an edge that turns, bends away from that line (U+02F6
# sticks out of Roof Sans by 10 units between 850 and 1000). Where the line puts a cut end more
# than this far outside the sharp outline, `plan` adds a master halfway, at most DRIFT_ROUNDS
# times over.
MAX_STICK = 2.0
DRIFT_ROUNDS = 3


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
    reach: float | Mapping[int, float] = 0.0,
    sides: Sequence[int] | None = None,
    only: set[int] | None = None,
    flat: list[Poly | None] | None = None,
) -> dict[int, float]:
    """On-curve points where the ink has a convex corner sharper than MIN_TURN, each with the
    longest cut, up to ``reach``, that it can take.

    TrueType fills the right side of an outer contour, so a right turn is a convex corner;
    a glyph whose contours mostly run the other way (one mirrored before it was flattened)
    is read the other way round. ``sides`` gives the reading per contour instead (for a
    decomposed composite whose parts run different ways). Inner corners stay sharp, as in Allo.

    Roof's Hangul and Han overlap one contour per stroke. A stroke's corner that sits on or
    inside another stroke is no corner of the filled glyph; cutting it would notch a straight
    edge (the left side of ㄷ) or open a join. So a corner counts only when there is no ink
    just past it along either edge. Its cut must stop short of other contours' ink just outside
    either edge, where cutting would bite into a join or part two strokes that touch
    (`_touches`): each corner maps to ``reach`` (per corner when it is a mapping), or to the
    longest shorter cut that touches nothing, and a corner that cannot be cut at all is left
    out. ``only`` limits the search to those point indices; ``flat`` is the outline flattened
    by ``_flat``, when the caller has it.
    """
    boxed = _flat(o) if flat is None else flat
    polys = [b for b in boxed if b]
    if sides is None:
        side = 1 if sum(_area(b[0]) for b in polys) > 0 else -1
        sides = [side] * len(o.end_pts)
    pts, out, start = o.points, {}, 0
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
            want = reach.get(start + k, 0.0) if isinstance(reach, Mapping) else reach
            cut = _longest_cut(contour, k, (ax, ay), (bx, by), want, others) if want and others else want
            if want and not cut:
                continue
            out[start + k] = cut
        start = end + 1
    return out


def _longest_cut(contour: _Contour, k: int, a: Point, b: Point, reach: float, others) -> float:
    """``reach`` if the corner k can be cut that far without touching other ink (`_touches`);
    otherwise the longest shorter cut that can, found by halving, or 0."""
    if not _touches(contour, k, a, b, reach, others):
        return reach
    lo, hi = 0.0, min(reach, EDGE_SHARE * contour.edge_length(k, -1), EDGE_SHARE * contour.edge_length(k, 1))
    for _ in range(CUT_STEPS):
        mid = (lo + hi) / 2
        if _touches(contour, k, a, b, mid, others):
            hi = mid
        else:
            lo = mid
    return lo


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


def round_corners(o: Outline, corners: Sequence[int], radius: float, caps: Mapping[int, float] | None = None) -> Outline:
    """Replace each corner point P with an on-curve point, P as the off-curve control, and
    another on-curve point, each ``r`` (in a straight line) along one edge from P. ``r`` is
    ``radius``, at most the corner's cap in ``caps`` (where its cut must stop short of other
    ink), and at most 45% of the shorter edge, so neighboring corners never cross.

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
            if caps is not None:
                r = min(r, caps[start + k])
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
    masters: Mapping[float, Outline],
    corners: Sequence[int],
    radius_at: Callable[[float], float],
    caps: Mapping[float, Mapping[int, float]] | None = None,
    locs: Collection[float] | None = None,
) -> dict[float, Outline]:
    """Round every master at ``corners`` (found on the default one), each cut no longer than its
    cap at that master in ``caps``, so all keep the same points.

    Masters with the same points get the same result, so a held weight range (Pretendard's
    Han from 930 to 1000) stays held.

    At a master outside ``locs`` (one that ``plan`` added), only the points of cuts shorter there
    than on the straight line between the masters next to it in ``locs``, and the cut ends that
    line would put more than MAX_STICK outside the sharp outline (`_stray`), keep their place;
    every other point takes that line, so it needs no delta (``gvar_tuples``).
    """
    done: dict[tuple, Outline] = {}
    out = {}
    for t in sorted(masters):
        key = tuple((round(x, 3), round(y, 3)) for x, y in masters[t].coords)
        if key not in done:
            done[key] = round_corners(masters[t], corners, radius_at(t), None if caps is None else caps[t])
        out[t] = done[key]
    for t in out if locs is not None else ():
        if t in locs:
            continue
        a, b = max(s for s in locs if s < t), min(s for s in locs if s > t)
        u, o = (t - a) / (b - a), out[t]
        line = round_corners(masters[t], corners, radius_at(t), {i: (1 - u) * caps[a][i] + u * caps[b][i] for i in corners})
        ruled = [((1 - u) * pa[0] + u * pb[0], (1 - u) * pa[1] + u * pb[1]) for pa, pb in zip(out[a].coords, out[b].coords)]
        keep = _stray(o, ruled, masters[t])
        coords = [p if p != q or i in keep else m for i, (p, q, m) in enumerate(zip(o.coords, line.coords, ruled))]
        out[t] = Outline(coords, o.end_pts, o.flags)
    return out


def caps_at(caps: Mapping[float, Mapping[int, float]], t: float) -> dict[int, float]:
    """Each corner's cap at the weight ``t``, interpolated between the masters around it."""
    locs = sorted(caps)
    b = next((i for i, x in enumerate(locs) if x >= t), len(locs) - 1)
    a = max(b - 1, 0)
    u = 0.0 if locs[b] == locs[a] else min(max((t - locs[a]) / (locs[b] - locs[a]), 0.0), 1.0)
    return {i: (1 - u) * c + u * caps[locs[b]][i] for i, c in caps[locs[a]].items()}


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


def own_masters(font: TTFont, name: str) -> list[float]:
    """The weights where Roof Sans has a master for ``name`` or a glyph it draws."""
    glyf, gvar = font["glyf"], font["gvar"].variations
    return sorted({t for n in _tree(glyf, name) for t in master_locations(gvar.get(n, []))})


def _neighbors(o: Outline, i: int) -> tuple[int, int]:
    start = 0
    for end in o.end_pts:
        if i <= end:
            n = end - start + 1
            return start + (i - start - 1) % n, start + (i - start + 1) % n
        start = end + 1
    raise IndexError(i)


def _between(masters: Mapping[float, Outline], flats: Mapping[float, list[Poly | None]]):
    """The outlines between neighboring masters a and b (linear in between), at most 1/BETWEEN of
    the weight range apart and at least 4 steps per interval, each as (a, b, u, outline,
    flattening) with u its share of the way from a to b (each curve is cut into a fixed number of
    lines, so the flattening is linear too). The bounds of a contour are those of both masters
    together, which hold it all the way."""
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
            yield a, b, u, Outline(coords, lo.end_pts, lo.flags), flat


def pick_corners(
    masters: Mapping[float, Outline],
    reach_at: Callable[[float], float],
    sides: Sequence[int] | None = None,
) -> tuple[list[int], dict[float, dict[int, float]], list[float]]:
    """The convex corners to round, the longest cut each may take at each master, and the
    weights between masters where a master would let a corner fade out before it runs into
    another stroke.

    At each master a corner may take the largest cut, ``reach_at``, or the longest shorter one
    that touches no other ink (`find_corners`); where it is hidden, none. Between two masters
    the font moves the cut points in straight lines, so where the cut in between would touch
    other ink, or the corner runs into another stroke, the cuts at both masters shrink by the
    same share until it fits (to nothing where the corner is hidden). A corner is rounded if it
    keeps a cut of MIN_CUT at some master and its two edges stay at least a unit long at every
    master: where an edge vanishes there is nothing to round, and its collapsed fillets fold
    over by rounding error.

    Where a corner meets another stroke between two masters, a master at the last weight
    checked before the meeting (or the first after it) would let the cut shrink to nothing
    there and keep its size at the master on the far side; each such corner names its own, and
    the caller adds those masters and picks again."""
    flats = {t: _flat(o) for t, o in masters.items()}
    if sides is None:
        side = 1 if sum(_area(p[0]) for p in flats[0.0] if p) > 0 else -1
        sides = [side] * len(masters[0.0].end_pts)
    first = {t: {i: c for i, c in find_corners(o, reach_at(t), sides, None, flats[t]).items() if c >= MIN_CUT} for t, o in masters.items()}
    caps = {t: dict(c) for t, c in first.items()}
    met: dict[tuple[float, float, int], list[float]] = {}
    for a, b, u, o, flat in _between(masters, flats):
        want = {i: (1 - u) * first[a].get(i, 0.0) + u * first[b].get(i, 0.0) for i in first[a].keys() | first[b].keys()}
        got = find_corners(o, want, sides, set(want), flat)
        for i, w in want.items():
            g, line = got.get(i, 0.0), (1 - u) * caps[a].get(i, 0.0) + u * caps[b].get(i, 0.0)
            if not g:
                met.setdefault((a, b, i), []).append(u)
            if line > g:
                for t in (a, b):
                    if i in caps[t]:
                        caps[t][i] *= g / line
    # Each corner gets its own master; one shared master per interval faded later corners out too
    # soon (sharp at 700 in 134 of 465 dense glyphs, 82 with their own, for 6.7% more gvar data).
    breaks = set()
    for (a, b, i), us in met.items():
        n = max(4, math.ceil((b - a) * BETWEEN))
        steps = sorted(round(u * n) for u in us)
        if first[a].get(i) and steps[0] > 1:
            breaks.add(a + (b - a) * (steps[0] - 1) / n)
        if first[b].get(i) and steps[-1] < n - 1:
            breaks.add(a + (b - a) * (steps[-1] + 1) / n)
    pts = {t: o.points for t, o in masters.items()}
    corners = [
        i
        for i in sorted(set().union(*caps.values()))
        if max(c.get(i, 0.0) for c in caps.values()) >= MIN_CUT
        and all(math.dist(p[i], p[j]) >= 1.0 for p in pts.values() for j in _neighbors(masters[0.0], i))
    ]
    return corners, {t: {i: caps[t].get(i, 0.0) for i in corners} for t in masters}, sorted(breaks)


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


def _drifts(
    masters: Mapping[float, Outline],
    rounded: Mapping[float, Outline],
    corners: Sequence[int],
    caps: Mapping[float, Mapping[int, float]],
    radius_at: Callable[[float], float],
) -> list[float]:
    """The middle of each interval between masters where the font, moving the ``rounded`` points
    in straight lines, puts a cut end more than MAX_STICK outside the sharp outline."""
    locs, out = sorted(masters), []
    for a, b in zip(locs, locs[1:]):
        t = (a + b) / 2
        src = Outline([_mid(p, q) for p, q in zip(masters[a].coords, masters[b].coords)], masters[a].end_pts, masters[a].flags)
        want = round_corners(src, corners, radius_at(t), caps_at(caps, t))
        if _stray(want, [_mid(q, r) for q, r in zip(rounded[a].coords, rounded[b].coords)], src):
            out.append(t)
    return out


def _stray(rounded: Outline, line: Sequence[Point], sharp: Outline) -> set[int]:
    """The on-curve points of ``rounded`` that, moved to ``line``, sit more than MAX_STICK outside
    the ink of ``sharp``."""
    far = [i for i, (p, m, f) in enumerate(zip(rounded.coords, line, rounded.flags)) if f & flagOnCurve and math.dist(p, m) > MAX_STICK]
    polys = [b for b in _flat(sharp) if b] if far else []
    return {
        i
        for i in far
        if not _winding(*line[i], polys) and min(float(_nearest(np.array([line[i]]), p, e)[1].min()) for p, e, _ in polys) > MAX_STICK
    }


def plan(font: TTFont, sampler: WantedSampler, name: str, reach_at: Callable[[float], float]):
    """(weight masters, corners, per-contour sides, caps per master) of a glyph drawn by itself;
    a composite is decomposed, each part read by its own winding."""
    glyf, locs = font["glyf"], own_masters(font, name)
    masters = {t: sampler.outline_at(name, t) for t in locs}
    sides = None
    if glyf[name].isComposite():
        flat, sides, i = flattened_contours(masters[0.0]), [], 0
        for leaf in _leaves(glyf, name):
            count = glyf[leaf].numberOfContours
            sides += [1 if sum(_area(p) for p in flat[i : i + count]) > 0 else -1] * count
            i += count
    corners, caps, breaks = pick_corners(masters, reach_at, sides)
    if breaks:
        masters = dict(sorted({**masters, **{t: sampler.outline_at(name, t) for t in breaks}}.items()))
        corners, caps, _ = pick_corners(masters, reach_at, sides)
        # A cut at an added master may be shorter than the straight line between the glyph's own
        # masters gives it, never longer: then only the cuts that fade get deltas there.
        for t in breaks:
            a, b = max(s for s in locs if s < t), min(s for s in locs if s > t)
            u = (t - a) / (b - a)
            caps[t] = {i: min(c, (1 - u) * caps[a][i] + u * caps[b][i]) for i, c in caps[t].items()}
    # Where the straight line strays from the rounding, a master halfway with the cuts on that line.
    for _ in range(DRIFT_ROUNDS if corners else 0):
        more = _drifts(masters, round_masters(masters, corners, reach_at, caps, locs), corners, caps, reach_at)
        if not more:
            break
        caps.update({t: caps_at(caps, t) for t in more})
        masters = dict(sorted({**masters, **{t: sampler.outline_at(name, t) for t in more}}.items()))
    return masters, corners, sides, caps


def gvar_tuples(coords: Mapping[tuple[float, float], list[Point]], end_pts: list[int], locs: Collection[float]) -> list[TupleVariation]:
    """Tuples that reproduce ``coords`` on (wght, ROND). A weight master outside ``locs`` (one that
    ``plan`` added) is stored as its offset from the straight line between its neighbors in
    ``locs``, in a tuple that reaches only to the masters next to it, so only points that leave
    that line get deltas there: VariationModel alone would give every point that moves a delta."""
    tvs = tuples_from_grid({k: c for k, c in coords.items() if k[0] in locs}, end_pts, AXES)
    base, knots = coords[(0.0, 0.0)], sorted({t for t, _ in coords})
    for k, t in enumerate(knots):
        if t in locs:
            continue
        a, b = max(s for s in locs if s < t), min(s for s in locs if s > t)
        u, off = (t - a) / (b - a), {}
        for r in {r for _, r in coords}:
            off[0.0, r] = base
            off[1.0, r] = [
                (p[0] + x - (1 - u) * xa - u * xb, p[1] + y - (1 - u) * ya - u * yb)
                for p, (x, y), (xa, ya), (xb, yb) in zip(base, coords[t, r], coords[a, r], coords[b, r])
            ]
        # Every tuple of this grid is at wght 1 (the offsets are nothing at 0); move it to t.
        for tv in tuples_from_grid(off, end_pts, AXES):
            tv.axes["wght"] = (knots[k - 1], t, knots[k + 1])
            tvs.append(tv)
    return tvs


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

    def drawn(name: str) -> tuple[dict[int, tuple[Mapping, int]], int]:
        """The corners a glyph is drawn with, as indices into its decomposed points, each with the
        caps of the glyph that rounds it and its index there, and how many points it has; a
        composite that stays one draws its components' corners."""
        if name in plans:
            masters, corners, _, caps = plans[name]
            return {i: (caps, i) for i in corners}, len(masters[0.0].points)
        out, count = {}, 0
        for c in glyf[name].components if glyf[name].isComposite() else ():
            parts, n = drawn(c.glyphName)
            out.update((count + i, v) for i, v in parts.items())
            count += n
        return out, count

    def fits(name: str, corners: list[int], caps: Mapping[float, Mapping[int, float]]) -> bool:
        """Whether the composite's parts, rounded by themselves, cut the corners it has and no
        farther than it allows (a part may cut up to POKE farther)."""
        parts = drawn(name)[0]
        return sorted(parts) == corners and all(
            caps_at(c, t)[j] <= caps[t][i] + POKE for i, (c, j) in parts.items() for t in caps
        )

    @functools.cache
    def depth(name: str) -> int:
        g = glyf[name]
        return 1 + max(depth(c.glyphName) for c in g.components) if g.isComposite() else 0

    # Components first, so a composite that only places a decomposed one stays a composite.
    for name in sorted((n for n in font.getGlyphOrder() if glyf[n].isComposite()), key=depth):
        masters, corners, sides, caps = plan(font, sampler, name, radii[1.0])
        if not fits(name, corners, caps):
            plans[name] = masters, corners, sides, caps
    # Roof Sans's own weight masters of each glyph, read before any gvar data is replaced.
    locs = {name: own_masters(font, name) for name in plans}
    changed = 0
    for name, (masters, corners, _, caps) in plans.items():
        composite = glyf[name].isComposite()
        # A decomposed composite is written out even when it keeps every corner sharp.
        if not corners and not composite:
            continue
        grid = {
            (t, r): o
            for r, radius_at in radii.items()
            for t, o in round_masters(masters, corners, radius_at, caps, locs[name]).items()
        }
        coords = {k: list(o.coords) for k, o in grid.items()}
        # Only the stored default is rounded; the deltas round themselves, so the phantom
        # points (the advance) keep their deltas exactly.
        coords[(0.0, 0.0)] = [(otRound(x), otRound(y)) for x, y in coords[(0.0, 0.0)]]
        new = grid[(0.0, 0.0)]
        glyf[name] = Outline(coords[(0.0, 0.0)], new.end_pts, new.flags).to_glyph()
        tvs = gvar_tuples(coords, new.end_pts, locs[name])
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
