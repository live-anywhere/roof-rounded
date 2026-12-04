"""Roof Rounded corner rounding on hand-made outlines."""

import math

from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

from roofsans.outline import Outline, combine
from roofrounded.corners import _quad, find_corners, round_corners, round_masters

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
    assert find_corners(box(0, 0, 100, 300)) == [0, 1, 2, 3]


def two(a: Outline, b: Outline) -> Outline:
    return Outline(a.points + b.points + PHANTOMS, [3, 7], a.flags + b.flags)


def test_corners_of_a_counter_stay_sharp():
    # A counter runs counter-clockwise, so its corners turn left: inner corners of the ink.
    assert find_corners(two(box(0, 0, 300, 300), box(100, 100, 200, 200, clockwise=False))) == [0, 1, 2, 3]


def test_a_glyph_drawn_the_other_way_round_is_read_that_way():
    assert find_corners(box(0, 0, 100, 300, clockwise=False)) == [0, 1, 2, 3]


def test_corners_at_a_flush_join_stay_sharp():
    # A stem under a bar, flush on the left (the left side of ㄷ): cutting the stem's top
    # corners or the bar's bottom-left corner would notch the straight left edge.
    stem, bar = box(0, 0, 100, 300), box(0, 300, 400, 400)
    # stem: (0,0) (0,300) (100,300) (100,0); bar: (0,300) (0,400) (400,400) (400,300)
    assert find_corners(two(stem, bar)) == [0, 3, 5, 6, 7]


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


def test_corners_whose_cut_would_reach_another_stroke_stay_sharp():
    # A bar touches the stem's right side 20 units below its corner (100, 300); a cut of
    # 60 units along that side would separate them.
    stem, bar = box(0, 0, 100, 300), box(100, 250, 200, 280)
    assert 2 in find_corners(two(stem, bar))
    assert 2 not in find_corners(two(stem, bar), reach=60)
    assert 1 in find_corners(two(stem, bar), reach=60)


def test_the_probes_reach_only_as_far_as_the_cut():
    # The left end of a crossbar, as in f: the stem crosses the bar 60 units along its top
    # edge, but the 40-unit end caps the cut at 18 units along both edges.
    bar, stem = box(0, 200, 300, 240), box(60, 0, 100, 400)
    assert 1 in find_corners(two(bar, stem), reach=100)
    assert 1 not in find_corners(two(box(0, 200, 300, 400), stem), reach=100)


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


def test_corners_whose_cut_would_uncover_another_stroke_stay_sharp():
    # A bar overlaps the top of a stem from x = 50 on, as the legs overlap at the apex of A.
    # Cutting the stem's top-left corner (0, 300) by up to 90 units would leave the bar's own
    # corner (50, 300) sticking out above the curve.
    stem, bar = box(0, 0, 200, 300), box(50, 200, 400, 300)
    assert 1 in find_corners(two(stem, bar))
    corners = find_corners(two(stem, bar), reach=100)
    assert 1 not in corners
    assert 0 in corners and 6 in corners


def test_a_stroke_flush_with_the_edge_just_short_of_the_cut_end_lets_the_corner_round():
    # The stem of ㄷ stands on the bottom bar, flush with its left edge, 54 units above the
    # bar's bottom-left corner; the largest cut there is 58.5 units (45% of the bar's height).
    # The stem's corner sticks out of the new curve by 0.09 units, so the corner is rounded.
    bar, stem = box(0, 0, 400, 130), box(0, 54, 150, 600)
    assert 0 in find_corners(two(bar, stem), reach=100)
    # A stem that ends 30 units above the corner would stick out by 4.4 units.
    assert 0 not in find_corners(two(bar, box(0, 30, 150, 600)), reach=100)


def test_ink_inside_a_curved_edge_that_the_cut_removes_keeps_the_corner_sharp():
    # The edge out of the corner (0, 0) curves through (0, 100) to (100, 200); a cut of 90 ends
    # on the curve at (19.3, 87.9), not on its tangent at (0, 90). The small stroke lies in the
    # part that cut removes, so rounding would leave it sticking out (or loose).
    bar = Outline([(0, 0), (0, 100), (100, 200), (200, 200), (200, 0)] + PHANTOMS, [4], [1, 0, 1, 1, 1])
    assert 0 not in find_corners(combine([bar, box(10, 50, 50, 57)], PHANTOMS), reach=90)
    assert 0 in find_corners(combine([bar, box(150, 50, 190, 57)], PHANTOMS), reach=90)


def test_a_stroke_just_outside_the_corner_keeps_it_sharp():
    # The end face of the other stroke passes 1.8 units outside the corner (0, 0), between the
    # probe lines along the edges; rounding would leave it 33 units away.
    other = Outline([(-3, 0), (1, -3), (-11, -19), (-15, -16)] + PHANTOMS, [3], [1] * 4)
    assert 0 not in find_corners(combine([box(0, 0, 200, 200), other], PHANTOMS), reach=90)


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
