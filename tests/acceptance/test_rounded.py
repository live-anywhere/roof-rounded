"""Roof Rounded: Roof Sans's glyphs, metrics and layout, with rounded corners on a ROND axis."""

import hashlib
import math
import os
import subprocess
import sys
from functools import cache
from pathlib import Path

import numpy as np
import ots
import pytest
import skia
import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates, flagOverlapSimple

from roofsans.axis import PJ_PEAK
from roofsans.measure import flattened_contours
from roofsans.outline import Outline
from roofrounded.corners import MIN_CUT, ROUNDNESS, RoundSampler, caps_at, own_masters, plan, radius_function, round_corners, round_masters
from roofsans.sampling import WantedSampler
from roofsans.sanity import check_outline

pytestmark = pytest.mark.acceptance

RESERVED = ("Pretendard", "Source", "Inter", "M PLUS 1")
SAMPLES = (
    ("Hamburgefonstiv AVATAR Typography office", {}, None),
    ("x -> y => z <-> w (HAMBURG) [A-B] {C:D}", {}, None),
    ("ÀÉÎõü ǎṇ Ąжß ΩΔ ɣ Ω̂ Δ́ ɣ́ 0̵,", {}, None),
    ("0123456789 ²³¹ ¼½¾ ⅓⅛⅟ ⁰⁴₀₉ 12:30 0=0 1*2 7. ,0", {}, None),
    ("1/2 3/4 10/25", {"frac": True}, None),
    ("2026년 12월 3일 128,000원 ＡＢＣ１２３", {}, None),
    ("다람쥐 헌 쳇바퀴에 타고파", {}, "ko"),
    ("漢字 國語 학교（學校）", {}, "ko"),
    ("「東京」へ行きます。ありがとう！", {}, "ja"),
    ("“你好”，欢迎来到中国。", {}, "zh-CN"),
)
# Shaped once with each of the font's features turned on.
FEATURE_LINE = "Hamburgefonstiv AVATAR (H-x) 0123456789 1/2 H2O -> 한글 漢字"
# Where rounding once fused strokes (好 佛), parted strokes or parts that touch (賴, the
# cedilla of ḩ at 1000), or bulged a curve past its outline (3 ν C G); review, 2026-12-03.
TOPOLOGY = "好佛賴ḩ3νCGąçşęǫ"
# Where strokes meet only between weight masters, and composites whose parts touch; second
# review, 2026-12-03: a check at the quarter points between masters opened these joins.
BETWEEN_MASTERS = (("뎮뗬폆폌", 625, 50), ("喾뗸폌", 575, 100), ("뎮롃롄롇롐롖", 650, 75), ("ḩąçşęǫ", 1000, 50), ("ḩąçşęǫ", 1000, 100))


def _hb_font(path: Path) -> hb.Font:
    return hb.Font(hb.Face(hb.Blob(path.read_bytes())))


