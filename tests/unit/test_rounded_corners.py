"""Roof Rounded corner rounding on hand-made outlines."""

import math

from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

from roofsans.outline import Outline, combine
from roofrounded.corners import MIN_CUT, _drifts, _quad, find_corners, gvar_tuples, pick_corners, round_corners, round_masters

PHANTOMS = [(0, 0), (500, 0), (0, 0), (0, 0)]


def box(x0, y0, x1, y1, clockwise=True, overlap=False):
    pts = [(x0, y0), (x0, y1), (x1, y1), (x1, y0)]
    if not clockwise:
        pts.reverse()
    flags = [1] * 4
    if overlap:
        flags[0] |= flagOverlapSimple
    return Outline(pts + PHANTOMS, [3], flags)


def test_convex_corners_of_an_outer_contour_are_found():
    assert list(find_corners(box(0, 0, 100, 300))) == [0, 1, 2, 3]


def two(a: Outline, b: Outline) -> Outline:
    return Outline(a.points + b.points + PHANTOMS, [3, 7], a.flags + b.flags)


def test_corners_of_a_counter_stay_sharp():
    # A counter runs counter-clockwise, so its corners turn left: inner corners of the ink.
    assert list(find_corners(two(box(0, 0, 300, 300), box(100, 100, 200, 200, clockwise=False)))) == [0, 1, 2, 3]


def test_a_glyph_drawn_the_other_way_round_is_read_that_way():
    assert list(find_corners(box(0, 0, 100, 300, clockwise=False))) == [0, 1, 2, 3]


def test_corners_at_a_flush_join_stay_sharp():
    # A stem under a bar, flush on the left (the left side of ㄷ): cutting the stem's top
    # corners or the bar's bottom-left corner would notch the straight left edge.
    stem, bar = box(0, 0, 100, 300), box(0, 300, 400, 400)
    # stem: (0,0) (0,300) (100,300) (100,0); bar: (0,300) (0,400) (400,400) (400,300)
    assert list(find_corners(two(stem, bar))) == [0, 3, 5, 6, 7]


def test_gentle_turns_are_not_corners():
    pts = [(0, 0), (0, 100), (10, 200), (20, 300), (100, 300), (100, 0)]
    o = Outline(pts + PHANTOMS, [5], [1] * 6)
    assert 1 not in find_corners(o) and 2 not in find_corners(o)


def test_each_corner_becomes_on_off_on_with_the_corner_as_control():
    o = round_corners(box(0, 0, 100, 300), [0, 1, 2, 3], 30)
    assert o.end_pts == [11]
    assert o.flags == [1, 0, 1] * 4
    # The corner at (0, 0) comes in from (100, 0) and leaves toward (0, 300).
    assert o.points[:3] == [(30, 0), (0, 0), (0, 30)]
    assert o.coords[-4:] == PHANTOMS


def test_radius_shrinks_to_half_the_shorter_edge():
    o = round_corners(box(0, 0, 40, 300), [1], 30)
    # The corner at (0, 300) sits between edges of 300 and 40 units: r = 0.45 * 40 = 18.
    assert o.points[1:4] == [(0, 282), (0, 300), (18, 300)]


def test_overlap_flag_stays_on_the_first_point():
    o = round_corners(box(0, 0, 100, 300, overlap=True), [0, 1, 2, 3], 30)
    assert o.flags[0] & flagOverlapSimple
    assert not any(f & flagOverlapSimple for f in o.flags[1:])


def test_a_cut_that_would_reach_another_stroke_stops_short_of_it():
    # A bar touches the stem's right side 20 units below its corner (100, 300); a cut of
    # 60 units along that side would separate them, so the corner is cut by less than 20.
    stem, bar = box(0, 0, 100, 300), box(100, 250, 200, 280)
    assert find_corners(two(stem, bar))[2] == 0.0
    cuts = find_corners(two(stem, bar), reach=60)
    assert cuts[1] == 60 and 19 < cuts[2] < 20
    # The cut ends above the bar, so the side it touches stays straight.
    pts = round_corners(two(stem, bar), [2], 60, cuts).points
    assert pts[4][0] == 100 and 280 < pts[4][1] < 281


