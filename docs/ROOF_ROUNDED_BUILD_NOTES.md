# Roof Rounded build notes (2026-12-02, revised 2026-12-07)

The owner asked for a rounded sibling of Roof Sans. The first builds took Allo's Latin and rounded everything else the way Allo rounds its own corners; on 2026-12-03 the owner chose Roof Sans's own Latin with only the rounding added (design decision 6). The current build is Roof Sans with rounded corners and a `ROND` axis. `docs/ROOF_ROUNDED_DESIGN.md` has the decisions and the method; these notes record the shared code, the measured results, and what the earlier builds and their reviews established.

## Shared code

- `WantedSampler.outline_at` samples at a normalized location. `variations.tuples_from_grid` builds `gvar` tuples on several axes, and `tuples_from_masters` now calls it.
- `uv run roofrounded-build` builds the font. The `rounded` and `rounded_path` fixtures in `tests/conftest.py` reuse a built font when `ROOF_ROUNDED` names one.
- No input or dependency is added. The Allo builds pinned Allo 1.2.1 in `inputs.lock.json` and changed `inputs.py`, `finalize.py`, `assemble.py` and `features/gdef.py` to read it; decision 6 removed all of that.
- Roof Sans is unchanged: a rebuild gives SHA-256 `4543b9dc2c157aed7a4bea8542d93e1a729b0168da3f93079a0b554fdd06d7fc` and the same `OFL.txt`.

## Results

| File | Roof Sans 1.300 | Roof Rounded 1.0.0 | Roof Rounded 1.1.0 | Roof Rounded 1.1.1 |
| --- | --- | --- | --- | --- |
| TTF | 16,228,900 | 50,404,372 | 62,610,048 | 62,674,020 (`fonts/RoofRoundedVariable.ttf`) |
| WOFF2 (fontTools, Brotli) | 5,739,928 | 13,853,652 | 17,408,108 | 17,425,672 |
| `gvar` | | 38,922,552 | 50,521,680 | 50,585,650 |
| Glyphs | 28,400 | 28,400 | 28,400 | 28,400 |
| Outline points | 2,120,688 | 3,566,595 | 3,815,682 | 3,815,682 |