def _shape(font: hb.Font, text: str, location: dict, features=None, lang=None):
    font.set_variations(location)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    if lang:
        buf.language = lang
    hb.shape(font, buf, features or {})
    return [(i.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


def test_glyphs_cmap_and_variation_sequences_match_roof_sans(rounded, roof):
    assert rounded.getGlyphOrder() == roof.getGlyphOrder()
    assert rounded.getBestCmap() == roof.getBestCmap()
    uvs = {t.format: t.uvsDict for t in rounded["cmap"].tables if t.format == 14}
    assert uvs == {t.format: t.uvsDict for t in roof["cmap"].tables if t.format == 14}
    # Every feature, kerning pair and metric is Roof Sans's, byte for byte. Side bearings follow
    # the outlines (a cut curve can move its control point inward), advances do not.
    for tag in ("GSUB", "GPOS", "cmap", "hhea", "OS/2"):
        assert rounded.reader[tag] == roof.reader[tag], tag
    assert {n: m[0] for n, m in rounded["hmtx"].metrics.items()} == {n: m[0] for n, m in roof["hmtx"].metrics.items()}


def test_axis_metrics_and_names(rounded, roof, rounded_path, roof_path):
    axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in rounded["fvar"].axes]
    assert axes == [("wght", 400, 400, 1000), ("ROND", 0, 50, 100)]
    assert all(i.coordinates["ROND"] == 50 for i in rounded["fvar"].instances)
    stat, name = rounded["STAT"].table, rounded["name"]
    rond = [a.AxisTag for a in stat.DesignAxisRecord.Axis].index("ROND")
    labels = {v.Value: name.getDebugName(v.ValueNameID) for v in stat.AxisValueArray.AxisValue if v.AxisIndex == rond}
    assert labels == {0: "Sharp", 50: "Friendly", 100: "Round"}
    for tag, attrs in (("OS/2", ("sxHeight", "sCapHeight", "sTypoAscender", "sTypoDescender", "xAvgCharWidth")),
                       ("hhea", ("ascent", "descent", "lineGap"))):
        assert [getattr(rounded[tag], a) for a in attrs] == [getattr(roof[tag], a) for a in attrs], tag
    assert name.getDebugName(1) == "Roof Rounded"
    for name_id in (1, 3, 4, 6, 16, 25):
        text = name.getDebugName(name_id) or ""
        assert not any(word in text for word in RESERVED), (name_id, text)
    for name_id in (0, 7, 13, 14):
        assert name.getDebugName(name_id) == roof["name"].getDebugName(name_id), name_id
    assert (rounded_path.parent / "OFL.txt").read_text() == (roof_path.parent / "OFL.txt").read_text()


def test_ots_accepts_the_font(rounded_path):
    result = ots.sanitize(str(rounded_path), os.devnull, capture_output=True)
    assert result.returncode == 0, result.stderr.decode()


@pytest.mark.parametrize("wght, rond", [(w, r) for w in (400, 700, 1000) for r in (0, 50, 100)] + [(625, 25), (930, 90)])
def test_shapes_like_roof_sans(rounded_path, roof_path, rounded, wght, rond):
    """Every sample, and a line under each of the font's features, gives Roof Sans's glyphs,
    advances and offsets at every roundness: rounding changes outlines only."""
    a, b = _hb_font(rounded_path), _hb_font(roof_path)
    tags = sorted({r.FeatureTag for t in ("GSUB", "GPOS") for r in rounded[t].table.FeatureList.FeatureRecord})
    for text, features, lang in [*SAMPLES, *((FEATURE_LINE, {tag: True}, None) for tag in tags)]:
        got = _shape(a, text, {"wght": wght, "ROND": rond}, features, lang)
        assert got == _shape(b, text, {"wght": wght}, features, lang), (text, features, lang)


def _ink_left(outline, y: float) -> float:
    """The leftmost x where a horizontal line at ``y`` enters the ink (nonzero rule)."""
    hits = []
    for poly in flattened_contours(outline):
        for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
            if (ay <= y < by) or (by <= y < ay):
                hits.append((ax + (y - ay) * (bx - ax) / (by - ay), 1 if by > ay else -1))
    w = 0
    for x, d in sorted(hits):
        w += d
        if w:
            return x
    raise AssertionError(f"no ink at y={y}")


@pytest.mark.parametrize("t", (0.0, 0.9583, 1.0))
def test_flush_joins_keep_straight_edges(rounded, roof, t):
    """Strokes that meet flush keep a straight outer edge: ㄷ, ㅁ and ㅌ have one straight
    left side, so away from its two end corners it must not move. Only corners of the filled
    glyph are rounded, not corners of strokes hidden in a join."""
    new, old, cmap = WantedSampler(rounded), WantedSampler(roof), rounded.getBestCmap()
    margin = 130  # more than the largest radius, 125.3 at 1000
    for ch in "ㄷㅁㅌ":
        a, b = new.outline_at(cmap[ord(ch)], t), old.outline_at(cmap[ord(ch)], t)
        _, y0, _, y1 = b.bounds()
        for k in range(21):
            y = y0 + margin + (y1 - y0 - 2 * margin) * k / 20
            assert abs(_ink_left(a, y) - _ink_left(b, y)) < 0.5, (ch, t, y)


def _simple(glyf, name):
    """The simple glyphs ``name`` draws: itself, or its components (accents, fullwidth forms)."""
    g = glyf[name]
    return [n for c in g.components for n in _simple(glyf, c.glyphName)] if g.isComposite() else [name]


def _codepoints():
    # Every 97th syllable, and the ones where rounding once opened a join (review, 2026-12-02).
    hangul = list(range(0xAC00, 0xD7A4, 97)) + [ord(c) for c in "쫑쫃쫊쮿쏭쏟쬉쫻쯍평뎔뗚톃"]
    han = list(range(0x4E00, 0x9FFF, 211))
    latin = [*range(0x21, 0x7F), *range(0xC0, 0x100, 5), 0x0131, 0x0142, 0x01CE, 0x1E47, 0x00BD, 0x2074, 0x2084, 0x20A9]
    other = [*range(0x3041, 0x3097, 3), *range(0x30A1, 0x30FB, 3), 0x2460, 0x2469, 0x203B, 0x2605, 0x2192, 0x21D2,
             0x3008, 0x300C, 0x3131, 0x3163, 0x0394, 0x03A9, 0x03BB, 0x0416, 0x0436, 0x0263, 0x33CF, 0xFF11, 0xFF21, 0xFF41,
             0x02F6, 0x00DF]
    return hangul + han + latin + other + [ord(c) for c in TOPOLOGY + "".join(t for t, _, _ in BETWEEN_MASTERS)]


def _samples(rounded):
    """(code point, simple glyph) pairs. A composite stands for its components, which the build
    rounds by themselves, unless the build decomposed it (it is simple in Roof Rounded)."""
    cmap, glyf = rounded.getBestCmap(), rounded["glyf"]
    seen = {}
    for cp in _codepoints():
        for name in _simple(glyf, cmap[cp]) if cp in cmap else ():
            seen.setdefault(name, cp)
    return [(cp, name) for name, cp in seen.items()]


@cache
def _reach(roof):
    return radius_function(roof, ROUNDNESS[1.0])


def _corners(roof, sampler, name):
    """The corners the build rounds in Roof Sans's glyph ``name``."""
    return plan(roof, sampler, name, _reach(roof))[1]


def _unfolded(o: Outline) -> Outline:
    """``o`` without the points within a unit of the point kept before them. A cut that shrinks
    to nothing between two masters passes through lengths under a unit, where its three points
    on integer coordinates can fold over by a unit (`勲` at 700/50), which no renderer shows."""
    coords, flags, end_pts, start = [], [], [], 0
    for end in o.end_pts:
        keep = [start]
        for k in range(start + 1, end + 1):
            (x, y), (kx, ky) = o.points[k], o.points[keep[-1]]
            if max(abs(x - kx), abs(y - ky)) > 1:
                keep.append(k)
        coords += [o.points[k] for k in keep]
        flags += [o.flags[k] for k in keep]
        end_pts.append(len(coords) - 1)
        start = end + 1
    return Outline(coords + list(o.coords[-4:]), end_pts, flags)


@pytest.mark.parametrize("t, rond", [(t, r) for t in (0.0, 0.5, PJ_PEAK, 1.0) for r in (0.0, 1.0)])
def test_corners_are_rounded_and_outlines_stay_sane(rounded, roof, t, rond):
    """At ROND 50 and 100, each convex corner of a Roof Sans outline becomes three points and
    moves (a curve end between two off-curve points adds one more); contours keep their
    direction, counters stay open, no crossing appears, and the bounds do not grow. Letters,
    digits and signs are rounded like Hangul and Han."""
    new, old = RoundSampler(rounded), WantedSampler(roof)
    radius_at = radius_function(roof, ROUNDNESS[rond])
    # Judged on integer coordinates, as an instance stores them: sampled IUP deltas leave
    # points that coincide in Roof Sans up to 0.5 unit apart, a fold no renderer shows.
    snap = lambda x, y: (round(x), round(y))  # noqa: E731
    bad, cornered = [], set()
    for cp, name in _samples(rounded):
        source = old.outline_at(name, t)
        a, b = new.outline_at(name, t, rond).transformed(snap), source.transformed(snap)
        masters, corners, _, caps = plan(roof, old, name, _reach(roof))
        problems = check_outline(_unfolded(a), b)
        if len(a.points) != len(round_corners(source, corners, 0.0).points):
            problems.append(f"{len(a.points)} points for {len(b.points)} and {len(corners)} corners")
        # A corner whose cut fades out toward a weight where it runs into another stroke does
        # not move there.
        if max(caps_at(caps, t).values(), default=0.0) >= MIN_CUT and a.points == new.outline_at(name, t, -1.0).transformed(snap).points:
            problems.append("not rounded")
        # At 400 and 1000 (masters of every glyph) each corner sits where the rounding put it
        # (a master held from 930 to 1000 keeps its 930 rounding).
        want = round_masters(masters, corners, radius_at, caps)[t].points if t in (0.0, 1.0) else []
        if want and len(want) == len(a.points):
            far = max((math.dist(p, q) for p, q in zip(a.points, want)), default=0.0)
            if far > 2:
                problems.append(f"a point {far:.1f} units from its rounding")
        (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a.bounds(), b.bounds()
        if ax0 < bx0 - 1 or ay0 < by0 - 1 or ax1 > bx1 + 1 or ay1 > by1 + 1:
            problems.append(f"bounds {a.bounds()} outside {b.bounds()}")
        if a.advance() != b.advance():
            problems.append(f"advance {a.advance()} != {b.advance()}")
        if bool(a.flags[0] & flagOverlapSimple) != bool(b.flags[0] & flagOverlapSimple):
            problems.append("overlap flag changed")
        if problems:
            bad.append((f"U+{cp:04X} {chr(cp)}", problems))
        if corners:
            cornered.add(name)
    assert not bad, bad
    cmap = rounded.getBestCmap()
    assert {cmap[ord(ch)] for ch in "AEHMNkntvz147#+[ΩЖ"} <= cornered


def _skia(path: Path, wght: float, rond: float | None = None) -> skia.Font:
    vp = skia.FontArguments.VariationPosition
    tags = [("wght", wght)] + ([("ROND", rond)] if rond is not None else [])
    # The Coordinates must stay alive through makeClone; a temporary is freed first and ignored.
    coords = vp.Coordinates([vp.Coordinate(int.from_bytes(k.encode(), "big"), v) for k, v in tags])
    pos = vp(coords)
    return skia.Font(skia.Typeface.MakeFromFile(str(path)).makeClone(skia.FontArguments().setVariationDesignPosition(pos)), 2048)


class _SkiaPen(BasePen):
    def __init__(self):
        super().__init__(None)
        self.path = skia.Path()

    def _moveTo(self, p):
        self.path.moveTo(*p)

    def _lineTo(self, p):
        self.path.lineTo(*p)

    def _qCurveToOne(self, p1, p2):
        self.path.quadTo(*p1, *p2)

    def _curveToOne(self, p1, p2, p3):
        self.path.cubicTo(*p1, *p2, *p3)

    def _closePath(self):
        self.path.close()


def _path(o) -> skia.Path:
    """An outline drawn on its exact (unstored) coordinates."""
    g = Glyph()
    g.numberOfContours, g.endPtsOfContours = len(o.end_pts), list(o.end_pts)
    g.coordinates, g.flags = GlyphCoordinates(o.points), bytearray(f & 1 for f in o.flags)
    pen = _SkiaPen()
    g.draw(pen, None)
    return pen.path


def _mask(path: skia.Path, box, scale: float = 1.0, grow: float = 0.0):
    """The pixels ``path`` fills in ``box`` (x, y, width, height in font units), or with ``grow``
    the pixels within ``grow`` units of its outline (drawn apart from the fill: Skia's stroke and
    fill in one pass drops a contour that runs the other way, as Wanted Sans's accents do)."""
    x0, y0, w, h = box
    surface = skia.Surface(int(w * scale) + 1, int(h * scale) + 1)
    canvas = surface.getCanvas()
    canvas.scale(scale, scale)
    canvas.translate(-x0, -y0)
    style = skia.Paint.kStroke_Style if grow else skia.Paint.kFill_Style
    canvas.drawPath(path, skia.Paint(Style=style, StrokeWidth=2 * grow, StrokeJoin=skia.Paint.kRound_Join, AntiAlias=False))
    return surface.toarray()[:, :, 3] > 0


def _box(*paths, pad: int = 8):
    rects = [p.computeTightBounds() for p in paths]
    x0, y0 = min(r.left() for r in rects) - pad, min(r.top() for r in rects) - pad
    return x0, y0, max(r.right() for r in rects) + pad - x0, max(r.bottom() for r in rects) + pad - y0


def _components(m, least: int = 25) -> int:
    """4-connected components of at least ``least`` set pixels: runs per row, joined by
    union-find. Smaller ones are the tip of a sharp corner, which rounding removes."""
    parent: list[int] = []
    size: list[int] = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    prev: list[tuple[int, int, int]] = []
    for row in m:
        edges = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
        cur, j = [], 0
        for s, e in zip(np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0]):
            parent.append(len(parent))
            size.append(e - s)
            while j < len(prev) and prev[j][1] <= s:
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < e:
                a, b = find(prev[k][2]), find(len(parent) - 1)
                if a != b:
                    parent[a] = b
                    size[b] += size[a]
                k += 1
            cur.append((s, e, len(parent) - 1))
        prev = cur
    return sum(1 for i in range(len(parent)) if find(i) == i and size[i] >= least)


def _topology(path: skia.Path, box) -> tuple[int, int]:
    """Pieces of ink and holes, at 1 unit per pixel."""
    m = _mask(path, box)
    return _components(m), _components(~m) - 1


def test_rounding_keeps_strokes_apart_and_together(roof, rounded):
    """At each weight master, every sampled glyph rounded at ROND 100 on exact coordinates
    (before the font stores them) keeps its pieces of ink and its holes: rounding neither joins
    strokes that are apart (好, 佛) nor parts strokes, or the parts of a decomposed composite,
    that touch (賴, ḩ), nor opens a hole to the outside. ROND 100 cuts the most; a smaller
    radius cuts inside the same corners. Storage moves points by under 2 units
    (test_rond_zero_is_roof_sans), which can part strokes that only just touch, so the stored
    font is not the reference here."""
    old, reach, bad = WantedSampler(roof), _reach(roof), []
    for cp, name in _samples(rounded):
        masters, corners, _, caps = plan(roof, old, name, reach)
        drawn = round_masters(masters, corners, reach, caps, own_masters(roof, name)) if corners else {}
        for t, o in masters.items() if corners else ():
            a, b = _path(o), _path(drawn[t])
            box = _box(a)
            if _topology(a, box) != _topology(b, box):
                bad.append((f"U+{cp:04X} {chr(cp)}", name, round(400 + 600 * t)))
    assert not bad, bad


# Corners once kept sharp at every weight because their largest cut would touch another stroke
# at some weight (the stem tops of n m r u by the arch, the apex of A and ㅅ and the feet of v,
# where two strokes overlap, the legs of 圆 below its bottom bar) or because they run into
# another stroke at heavy weights (the right foot of ㅈ beside ㅏ, 句); 2026-12-05.
CUT_SHORT = "nmruAvwM서스圆자장차句"


def _sharp_corners(path: skia.Path, o) -> list[tuple[int, int]]:
    """On-curve points of ``o`` where the filled ``path`` has a convex corner sharper than about
    32 degrees: ink covers less than 41% of a circle of 2.5 units around the point."""
    ring = [(2.5 * math.cos(a), 2.5 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 144, endpoint=False)]
    out = []
    for (x, y), f in zip(o.points, o.flags):
        if f & 1:
            cover = sum(path.contains(x + dx, y + dy) for dx, dy in ring) / len(ring)
            if 0 < cover < 0.41:
                out.append((round(x), round(y)))
    return out


def test_corners_near_other_strokes_are_cut_short(rounded, roof):
    """At 400, 700 and 1000 by ROND 50 and 100, drawn from the built font, glyphs where a corner's
    largest cut would touch another stroke, or where a corner runs into one at heavy weights,
    have no sharp convex corner left, while Roof Sans has some: the cut stops short of the other
    stroke, or shrinks to nothing on the way to the weight where they meet."""
    new, old, cmap, bad = RoundSampler(rounded), WantedSampler(roof), rounded.getBestCmap(), []
    for ch in CUT_SHORT:
        name = cmap[ord(ch)]
        for t in (0.0, 0.5, 1.0):
            assert _sharp_corners(_path(old.outline_at(name, t)), old.outline_at(name, t)), (ch, t)
            for rond in (0.0, 1.0):
                o = new.outline_at(name, t, rond)
                if sharp := _sharp_corners(_path(o), o):
                    bad.append((ch, round(400 + 600 * t), round(50 + 50 * rond), sharp))
    assert not bad, bad


def test_the_font_keeps_strokes_apart_and_together(rounded_path, roof_path, rounded):
    """Drawn whole from the built font (composites assembled, between weight masters as stored),
    glyphs whose strokes meet only between masters, or whose parts touch, keep Roof Sans's
    pieces of ink and holes at 1 unit per pixel."""
    cmap, bad = rounded.getBestCmap(), []
    for text, wght, rond in BETWEEN_MASTERS:
        new, old = _skia(rounded_path, wght, rond), _skia(roof_path, wght)
        for ch in text:
            gid = rounded.getGlyphID(cmap[ord(ch)])
            a, b = old.getPath(gid), new.getPath(gid)
            box = _box(a)
            if _topology(a, box) != _topology(b, box):
                bad.append((ch, wght, rond, _topology(a, box), _topology(b, box)))
    assert not bad, bad


@pytest.mark.parametrize("wght, rond, by", ((400, 50, 2), (1000, 50, 2), (1000, 100, 2), (625, 75, 4), (930, 90, 4)))
def test_rounding_adds_no_ink(rounded_path, roof_path, rounded, wght, rond, by):
    """Drawn whole from the built font (composites assembled), no sampled glyph has ink more than
    2 units outside Roof Sans's at the weight masters: a cut curve keeps its shape. (Moving only
    the end of a curve bulged 3 and ν by 5 units and pushed 好 and 佛 into a neighboring stroke.)
    Between masters the cut points move in straight lines while the edges they sit on turn (き
    from 400 to 930) or their cut grows from nothing (˶ from 850 to 1000); they stuck out by up
    to 12 units until the build added a master halfway wherever a cut end would sit more than 2
    units outside (`corners.MAX_STICK`)."""
    new, old, cmap, bad = _skia(rounded_path, wght, rond), _skia(roof_path, wght), rounded.getBestCmap(), []
    for cp in sorted(set(_codepoints()) & set(cmap)):
        gid = rounded.getGlyphID(cmap[cp])
        a, b = old.getPath(gid), new.getPath(gid)
        if a is None or a.isEmpty():
            continue
        box = _box(a, b)
        if (_mask(b, box) & ~(_mask(a, box) | _mask(a, box, grow=by))).any():
            bad.append(f"U+{cp:04X} {chr(cp)}")
    assert not bad, bad


@pytest.mark.parametrize("t", (0.0, 0.5, PJ_PEAK, 1.0))
def test_rond_zero_is_roof_sans(rounded, roof, t):
    """At ROND 0 the points added at each corner sit on the corner, so every glyph has Roof
    Sans's sharp outline, within 2 units: the default master is stored in whole units and each
    of the three variation tuples keeps IUP's half-unit tolerance (a written-out curve end on a
    half unit at every master comes out 1.83 units off in 骧 at 930-1000)."""
    new, old = RoundSampler(rounded), WantedSampler(roof)
    bad = []
    for cp, name in _samples(rounded):
        want = round_corners(old.outline_at(name, t), _corners(roof, old, name), 0.0)
        got = new.outline_at(name, t, -1.0)
        far = max(max(abs(x - u), abs(y - v)) for (x, y), (u, v) in zip(got.coords, want.coords))
        if len(got.coords) != len(want.coords) or far > 2:
            bad.append((f"U+{cp:04X} {chr(cp)}", far))
    assert not bad, bad


@pytest.mark.parametrize("rond", (-1.0, 0.0, 1.0))
def test_han_holds_its_930_shape_to_1000(rounded, rond):
    sampler, cmap = RoundSampler(rounded), rounded.getBestCmap()
    for cp in (0x6C38, 0x6771, 0x8A9E, 0x9B31, 0x56FD):
        assert sampler.outline_at(cmap[cp], PJ_PEAK, rond).coords == sampler.outline_at(cmap[cp], 1.0, rond).coords, chr(cp)


def test_rounded_build_is_deterministic(tmp_path, roof_path):
    from roofrounded.build import build

    here = build(tmp_path / "a" / "RoofRoundedVariable.ttf", roof_path)
    seed = "1" if os.environ.get("PYTHONHASHSEED") != "1" else "2"
    there = tmp_path / "b" / "RoofRoundedVariable.ttf"
    script = "import sys; from pathlib import Path; from roofrounded.build import build; build(Path(sys.argv[1]), Path(sys.argv[2]))"
    subprocess.run([sys.executable, "-c", script, str(there), str(roof_path)], env={**os.environ, "PYTHONHASHSEED": seed}, check=True)
    digest = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (here, there)]
    assert digest[0] == digest[1]