def test_the_probes_reach_only_as_far_as_the_cut():
    # The left end of a crossbar, as in f: the stem crosses the bar 60 units along its top
    # edge, but the 40-unit end caps the cut at 18 units along both edges.
    bar, stem = box(0, 200, 300, 240), box(60, 0, 100, 400)
    assert find_corners(two(bar, stem), reach=100)[1] == 100
    # Cut by up to 90, a taller bar would uncover the stem's corner; the cut stops where the
    # corner sticks out of the curve by POKE.
    assert 60 < find_corners(two(box(0, 200, 300, 400), stem), reach=100)[1] < 72


def test_a_curved_edge_is_cut_along_the_curve():
    # (0, 300) is an off-curve point: the curve from (0, 250) ends at the corner (100, 300).
    pts = [(0, 0), (0, 250), (0, 300), (100, 300), (100, 0)]
    o = Outline(pts + PHANTOMS, [4], [1, 1, 0, 1, 1])
    assert 3 in find_corners(o)
    r = round_corners(o, [3], 40)
    assert r.flags == [1, 1, 0, 1, 0, 1, 1]
    start, control, cut = r.points[1:4]
    assert start == (0, 250) and r.points[4:6] == [(100, 300), (100, 260)]
    assert math.isclose(math.dist(cut, (100, 300)), 40)
    # What stays is the old curve up to the cut, not a new curve that bulges past it.
    old = [_quad((0, 250), (0, 300), (100, 300), i / 1000) for i in range(1001)]
    for t in (0.25, 0.5, 0.75):
        p = _quad(start, control, cut, t)
        assert min(math.dist(p, q) for q in old) < 0.2


def test_a_curve_end_between_two_controls_is_written_out():
    # The curve into the corner (200, 300) starts at the implied point (20, 250) between two
    # off-curve points; moving its control must not move that point.
    pts = [(0, 0), (0, 200), (40, 300), (200, 300), (200, 0)]
    o = Outline(pts + PHANTOMS, [4], [1, 0, 0, 1, 1])
    r = round_corners(o, [3], 40)
    assert r.flags == [1, 0, 1, 0, 1, 0, 1, 1]
    assert r.points[1:3] == [(0, 200), (20, 250)]


def test_equal_masters_stay_equal():
    held = box(0, 0, 100, 300)
    out = round_masters({0.0: box(0, 0, 80, 300), 0.88: held, 1.0: box(0, 0, 100, 300)}, [0, 1, 2, 3], lambda t: 10 + 20 * t)
    assert out[0.88].coords == out[1.0].coords
    assert out[0.0].points[:3] == [(10, 0), (0, 0), (0, 10)]


def test_a_cut_that_would_uncover_another_stroke_stops_short():
    # A bar overlaps the top of a stem from x = 50 on, as the legs overlap at the apex of A.
    # Cutting the stem's top-left corner (0, 300) by up to 90 units would leave the bar's own
    # corner (50, 300) sticking out above the curve, so that corner takes a shorter cut.
    stem, bar = box(0, 0, 200, 300), box(50, 200, 400, 300)
    assert 1 in find_corners(two(stem, bar))
    cuts = find_corners(two(stem, bar), reach=100)
    assert 50 < cuts[1] < 60
    assert cuts[0] == cuts[6] == 100


def test_a_stroke_flush_with_the_edge_just_short_of_the_cut_end_lets_the_corner_round():
    # The stem of ㄷ stands on the bottom bar, flush with its left edge, 54 units above the
    # bar's bottom-left corner; the largest cut there is 58.5 units (45% of the bar's height).
    # The stem's corner sticks out of the new curve by 0.09 units, so the corner takes it all.
    bar, stem = box(0, 0, 400, 130), box(0, 54, 150, 600)
    assert find_corners(two(bar, stem), reach=100)[0] == 100
    # A stem that ends 30 units above the corner would stick out by 4.4 units: a shorter cut.
    assert 30 < find_corners(two(bar, box(0, 30, 150, 600)), reach=100)[0] < 40


def test_ink_inside_a_curved_edge_that_the_cut_removes_shortens_the_cut():
    # The edge out of the corner (0, 0) curves through (0, 100) to (100, 200); a cut of 90 ends
    # on the curve at (19.3, 87.9), not on its tangent at (0, 90). The small stroke lies in the
    # part that cut removes, so rounding that far would leave it sticking out (or loose).
    bar = Outline([(0, 0), (0, 100), (100, 200), (200, 200), (200, 0)] + PHANTOMS, [4], [1, 0, 1, 1, 1])
    assert 60 < find_corners(combine([bar, box(10, 50, 50, 57)], PHANTOMS), reach=90)[0] < 75
    assert find_corners(combine([bar, box(150, 50, 190, 57)], PHANTOMS), reach=90)[0] == 90