- SHA-256 of 1.1.1 `5286dff53616ed406b26021c381e3ccce88a69263504ee532fcf8655fca7a53c`; of 1.1.0 `b8ef673642f7e0fcb3d3f2aecc922fd0248c0998124148f5648df0f63eb92f03`; of the build of 2026-12-05 measured below `fa193c3f3f22fb38f03cf58cc16b15e988a6172c33b147836ea0f6413b5cecd2` (still version 1.000; only `head` and `name` differ from 1.1.0); of 1.0.0 `24dcea1a3ee0f5c2b23b5426254799d09957adf4616980bfce755e46cc870b5c`. The glyph order, cmap, metrics and `GSUB`/`GPOS` are Roof Sans's; `GDEF`'s variation regions gain a `ROND` entry that is always 0. Axes `wght` 400-1000 and `ROND` 0-100 (default 50).
- The build takes about an hour (3,649 s for 1.1.1, with a scan beside it for its first 12 minutes; 3,155 s on 2026-12-05, with a scan beside it for its first 11 minutes; 3,066 s for 1.1.0, with scans beside it for 8 minutes; 2,813 s with one added master per interval; 1.0.0 took 1,222 s and 1,233 s with no other jobs) and is deterministic. The exposure probes along each cut, at most 25 weight units apart (call 3), take most of it; a corner whose largest cut would touch other ink is probed at up to 7 more lengths (`corners.CUT_STEPS`), a glyph with added masters is picked twice, and checking where cut ends stray between masters ("Cut ends between masters" below) takes `plan` 9% longer.
- The rounding adds two points per corner, and one more where a written-out curve end is needed. The spike with Allo-like two-control corners (+3 points) gave 34.2 MB at a fixed roundness; one control point gives the same corner depth. The `ROND` axis more than doubles `gvar`: the radius grows with the weight, so each glyph needs `ROND` tuples and `wght` × `ROND` tuples. Interpolating the `ROND` change linearly between 400 and 1000 would drop about half of the interaction data, but at `ROND` 0 Han corners would then miss Roof Sans's by about 7 units at 930, so the build keeps the full grid. Cutting curves along the curve (instead of moving only their end points) moves control points by fractions of a unit, so the WOFF2 compresses less well than the first Roof Sans-Latin build's (12,164,552); probing only as far as the cut reaches (second review) rounds more corners of dense Hangul and Han, 93,137 more points than the build before it, and judging the inside of a cut by the ink it uncovers ("Ink the cut leaves covered" below) 20,612 more.
- The 1.0.0 web build produced 245 subset files totaling 18,148,656 bytes, 2.3 times Roof Sans's 7,858,660. 1.1.0's subsets total 22,367,672 bytes; all of them and the full WOFF2 changed, the stylesheets only in the version in their first comment, and the license not at all. The release zip of `dist/web/` is 39,848,613 bytes (32,073,817 for 1.0.0). 1.1.1's subsets total 22,393,256 bytes and its zip is 39,896,957; again every subset and the full WOFF2 changed, and the stylesheets only in their first comment. The full WOFF2 (17.4 MB) stays under jsDelivr's 20 MB limit per file, and the tracked tree at 1.1.1 is about 40.2 MB (40,208,810 bytes). In roof-sans, its web builder selected the family and file names from name ID 1. The original web tests ran against both families and Roof Sans's own web files stayed byte-identical. Today `uv run roofrounded-web` writes Roof Rounded's files to `dist/web/`. The split and shaping limits are described in the [Roof Sans web distribution notes](https://github.com/live-anywhere/roof-sans/blob/main/docs/ROOF_SANS_WEB_DISTRIBUTION.md).
- Tests: `ROOF_FONT=roof-sans/fonts/RoofSansVariable.ttf ROOF_ROUNDED=fonts/RoofRoundedVariable.ttf uv run pytest tests/acceptance/test_rounded.py tests/unit/test_rounded_corners.py` runs 68 tests, and `ROOF_ROUNDED=fonts/RoofRoundedVariable.ttf uv run pytest` all 106. On 2026-12-05 the whole suite took 8,025 s, 7,144 s of it in the determinism check, which builds the font twice; a topology scan used about 10 cores beside it for an hour. The corner and topology tests sample 364 simple glyphs from 385 mapped code points: Hangul, Han, kana, printable ASCII, accented letters (through their components, or whole where the build decomposed them), digits, fractions, Greek, Cyrillic, symbols, and the glyphs earlier reviews found.

## What the earlier builds established

These findings came from the Allo-Latin builds and two independent Codex reviews of them; the rounding code they shaped is the code the current build runs.

- Corners hidden in stroke joins were rounded and cut notches into straight outer edges (`ㄷ`'s left side). Corners are rounded only where the filled glyph has no ink just past them (`test_flush_joins_keep_straight_edges`).
- Rounding opened holes in heavy Hangul joins (`쫑` at 930/90: a 64 × 15 unit hole) because corners were picked at 400 only and later ran into other strokes. A corner must be exposed at every master and at the quarter points between masters (`test_rounding_opens_no_join`).
- Glyphs drawn counterclockwise were read inside out, so their counters were rounded. Corners are read against each glyph's own winding (unit test). This is also why composites are tested through their components: Wanted Sans's `acutecomb` runs the other way from `dotlessi`, so the decomposed `í` reads the accent's corners inside out, while the build rounds each component by itself.
- Every master was rounded to integers, which moved sampled advances between masters; only the default is stored rounded.
- Two fillets could meet on a short edge; each radius is at most 45% of each edge next to the corner.
- `ゼ` (U+30BC) has an edge that is 17 units long at 400 and 0 from 930 on; its collapsed fillet folded over by 0.3 units at `ROND` 100. `corners.pick_corners` skips a corner when one of its edges is shorter than 1 unit at some master. Points that coincide in Roof Sans can still sit up to 0.5 unit apart between masters (the IUP tolerance), so the outline sanity test judges integer coordinates, as an instance stores them; Skia found two folds under 0.3 unit (`ゼ` at 930/90, `ʵ` at 975/10), documented, not fixed.
- Accepted: between masters a fillet can be smaller than the 45% edge cap allows at that weight (`ㅆ` at 625/75: 37 units instead of 72), because the cap holds at one master and not the next. No point passes its corner. (The first Roof Sans-Latin review found that a fillet can also come out larger, by up to 1.92 units; see below.)

## Review of the Roof Sans-Latin build (2026-12-03)

A Codex review of the first build with Roof Sans's Latin (SHA-256 `c4c99d6c…`) found seven problems. All of them are fixed or recorded:

| Finding | Disposition |
| --- | --- |
| Rounding each part of a composite by itself parted the cedilla of `ḩ` from the stem (58.6 units apart at 1000/50). | Fixed: a composite whose rounding differs from its parts' is decomposed and rounded whole, each part read by its own winding (72 composites). |
| Moving only the end point of a curved edge bulged the curve outward (11,027 glyphs by more than 2 units at 1000/100) and joined strokes of `好` and `佛`. | Fixed: curved edges are split along the curve (call 3). |
| Rounding a stem corner parted the touching stroke of `賴` at 1000. | Fixed: no other contour may lie within 2 units outside either edge as far as the cut reaches. |
| The join test used the rule that picks the corners, so it skipped 26,909 of 26,910 corner and location pairs and never looked at the rounded ink. | Replaced: raster topology on exact coordinates at every master (Acceptance 5). |
| Name IDs 0 and 7 and `OFL.txt` were rebuilt from the pinned inputs, not taken from the font the build reads. | Fixed: they are the source font's. |
| A fillet passed the 45% cap by 3.35 units between masters (U+1DEF). | Accepted (call 3); 1.92 units (U+1DEB) on the final build. |
| The shaping test listed only the features the rounded font still has, so a dropped feature would pass. | Added: `GSUB`, `GPOS`, `cmap`, `hhea` and `OS/2` must equal Roof Sans's byte for byte. |

The scans made for the fixes found more:

- With the outside probe alone, the right leg's top corner of `A` was uncovered at 750 and stuck out of the rounded left leg. The probe then looked inside the edges too (replaced later; see "Ink the cut leaves covered" below).
- A probe line 1 unit off the edge grazed a stroke of `턢` and `헻`, and rounding opened a slit at 1000; the probe lines now sit 2 units off the edges, and the triangle the cut removes, grown by 2 units, had to hold no other ink (also replaced below).
- `skia.FontArguments.VariationPosition.Coordinates` must stay referenced until `makeClone` returns; a temporary is freed first and Skia then draws the default instance without a warning. Every scan made before this was found had drawn only the default.
- Skia's `Simplify` miscounted loops in overlapping outlines (`w` came out as 4 pieces), and stroke-and-fill drops contours that run the other way. The tests rasterize instead: 4-connected pieces and holes of at least 25 pixels at 1 unit per pixel.
- At `ROND` 0, `骧` is 1.83 units from Roof Sans (a written-out curve end on a half unit), so the `ROND` 0 test allows 2 units.
- A full scan of all 28,383 glyphs at every master leaves 8 glyphs whose raster pieces or holes change, none of them a rounding defect (call 3).

## Second review (2026-12-03)

A fresh Codex review of that build (SHA-256 `b08a700b…`) confirmed the seven fixes and found more:

| Finding | Disposition |
| --- | --- |
| Joins opened between the quarter points: `뗬` lost its counter at 625/50 (47 units), `喾` parted at 575/100 (37), and 9 more Hangul syllables at 575-650. Their strokes meet for 52 to 112 weight units only. | Fixed: exposure is checked every 25 weight units between masters (`corners.BETWEEN`). `test_the_font_keeps_strokes_apart_and_together` draws these glyphs from the built font at those locations. |
| `d` or `q` + U+0328 and `P` + U+0327, placed by `GPOS`, stand off their base (17 units at 400/50, up to 58 at 1000/100). | Accepted (design call 3): keeping them joined would leave the base's corner sharp in every use of the letter. |
| The probes along each edge reached as far as that edge allowed, while the cut stops at 45% of the shorter edge: the left ends of the crossbars of `f` and `t` (and `$`) stayed square. | Fixed: both probes and the triangle use the cut's own length. This also rounds more corners of dense Hangul and Han. |
| Decomposed composites got their advance from the union of their parts' masters, with deltas rounded at extra masters: 24 glyphs (`Ơ ơ Ư ư` and tone-marked forms) were a unit wider than Roof Sans at some weights. | Fixed: a decomposed glyph keeps its own advance tuples. |
| The topology test read the rounding code, not the font: putting Roof Sans's `ḩ` back into the font still passed. The corner test passed with one corner of `H` left sharp. | Fixed: the new built-font test covers `ḩ ą ç ş ę ǫ`; at 400 and 1000 every point must lie within 2 units of where the rounding puts it. |
| HarfBuzz derives vertical origins from extents (no `vmtx`), so vertical runs move by up to 4 units. | Documented (design call 4). |
| The build wrote the font before reading the source `OFL.txt`, so a missing license left a font without one. | Fixed: the license is read first. |
| The build notes miscounted the tests and samples, and called a fillet never larger than its cap. | Fixed. |
| Wrappers that only place a decomposed composite (the `.case` and `.loclhang` dashes) were decomposed too. | Fixed: components are decided first. |

The first try checked every 12.5 weight units and took the build from 7 to 38 minutes (with other jobs running). The probes now test each flattened contour in numpy, the samples between masters are interpolated from the flattened masters instead of flattened again, and the check runs every 25 units (up to 6 times as often as the quarter points): the build then took about 12 minutes. In a sample of 452 glyphs, picking the corners took 3.7 s at the quarter points only and 12 s every 25 units, which keeps 2 of 10,152 corners sharp; most corners never meet another stroke.

## Ink the cut leaves covered (2026-12-03)

The owner found the bottom-left corner of `ㄷ` in `닫` square. Both `ㄷ` in that syllable stand their stem on the bottom bar, flush with the bar's left edge. At 400 the stem ends 54 units above the bar's bottom-left corner, and the largest cut there reaches 59.4 units (45% of the bar's height); at 1000 the final `ㄷ`'s stem ends 122 units above its corner, where the cut reaches 126.9. The probe line 2 units inside the edge, and the cut triangle grown by 2 units, met the stem, so the corner stayed square at every weight. Rounded, the stem's corner sticks out of the new curve by 0.13 unit at 400 and 0.05 at 1000.

Those two tests looked for any other ink near the cut, where only ink that ends up outside the rounded corner matters. They are replaced by one (design call 3): after the largest cut, no other ink the sharp stroke covered may lie more than 0.5 unit outside the new outline (`corners.POKE`), and ink within 2 units outside the removed edges may not end up more than 0.5 unit farther from it. The outside probes stay as they were.

- The cut is measured as `round_corners` makes it (`corners._cut`, shared by both): along a curved edge as drawn, cut into lines, and closed by the new curve. Each candidate point of other ink (its points near the cut, where its edges cross the removed edges, and the point of each of its edges nearest to them) is read as inside or outside the sharp and the new outline by the side of the nearest segment; where the nearest point is a joint of two segments, against both normals added.
- A Codex review of the first version, which read curved edges as their tangents, found four problems; three are fixed with unit tests built from its probes. A stroke inside a curved edge's cut part was cut loose (the tangent missed it). A stroke whose end face passed 1.8 units outside the corner's tip, between the two probe lines, was left 33 units away (the earlier rule missed it too). An edge that turns back on itself made the corner basis singular and stopped the build. Accepted: a covered piece thinner than 0.5 unit inside the cut can be cut loose (0.5 square unit in the probe; nothing that thin is a stroke). Its follow-up found that the new curve, where it passes outside an edge that curves away, covers ink that the first fix still counted; ink the new outline covers now does not count. Reading a point straight past the corner on the line of one edge against that edge alone called it inside and kept 336 more corners sharp; the joint rule fixed that. A third look confirmed both and found that cutting a curved edge into 16 lines per part can read a 1.992-unit gap as 2.002, just past the 2-unit contact distance, so that corner rounds; accepted, since any flattening moves that boundary by a hundredth of a unit.
- Against the earlier rule, 7,104 glyphs gain 9,719 rounded corners (3,593 Han, 3,379 Hangul and 132 others, among them `Q`, `ð`, `ㄹ`, `ㅍ` and `₩`), and 54 corners in 54 glyphs become square: the top-right corner of a final `ㄹ`'s bottom bar at 1000 (`꿣`, `눯`, `뒗` and others), where the stroke above sits within 2 units of the curved edge, and Han corners whose tip touches the next stroke at 937 (`娜`, `椭`, `阱`). Rounding them had parted the strokes. The apex of `A` stays square.
- Picking the corners takes about 1.4 times as long as with the earlier rule in a sample (10.8 s against 7.8 s for 268 glyphs), but the whole build went from about 12 to about 20 minutes, more than the sample suggests.
- Raster topology of every glyph that gains corners (7,109 under the first version, and 28 more that gain a corner under the final rule) at every master and every 12.5 weight units between, at `ROND` 50, 75 and 100, changes in 5 glyphs (`uni6421` at 782, `uni7DAC` at 449, `uni7E54` at 511, `uni9528` at 696, `uni9AD3.zhs` at 437), each at a single weight. None is a rounding defect: the change does not survive a half-pixel shift of the grid, and at 2 and 4 pixels per unit the rounded glyph has the sharp one's pieces and holes. In the two where one corner alone causes it (`uni7E54`, `uni9AD3.zhs`), the nearest other ink is 39 units or more from its new curve, and the pixels that flip lie along the kept edges, where a shorter curve is flattened differently (call 3).
- Drawn from the built font against Roof Sans, no glyph sticks out by more than 2 units at 400/100 or 1000/100; at 625/75 one more glyph sticks out by 2 to 4 units (372, from 371; call 3). The largest cut past the 45% cap stays 1.92 units (U+1DEB).

## Cuts that stop short (2026-12-05)

The owner found corners that should be round still sharp. A scan of the rounding on all 27,031 simple glyphs at their weight masters, at `ROND` 100 on exact coordinates, found every on-curve point and every crossing of two contours where ink covers less than 41% of a circle of 2.5 units around it (a convex corner sharper than about 32°). Two rules kept most of them sharp at every weight:

| Cause | Visible sharp corners | Glyphs |
| --- | --- | --- |
| The largest cut would touch other ink at some weight (`_touches`), so the corner was dropped | 68,243 | 19,858 |
| The corner is hidden at another weight (it runs into a stroke at 1000, or at 930 in Han) | 46,922 | 14,878 |
| An edge turns by 30° or less at some weight | 1,395 | 744 |
| An edge is shorter than 1 unit at some master | 1,133 | 781 |
| Not at an on-curve point of Roof Sans, or where two contours cross | 1,131 | 378 |

The first group holds the stem tops of `n m r u` beside the arch (at 1000 the cut reaches the arch), the apex of `A` and of `ㅅ` and the feet of `v` (two overlapping strokes, so cutting one stroke's corner uncovers the other's), and the legs of `圆` below its bottom bar. 8,883 of 11,172 Hangul syllables and 9,533 of 10,437 Han had at least one.

- `find_corners` now gives each corner the longest cut that touches nothing, up to the largest (found by halving the cut, `corners.CUT_STEPS`; the tests of call 3 stay as they were). `pick_corners` takes it at each master and shrinks the cuts at both masters of an interval by the same share where the interpolated cut would touch other ink between them. `round_corners` takes the caps per master. A corner keeps a cut if it can take at least 2 units at some master (`corners.MIN_CUT`).
- A corner that meets a stroke between two masters (the right foot of `ㅈ` beside `ㅏ` in `자`, from about 900) would then lose its cut at both. `pick_corners` names the last weight checked before the meeting, or the first after it, and `plan` adds a weight master there for each such corner and picks again. At that master a cut may be shorter than the straight line between the glyph's own masters gives it, never longer, and only the cuts that are shorter leave that line (`round_masters`).
- `gvar_tuples` stores such a master as its offset from the straight line, in tuples that reach only to the masters next to it. `tuples_from_grid` alone made it an ordinary master: VariationModel gives every point that moves between the default and that master a delta there, and the last master's tuple keeps all of its own. With at most two added masters per interval (the earliest before a meeting and the latest after one), stored that way, the `gvar` data of 465 dense Hangul and Han grew 46% over 1.0.0's (628,616 to 919,622 bytes); as offsets from the line, 34% (842,909); with tuples that end at the neighboring masters, 29% (807,850); with the cuts that do not fade kept on the line, 19% (747,144). The cuts alone, without added masters, made it 7% larger (670,819). The largest difference between the stored tuples and the rounded masters stayed 1.42 units, as in 1.0.0's way of storing them.
- Two added masters per interval made later corners fade out sooner than they must: in the 465 dense glyphs a sharp corner remained at 700 in 134 (from 371), against 80 at 400 and 78 at 1000 (from 389 and 356). A master per corner brings 700 to 82 (400 and 1000 stay at 80 and 77) with 550 added masters (1,643 for 1,093, against 1,338) and makes the `gvar` data 27% larger than 1.0.0's (797,362 bytes), with the same 1.42-unit largest difference; the scan took 67.0 s against 64.4 s. In 232 common Hangul, Han and kana glyphs, the cuts alone left sharp corners in 34 glyphs at 400, 27 at 700 and 8 at 1000 (from 88, 85 and 75); with a master per corner, 2, 4 and 6, for 45 added masters (526 for 481) and 8.2% more `gvar` data than 1.0.0 (164,046 to 177,417 bytes; the cuts alone 2.8%, 168,689).
- A composite is now also decomposed when it allows a part's corner only a cut more than 0.5 unit shorter than the part takes alone (`round_font`'s `fits`).
- The unit tests that expected such corners to stay sharp now expect the shorter cut, and new ones cover the fade to nothing at a master, a master per corner, the points that stay on the line there and the tuples that store it; each new one failed on a copy with the matching defect planted (the shared master per interval for the second). `test_corners_near_other_strokes_are_cut_short` draws `n m r u A v w M 서 스 圆 자 장 차 句` from the built font, and `test_rounding_keeps_strokes_apart_and_together` checks the outlines `round_masters` draws, added masters included.
Results on the build of 2026-12-05 (`fa193c3f`, the same outlines as 1.1.0):

- The build adds 38,649 weight masters to 14,165 glyphs and decomposes 74 composites (67 in 1.0.0). Against 1.0.0 the TTF grows by 24%, the WOFF2 by 26% and `gvar` by 30% (the table at the top); with one added master per interval the build was 58,842,328, 16,093,588 and 46,753,658 bytes. The web subsets total 22,366,100 bytes (18,148,656 for 1.0.0).
- Glyphs of the 27,031 with a visible sharp corner at `ROND` 100, and the number of such corners:

  | Rule | 400 | 700 | 1000 |
  | --- | --- | --- | --- |
  | 1.0.0 | 22,046 (115,736) | 21,367 (93,641) | 20,121 (72,065) |
  | Cuts that stop short, one added master per interval | 5,698 (8,398) | 9,586 (22,312) | 5,178 (9,155) |
  | Cuts that stop short, a master per corner (current) | 5,702 (8,425) | 5,889 (9,521) | 5,156 (9,072) |

- Of the 9,521 corners left at 700, 3,824 can take no cut of 2 units (`MIN_CUT`) at any master without touching other ink. 2,110 are rounded, but their cut at 700 is under 0.6 unit, and 1,712 more are the ends of cuts a little longer (points the rounding adds); at 400 there are 364 and 274, so most of them are cuts fading toward a heavier weight where the corner meets a stroke. 1,212 have an edge shorter than a unit at some master, 329 touch other ink with any cut at some weight, 206 are hidden at some weight (115 of them at a master), 125 are crossings of two contours, and 3 turn by 30° or less.
- At 400, 1,822 corners in 1,568 glyphs are hidden in another stroke at a heavier weight (checked 2026-12-06 by bisecting the weight on the straight line to the next master). 1,402 of them (1,172 glyphs) hide by 425: each ends a stroke 0 to 14 units (median 4.5, 90% within 8) short of another stroke at 400, as the leg of `ㅈ` beside the tail of `ㄴ` in `갡` and `긵`, so the two strokes read as one join and a cut would notch it. They stay sharp on purpose; a master before 425 would round them only at the weights where the join looks open by a few units. 399 hide after 450 and take no cut of 2 units at 400; the other 21 hide between 425 and 450 or only at an added master.
- Drawn from the built font against Roof Sans every 50 weight units at `ROND` 50 and 100 (1 unit per pixel), 2,787 pairs of glyph and location in 1,710 glyphs change pieces or holes, against 427 in 207 glyphs for 1.0.0, of which 378 remain. Of the 2,409 new ones (1,557 glyphs), 2,128 do not survive the finer rasters of the design's scan (call 3). In 265 the rounding on exact coordinates keeps Roof Sans's pieces and holes in at least one of those rasters, so the stored integer deltas change them at a contact or gap within a unit. The other 16, in 9 glyphs, change in every raster on exact coordinates too: the rounding joins or parts two strokes, or closes a counter, across 0.28 to 0.9 unit (`夋` at 750, `澪` at 600, `訟` at 700, `韆` at 700, `鮫` (`uni9BAB.uv017`) at 600, `졉 졊` at 600, `톬` at 950/100), and in `쎪` at 600 it widens a gap that Roof Sans leaves under a quarter unit wide. `訟`'s corner touches a stroke for about 22 weight units, between two of the samples 25 units apart that decide the cuts. The design's scan at every weight master (call 3) finds 4 such changes, all at added masters.
- Drawn whole from the built font at 1 unit per pixel, no glyph sticks out of Roof Sans's ink by more than 2 units at 400/100 and 1000/100. At 625/75, 551 glyphs stick out by 2 to 4 units, against 373 in 1.0.0 by the same scan, and the most are still `き` and `ぎ` (up to 12). `˶` (U+02F6) is new: up to 10 units between 880 and 990, where four corners' cuts grow from nothing at its 850 master to 179 units at 1000 (design call 3; fixed in 1.1.1, "Cut ends between masters" below). Five glyphs shaped like `Υ` first seemed to stick out by more than 12 units at 550/100; measured by distance they stick out by 1 unit, and Skia's stroke of Roof Sans's outline, drawn as the band around it, left out one pixel there.
- The first full test run, on the build with one master per interval, found 33 self-intersections in the sampled glyphs, each where a fading cut is under a unit long and its three points on integer coordinates fold over (`勲` at 700/50). The outline sanity test now judges outlines without the points within a unit of the point kept before them (`_unfolded`, acceptance 6).
- Vertical origins derived from extents differ from Roof Sans's in 318 of 28,400 glyphs, by at most 4 units, as in 1.0.0. The three copies of `OFL.txt` have the same bytes.
- All 104 tests pass.

## Cut ends between masters (2026-12-07)

In 1.1.0, `˶` (U+02F6) stuck out of Roof Sans by up to 10 units between 880 and 990, and `き`, `ぎ` and `ß` by up to 12 and 8 units at 625/75. Between two masters the font moves every point in a straight line. A cut end sits on its edge at both masters, but the straight line carries it off the edge where the edge turns between them, or where the cut grows from nothing at one master to its full length at the next while its edges change. Four corners of `˶` have no cut from 650 to its 850 master and 179 units at 1000, and at 925/100 the line put a cut end 10.2 units outside Roof Sans's outline. In `き` (U+304D), whose strokes turn from 400 to 930, a cut end strayed by up to 9.5 units, and in `ß` by 7.2.

The measurements below take 1,930 simple glyphs: the 465 dense Hangul and Han of the earlier measurements, the 513 simple glyphs that stuck out by 4 units or more somewhere in 1.1.0, and 1,000 at random. On each glyph's masters and at 7 points between each two, at `ROND` 100, they compare the straight line with the rounding of the interpolated outline. Their `gvar` data under the 1.1.0 rules is 4,118,083 bytes.

- A first rule added a master halfway wherever any rounded point would move more than a set distance from where the rounding of the interpolated outline puts it, and kept such points in place at added masters. At 2, 3 and 4 units it added 14,541, 11,584 and 9,986 masters in about 1,800 glyphs and made the `gvar` data 106%, 80% and 63% larger. Most of those points move along their edge or inside the ink, where the difference cannot be seen. Keeping them in place at the masters where cuts fade, without adding masters, already made it 18% to 26% larger.
- The rule kept counts only the on-curve cut ends that the straight line puts outside Roof Sans's ink, by their distance from its outline (`corners._stray`). Under the 1.1.0 rules 494 of the 1,930 glyphs had such a cut end more than 2 units outside, 19 more than 4 and 4 more than 8 (`˶` 9.94). With a master added halfway where it is over 2, 3 or 4 units (`corners.MAX_STICK`), and again in the halves up to three times (`corners.DRIFT_ROUNDS`):

  | `MAX_STICK` | Added masters (glyphs) | `gvar` | Glyphs over 2 / over 4 units | Largest |
  | --- | --- | --- | --- | --- |
  | none (1.1.0) | 0 | 4,118,083 | 494 / 19 | 9.94 |
  | 2 (current) | 246 (233) | +1.22% | 11 / 0 | 2.06 |
  | 3 | 65 (63) | +0.24% | 435 / 0 | 3.21 |
  | 4 | 14 (14) | +0.04% | 487 / 1 | 4.08 |

  2 units is what the acceptance criteria allow at the masters. In the 1,000 random glyphs it adds masters to 15 and 0.18% to their `gvar` data. `plan` takes 9% longer (20.2 s against 18.5 s of CPU for 200 random glyphs).
- A master added this way takes the cut lengths of the straight line (`caps_at`), so no cut changes at any other master. There, and at the masters where cuts fade, `round_masters` puts the stray cut ends back on their edges; every other point stays on the line and needs no delta.
- Two new unit tests cover it: a cut that grows along an edge turning out of the ink gets a master halfway (and none where the edge turns into the ink), and an added master keeps a cut end on its edge where the line would put it outside. Each failed on a copy with the matching defect planted (`_drifts` comparing the rounding with itself; `round_masters` dropping the stray points). `test_rounding_adds_no_ink` now allows 4 units at 625/75 and 930/90 (12 before) and samples `˶` and `ß` too. On the 1.1.0 font it fails with `$ S ß ˶ き た` at 625/75 and `˶` at 930/90.

Results on 1.1.1 (`5286dff5`):

- The build adds 386 masters to 372 glyphs, 370 of them to 355 of the 27,031 simple glyphs (39,035 added masters in 14,326 glyphs in all). 776 glyphs change: the 372, and 404 where an earlier added master now keeps a cut end on its edge. The TTF grows by 63,972 bytes, `gvar` by 63,970 and the WOFF2 by 17,564. The corners and cuts at every master 1.1.0 had stay the same, and the 776 glyphs draw the same paths in Skia as in 1.1.0 at 400/100 and 1000/100 and at `ROND` 0 (checked at 400, 650, 700 and 1000).
- Glyphs of the 27,031 with a visible sharp corner at `ROND` 100 stay 5,702 at 400 and 5,156 at 1000 and drop from 5,889 to 5,882 at 700 (corners 8,425, 9,507 and 9,072, from 8,425, 9,521 and 9,072).
- Drawn whole from the built font at 1 unit per pixel against Roof Sans (Skia, as above), glyphs that stick out:

  | Location | 1.1.0: by 2 to 4 units / by more | 1.1.1 | Largest, 1.1.0 / 1.1.1 |
  | --- | --- | --- | --- |
  | 400/100, 1000/100 | 0 / 0 | 0 / 0 | 2 / 2 |
  | 625/75 | 551 / 28 | 61 / 0 | 12 (`き ぎ`) / 4 |
  | 930/90 | 7 / 1 | 0 / 0 | 12 (`˶`) / 2 |
  | `ROND` 100 every 50 units from 450 to 950, the most at one weight | 575 (650) / 64 (700) | 119 (700) / 0 | 12 / 4 |

  Both counts leave out `Υ Ῠ Ү Ұ Ɏ` at 450 and 550, where Skia's band misses one pixel as in 1.1.0; measured by distance they stick out by 1 unit. `˶` at 925/100 sticks out by 1.0 unit by distance (10.2 in 1.1.0).
- Drawn every 50 weight units at `ROND` 50 and 100, the 776 changed glyphs change pieces or holes against Roof Sans at 155 pairs of glyph and location in 91 glyphs, against 159 in 93 for 1.1.0. The one new pair, `uni8E8D.loclJAN` at 650/50 (1.1.0 had the same change at 650/100), differs in only 1 of the 3 finer rasters of the design's scan.
- All 106 tests pass, in 7,657 s (7,060 s of it in the determinism check).

## Allo's Latin (2026-12-02 to 2026-12-03, replaced)

The earlier builds replaced 637 code points with Allo's glyphs (at 97% and then 107% of Roof Sans's cap height, stems matched by weight), composed 191 more from Allo's parts, merged Allo's OpenType features, and from 2026-12-03 scaled Roof Sans's digits to the Latin's cap height with 7,984 kerning pairs to Allo's signs. That font was 52.5 MB (WOFF2 13.7 MB). After comparing it, the owner chose Roof Sans's Latin. The Allo code was never committed.

## Moved from roof-sans (2026-12-04)

The owner chose a separate repository for Roof Rounded's code, tests, documentation and releases. At `rounded-v1.0.0`, the roof-sans tree was 113.5 MB with the TTF and web files. jsDelivr refuses GitHub repositories whose tree at the tag exceeds 50 MB, and 30 of the 249 web files returned HTTP 403. The owner first moved the web files here at `v1.0.0`. The TTF stays a release asset.

The `roof-sans/` submodule is pinned to `3972fd428adf90ddb0568c3e1f1f33dc7c273ac7`. The build reads `roof-sans/fonts/RoofSansVariable.ttf` and its adjacent `OFL.txt`. It uses `roofsans.outline`, `measure`, `sampling.WantedSampler.outline_at`, `variations.tuples_from_grid` and `finalize`. The tests also use `axis` and `sanity`. The web CLI uses `roofsans.inputs.ensure_files` and passes its own `roofsans.web.Family` to `build_web`.

When the code moved, the build here reproduced the 1.0.0 TTF byte for byte (the 1.0.0 SHA-256 above). In `dist/web/`, only the source path in the first comment of both CSS files changed, from `fonts/rounded/RoofRoundedVariable.ttf` to `fonts/RoofRoundedVariable.ttf`. All WOFF2 files and the license have the same bytes as the published build.

The four 1.0.0 release files remain on the [roof-sans release tagged rounded-v1.0.0](https://github.com/live-anywhere/roof-sans/releases/tag/rounded-v1.0.0). Later releases use `vX.Y.Z` tags and GitHub releases in this repository; the first is 1.1.0 (2026-12-06), with the cuts that stop short, and 1.1.1 (2026-12-07) adds the masters where cut ends would stray between masters.
