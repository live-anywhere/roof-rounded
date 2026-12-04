# Roof Rounded build notes (2026-12-02, revised 2026-12-03)

The owner asked for a rounded sibling of Roof Sans. The first builds took Allo's Latin and rounded everything else the way Allo rounds its own corners; on 2026-12-03 the owner chose Roof Sans's own Latin with only the rounding added (design decision 6). The current build is Roof Sans with rounded corners and a `ROND` axis. `docs/ROOF_ROUNDED_DESIGN.md` has the decisions and the method; these notes record the shared code, the measured results, and what the earlier builds and their reviews established.

## Shared code

- `WantedSampler.outline_at` samples at a normalized location. `variations.tuples_from_grid` builds `gvar` tuples on several axes, and `tuples_from_masters` now calls it.
- `uv run roofrounded-build` builds the font. The `rounded` and `rounded_path` fixtures in `tests/conftest.py` reuse a built font when `ROOF_ROUNDED` names one.
- No input or dependency is added. The Allo builds pinned Allo 1.2.1 in `inputs.lock.json` and changed `inputs.py`, `finalize.py`, `assemble.py` and `features/gdef.py` to read it; decision 6 removed all of that.
- Roof Sans is unchanged: a rebuild gives SHA-256 `4543b9dc2c157aed7a4bea8542d93e1a729b0168da3f93079a0b554fdd06d7fc` and the same `OFL.txt`.

## Results

| File | Roof Sans 1.300 | Roof Rounded 1.000 |
| --- | --- | --- |
| TTF | 16,228,900 | 50,404,372 (`fonts/RoofRoundedVariable.ttf`) |
| WOFF2 (fontTools, Brotli) | 5,739,928 | 13,853,652 |
| `gvar` | | 38,922,552 |
| Glyphs | 28,400 | 28,400 |
| Outline points | 2,120,688 | 3,566,595 |

- SHA-256 `24dcea1a3ee0f5c2b23b5426254799d09957adf4616980bfce755e46cc870b5c`. The glyph order, cmap, metrics and `GSUB`/`GPOS` are Roof Sans's; `GDEF`'s variation regions gain a `ROND` entry that is always 0. Axes `wght` 400-1000 and `ROND` 0-100 (default 50).
- The build takes about 20 minutes (1,222 s and 1,233 s in the full test run, with no other jobs) and is deterministic. The exposure probes along each cut, at most 25 weight units apart (call 3), take most of it.
- The rounding adds two points per corner, and one more where a written-out curve end is needed. The spike with Allo-like two-control corners (+3 points) gave 34.2 MB at a fixed roundness; one control point gives the same corner depth. The `ROND` axis more than doubles `gvar`: the radius grows with the weight, so each glyph needs `ROND` tuples and `wght` × `ROND` tuples. Interpolating the `ROND` change linearly between 400 and 1000 would drop about half of the interaction data, but at `ROND` 0 Han corners would then miss Roof Sans's by about 7 units at 930, so the build keeps the full grid. Cutting curves along the curve (instead of moving only their end points) moves control points by fractions of a unit, so the WOFF2 compresses less well than the first Roof Sans-Latin build's (12,164,552); probing only as far as the cut reaches (second review) rounds more corners of dense Hangul and Han, 93,137 more points than the build before it, and judging the inside of a cut by the ink it uncovers ("Ink the cut leaves covered" below) 20,612 more.
- The 1.0.0 web build produced 245 subset files totaling 18,148,656 bytes, 2.3 times Roof Sans's 7,858,660. In roof-sans, its web builder selected the family and file names from name ID 1. The original web tests ran against both families and Roof Sans's own web files stayed byte-identical. Today `uv run roofrounded-web` writes Roof Rounded's files to `dist/web/`. The split and shaping limits are described in the [Roof Sans web distribution notes](https://github.com/live-anywhere/roof-sans/blob/main/docs/ROOF_SANS_WEB_DISTRIBUTION.md).
- Tests: `ROOF_FONT=roof-sans/fonts/RoofSansVariable.ttf ROOF_ROUNDED=fonts/RoofRoundedVariable.ttf uv run pytest tests/acceptance/test_rounded.py tests/unit/test_rounded_corners.py` runs 60 tests: the determinism check builds the font twice (about 41 minutes), the rest take about 3 minutes. The corner and topology tests sample 362 simple glyphs from 383 mapped code points: Hangul, Han, kana, printable ASCII, accented letters (through their components, or whole where the build decomposed them), digits, fractions, Greek, Cyrillic, symbols, and the glyphs earlier reviews found.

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

## Allo's Latin (2026-12-02 to 2026-12-03, replaced)

The earlier builds replaced 637 code points with Allo's glyphs (at 97% and then 107% of Roof Sans's cap height, stems matched by weight), composed 191 more from Allo's parts, merged Allo's OpenType features, and from 2026-12-03 scaled Roof Sans's digits to the Latin's cap height with 7,984 kerning pairs to Allo's signs. That font was 52.5 MB (WOFF2 13.7 MB). After comparing it, the owner chose Roof Sans's Latin. The Allo code was never committed.

## Moved from roof-sans (2026-12-04)

The owner chose a separate repository for Roof Rounded's code, tests, documentation and releases. At `rounded-v1.0.0`, the roof-sans tree was 113.5 MB with the TTF and web files. jsDelivr refuses GitHub repositories whose tree at the tag exceeds 50 MB, and 30 of the 249 web files returned HTTP 403. The owner first moved the web files here at `v1.0.0`. The TTF stays a release asset.

The `roof-sans/` submodule is pinned to `3972fd428adf90ddb0568c3e1f1f33dc7c273ac7`. The build reads `roof-sans/fonts/RoofSansVariable.ttf` and its adjacent `OFL.txt`. It uses `roofsans.outline`, `measure`, `sampling.WantedSampler.outline_at`, `variations.tuples_from_grid` and `finalize`. The tests also use `axis` and `sanity`. The web CLI uses `roofsans.inputs.ensure_files` and passes its own `roofsans.web.Family` to `build_web`.

The build here reproduces the 1.0.0 TTF byte for byte with the SHA-256 above. In `dist/web/`, only the source path in the first comment of both CSS files changed, from `fonts/rounded/RoofRoundedVariable.ttf` to `fonts/RoofRoundedVariable.ttf`. All WOFF2 files and the license have the same bytes as the published build.

The four 1.0.0 release files remain on the [roof-sans release tagged rounded-v1.0.0](https://github.com/live-anywhere/roof-sans/releases/tag/rounded-v1.0.0). Later releases use `vX.Y.Z` tags and GitHub releases in this repository.