def test_a_stroke_just_outside_the_corner_keeps_it_sharp():
    # The end face of the other stroke passes 1.8 units outside the corner (0, 0), between the
    # probe lines along the edges; rounding would leave it 33 units away. Any cut it allows is
    # shorter than MIN_CUT, which pick_corners does not round.
    other = Outline([(-3, 0), (1, -3), (-11, -19), (-15, -16)] + PHANTOMS, [3], [1] * 4)
    assert find_corners(combine([box(0, 0, 200, 200), other], PHANTOMS), reach=90).get(0, 0.0) < MIN_CUT


def test_a_contour_that_doubles_back_is_read_without_error():
    spike = Outline([(0, 0), (100, 0), (80, 0), (80, 100), (0, 100)] + PHANTOMS, [4], [1] * 5)
    find_corners(combine([spike, box(91, 0, 95, 1)], PHANTOMS), reach=90)


def test_ink_the_new_curve_still_covers_does_not_count():
    # The edge out of the corner (0, 0) curves away from the ink, through (0, 100) to
    # (-100, 200), so the new curve passes outside it and covers the small stroke at its side.
    bar = Outline([(0, 0), (0, 100), (-100, 200), (200, 200), (200, 0)] + PHANTOMS, [4], [1, 0, 1, 1, 1])
    assert 0 in find_corners(combine([bar, box(-14, 70, -7, 72)], PHANTOMS), reach=90)


def test_ink_straight_past_the_corner_on_an_edge_line_is_read_as_outside():
    # Another stroke's corner sits 50 units left of the bar's bottom-left corner, on the line of
    # its bottom edge, and runs down and away; it is far from the cut, so the corner rounds.
    other = Outline([(762, 212), (854, -88), (700, -100), (650, 150)] + PHANTOMS, [3], [1] * 4)
    assert 0 in find_corners(combine([box(812, 212, 1604, 494), other], PHANTOMS), reach=180)


def test_a_corner_that_runs_into_a_stroke_at_one_master_fades_to_sharp_there():
    # A bar on the stem's right side rises from 100 units below its top-right corner to flush
    # with its top, where the corner is hidden. The cut shrinks to nothing at that master and,
    # interpolated in between, always stops short of the bar.
    stem = box(0, 0, 100, 300)
    masters = {0.0: two(stem, box(100, 100, 200, 200)), 1.0: two(stem, box(100, 200, 200, 300))}
    corners, caps, breaks = pick_corners(masters, lambda t: 60)
    assert 2 in corners and not breaks
    assert caps[0.0][2] == 60 and caps[1.0][2] == 0.0


def test_a_master_before_a_corner_meets_a_stroke_lets_it_round_on_the_far_side():
    # A bar slides left over the stem's top-right corner (100, 300) and covers it from about
    # three quarters of the way on. With only the two masters the cut cannot shrink to nothing
    # in time, so the corner stays sharp; a master at the last weight checked before the bar
    # arrives (u = 18/24) lets it keep its whole cut at the first master.
    stem = box(0, 0, 100, 300)
    masters = {0.0: two(stem, box(300, 250, 500, 350)), 1.0: two(stem, box(50, 250, 250, 350))}
    corners, caps, breaks = pick_corners(masters, lambda t: 60)
    assert 2 not in corners and breaks == [0.75]
    masters[0.75] = two(stem, box(112.5, 250, 312.5, 350))
    corners, caps, breaks = pick_corners(masters, lambda t: 60)
    assert 2 in corners
    assert caps[0.0][2] == 60 and caps[0.75][2] == caps[1.0][2] == 0.0


def test_each_corner_that_meets_a_stroke_gets_its_own_master():
    # Two bars slide left over the top-right corners of two stems, one arriving about a third of
    # the way and one about four fifths. Each corner gets a master at the last weight checked
    # before its own bar arrives, so the later one keeps its cut past the earlier meeting.
    def at(u):
        bars = box(300 - 250 * u, 250, 500 - 250 * u, 350), box(1150 - 150 * u, 250, 1350 - 150 * u, 350)
        return combine([box(0, 0, 100, 300), bars[0], box(1000, 0, 1100, 300), bars[1]], PHANTOMS)

    masters = {0.0: at(0.0), 1.0: at(1.0)}
    corners, caps, breaks = pick_corners(masters, lambda t: 60)
    assert 2 not in corners and 10 not in corners and breaks == [7 / 24, 0.75]
    masters.update({t: at(t) for t in breaks})
    corners, caps, _ = pick_corners(masters, lambda t: 60)
    assert 2 in corners and 10 in corners
    assert caps[7 / 24][2] == 60 and caps[7 / 24][10] == caps[0.75][2] == 0.0


def test_an_added_master_moves_only_the_cuts_that_fade_there():
    # 0 and 1 are the glyph's own masters and 0.5 was added for the cut of corner 0 to fade. The
    # radius there (30) is above the straight line between 0 and 1 (20), but only the fading cut
    # leaves that line; the other corners keep it.
    masters = {t: box(0, 0, 100 + 100 * t, 300) for t in (0.0, 0.5, 1.0)}
    caps = {t: dict.fromkeys(range(4), 100.0) for t in masters}
    caps[0.5][0] = 5.0
    out = round_masters(masters, [0, 1, 2, 3], lambda t: 30 if t == 0.5 else 20, caps, {0.0, 1.0})
    assert out[0.5].points[:3] == [(5, 0), (0, 0), (0, 5)]
    assert out[0.5].points[3:] == [((x + y) / 2, (p + q) / 2) for (x, p), (y, q) in zip(out[0.0].points[3:], out[1.0].points[3:])]


def test_an_added_master_gets_deltas_only_where_it_leaves_the_line():
    # 0.4 was added between the glyph's own masters 0 and 0.8 (held to 1), and only the first point
    # leaves the straight line there: only it gets a delta, in a tuple that ends at 0 and 0.8.
    a, b = box(0, 0, 100, 300).coords, box(0, 0, 200, 300).coords
    mid = [((x + y) / 2, (p + q) / 2) for (x, p), (y, q) in zip(a, b)]
    mid[0] = (-10, 0)
    coords = {(t, r): c for r in (-1.0, 0.0, 1.0) for t, c in ((0.0, a), (0.4, mid), (0.8, b), (1.0, b))}
    tvs = gvar_tuples(coords, [3], {0.0, 0.8, 1.0})
    added = [tv for tv in tvs if tv.axes["wght"][1] == 0.4]
    # Two tuples for the masters 0.8 and 1, one for 0.4, and none to undo it at 0.8.
    assert [tv.axes for tv in added] == [{"wght": (0.0, 0.4, 0.8)}] and len(tvs) == 3
    assert [d for d in added[0].coordinates if d and d != (0, 0)] == [(-10, 0)]


def turning(foot: float) -> Outline:
    # A box whose right edge turns about its top-right corner (index 2) to meet the base at foot.
    return Outline([(0, 0), (0, 300), (300, 300), (foot, 0)] + PHANTOMS, [3], [1] * 4)


def test_a_cut_that_grows_along_a_turning_edge_outside_the_ink_gets_a_master_halfway():
    # The corner's cut grows from nothing to 135 while its right edge turns out, from a foot at
    # 200 to one at 300. Moved in a straight line, the cut end on that edge sits 12 units outside
    # it halfway, so a master goes there; turning in, the end stays inside the ink and none does.
    caps = {0.0: {2: 0.0}, 1.0: {2: 150.0}}
    for feet, added in (((200, 300), [0.5]), ((300, 200), [])):
        masters = {0.0: turning(feet[0]), 1.0: turning(feet[1])}
        rounded = round_masters(masters, [2], lambda t: 150, caps, {0.0, 1.0})
        assert _drifts(masters, rounded, [2], caps, lambda t: 150) == added


def test_an_added_master_keeps_a_cut_end_that_the_line_would_put_outside_the_ink():
    # At the master added halfway the cut is as long as the straight line gives it, but the end on
    # the turning edge keeps its place on that edge; the end on the top edge takes the line.
    masters = {0.0: turning(200), 0.5: turning(250), 1.0: turning(300)}
    caps = {0.0: {2: 0.0}, 0.5: {2: 75.0}, 1.0: {2: 150.0}}
    out = round_masters(masters, [2], lambda t: 150, caps, {0.0, 1.0})
    (x, y), (fx, fy) = out[0.5].points[4], (250, 0)
    assert abs((x - 300) * (fy - 300) - (y - 300) * (fx - 300)) / math.dist((300, 300), (fx, fy)) < 1e-9
    assert out[0.5].points[2] == ((out[0.0].points[2][0] + out[1.0].points[2][0]) / 2, 300)
