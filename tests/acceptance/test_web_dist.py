"""Roof Rounded's dynamic subsets must cover the full font and shape like it.

A browser shapes each run of characters with the subset file that holds them. The
shaping tests split each sample the same way and compare the glyphs and positions
with the full font. The samples avoid the known cross-file limits listed in
roof-sans/docs/ROOF_SANS_WEB_DISTRIBUTION.md.
"""

import io
import os
import re
from functools import cache
from pathlib import Path

import pytest
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.unicodedata import mirrored

from roofrounded.web import FAMILY
from roofsans import web
from roofsans.inputs import ensure_files

FACE_RE = re.compile(r"src: url\('\./([^']+)'\) format\('woff2'\);\n  unicode-range: ([^;]+);")


@pytest.fixture(scope="session")
def family(rounded):
    assert rounded["name"].getDebugName(1) == FAMILY.name, f"the font under test is not {FAMILY.name}"
    return FAMILY


@pytest.fixture(scope="session")
def web_dir(rounded_path, family):
    existing = os.environ.get("ROOF_ROUNDED_WEB")
    if existing and Path(existing).resolve() != family.out.resolve():
        return Path(existing)
    # Compare the published files to a separate build even when the variable names dist/web.
    slicings = web.load_slicings(ensure_files(set(web.SLICING_ORDER)))
    return web.build_web(rounded_path, slicings, Path("build/test-web"), family=family).out_dir


@pytest.fixture(scope="session")
def faces(web_dir, family):
    """(file, code points) for each @font-face of the dynamic subset CSS."""
    css = (web_dir / family.subset_css).read_text(encoding="utf-8")
    return [(web_dir / url, web.parse_unicode_range(rng)) for url, rng in FACE_RE.findall(css)]

@pytest.fixture(scope="session")
def chunk_of(faces):
    return {cp: path for path, cps in faces for cp in cps}


@cache
def sfnt(path: Path) -> bytes:
    font = TTFont(path)
    font.flavor = None
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def shape(data: bytes, cps: list[int], start: int, end: int, script: str, lang: str, wght: float):
    font = hb.Font(hb.Face(data))
    font.set_variations({"wght": wght})
    buf = hb.Buffer()
    buf.add_codepoints(cps, start, end - start)
    buf.direction, buf.script, buf.language = "ltr", script, lang
    hb.shape(font, buf)
    return [
        (font.glyph_to_string(i.codepoint), i.cluster, p.x_advance, p.x_offset, p.y_offset)
        for i, p in zip(buf.glyph_infos, buf.glyph_positions)
    ]


def is_variation_selector(cp: int) -> bool:
    return 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF


def shape_split(chunk_of, text: str, script: str, lang: str, wght: float):
    """Shape ``text`` as a browser would with the dynamic subset: one run per file.

    A variation selector stays in the run of the character before it.
    """
    cps = [ord(c) for c in text]
    files = []
    for cp in cps:
        files.append(files[-1] if is_variation_selector(cp) and files else chunk_of[cp])
    out, start = [], 0
    for end in range(1, len(cps) + 1):
        if end == len(cps) or files[end] != files[start]:
            out += shape(sfnt(files[start]), cps, start, end, script, lang, wght)
            start = end
    return out


def uvs_entries(font: TTFont) -> list[tuple[int, int, str | None]]:
    """(selector, base, glyph name or None for the default glyph) for every variation sequence."""
    return sorted(
        (selector, base, glyph)
        for table in font["cmap"].tables if table.format == 14
        for selector, entries in table.uvsDict.items()
        for base, glyph in entries
    )


def test_subset_files_partition_the_font(rounded, faces, web_dir):
    cmap = rounded.getBestCmap()
    claimed = [cp for _, cps in faces for cp in cps]
    assert len(claimed) == len(set(claimed)), "a code point is in two @font-face rules"
    assert set(claimed) == set(cmap)
    files = sorted((web_dir / web.SUBSET_DIR).glob("*.woff2"))
    assert sorted(path for path, _ in faces) == files


def test_each_subset_file_holds_exactly_its_range(rounded, family, faces):
    """Each file maps its range, plus the bidi mirror of a bracket in it (fontTools' bidi closure)."""
    axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in rounded["fvar"].axes]
    full = set(rounded.getBestCmap())
    for path, cps in faces:
        part = TTFont(path)
        mirrors = {m for cp in cps if (m := mirrored(cp)) is not None} & full
        assert set(part.getBestCmap()) == cps | mirrors, path.name
        assert {"fvar", "gvar", "STAT"} <= set(part.keys()), path.name
        assert [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in part["fvar"].axes] == axes
        assert part["name"].getDebugName(1) == family.name


def test_variation_sequences_stay_with_their_base(rounded, faces, chunk_of):
    """Each variation sequence of the font is in the file that holds its base character."""
    source = uvs_entries(rounded)
    assert len(source) == 524
    found = {path: set(uvs_entries(TTFont(path))) for path, _ in faces}
    for entry in source:
        assert entry in found[chunk_of[entry[1]]], [hex(v) if isinstance(v, int) else v for v in entry]
    assert sum(len(v) for v in found.values()) == len(source)


@pytest.mark.parametrize("wght", [400, 1000])
def test_variation_sequences_shape_like_the_font(rounded, rounded_path, chunk_of, wght):
    by_selector: dict[int, list[int]] = {}
    for selector, base, _ in uvs_entries(rounded):
        by_selector.setdefault(selector, []).append(base)
    text = "".join(chr(b) + chr(s) for s, bases in by_selector.items() for b in bases[:4])
    cps = [ord(c) for c in text]
    whole = shape(rounded_path.read_bytes(), cps, 0, len(cps), "Hani", "ja", wght)
    assert any(".uv" in g[0] for g in whole)  # the sample selects variant glyphs
    assert shape_split(chunk_of, text, "Hani", "ja", wght) == whole


def test_css_declares_the_weight_range(web_dir, family):
    for name in (family.full_css, family.subset_css):
        css = (web_dir / name).read_text(encoding="utf-8")
        assert css.count("font-weight: 400 1000;") == css.count("@font-face"), name
        assert css.count(f"font-family: '{family.name}';") == css.count("@font-face"), name


def test_license_ships_with_the_web_fonts(rounded_path, web_dir, family):
    """The web files carry the font's OFL.txt (copyright, trademark notices, license text)."""
    assert (web_dir / web.LICENSE_NAME).read_bytes() == (rounded_path.parent / web.LICENSE_NAME).read_bytes()
    for name in (family.full_css, family.subset_css):
        assert f"see {web.LICENSE_NAME}" in (web_dir / name).read_text(encoding="utf-8").split("\n", 2)[1]


def test_full_woff2_is_the_font(rounded, web_dir, family):
    woff2 = TTFont(web_dir / family.full_woff2)
    assert woff2.flavor == "woff2"
    assert sorted(woff2.keys()) == sorted(rounded.keys())
    assert woff2.getGlyphOrder() == rounded.getGlyphOrder()
    assert woff2.getBestCmap() == rounded.getBestCmap()


# (text, OpenType script, BCP 47 language). Each must shape the same split and whole.
SAMPLES = [
    ("Roof Sans: A-B, a:b, 12:30 — “quoted” (it’s) fine… @home #1", "Latn", "en"),
    ("e\u0301 a\u0308 n\u0303 o\u0302 A\u030a", "Latn", "vi"),
    ("It’s l·l “ok” ‘ok’ 2’3", "Latn", "zh-Hans"),
    ("「東京」へ行きます。（テスト）『確認』【注意】〈山〉《本》　終わり",
     "Hani", "ja"),
    ("直骨安！：；？「中文」测试“引号”。", "Hani", "zh-Hans"),
    ("大韓民國 漢字 新聞 社會 經濟 文化 神 骨", "Hani", "ko"),
    ("다람쥐 헌 쳇바퀴에 타고파 키스의 고유조건은 입술끼리 만나야 하고", "Hang", "ko"),
    ("Ελληνικά", "Grek", "el"),
    ("Русский язык", "Cyrl", "ru"),
]


@pytest.mark.parametrize("wght", [400, 700, 1000])
@pytest.mark.parametrize("text,script,lang", SAMPLES, ids=[s[2] + "-" + s[1] for s in SAMPLES])
def test_split_shaping_matches_the_font(rounded_path, chunk_of, text, script, lang, wght):
    cps = [ord(c) for c in text]
    whole = shape(rounded_path.read_bytes(), cps, 0, len(cps), script, lang, wght)
    assert shape_split(chunk_of, text, script, lang, wght) == whole


def test_decomposed_letter_outside_latin_keeps_its_mark(rounded_path, chunk_of):
    """Known limit: i + U+0323 composes to U+1ECB in the full font, which is in latin-ext.

    Split, the latin file has no U+1ECB, so the base and the mark stay separate and the
    mark attaches by GPOS instead.
    """
    text = "i\u0323"
    whole = shape(rounded_path.read_bytes(), [ord(c) for c in text], 0, len(text), "Latn", "vi", 400)
    split = shape_split(chunk_of, text, "Latn", "vi", 400)
    assert [g[0] for g in whole] == ["uni1ECB"]
    assert [g[0] for g in split] == ["i", "dotbelowcomb"]
    assert split[1][3] != 0 and split[1][2] == 0  # positioned on the base, zero advance


def test_language_forms_survive_the_split(rounded_path, chunk_of):
    """The samples exercise locl: the ko, zh-Hans, and ja forms differ in the full font."""
    def names(text, script, lang):
        cps = [ord(c) for c in text]
        return [g[0] for g in shape(rounded_path.read_bytes(), cps, 0, len(cps), script, lang, 400)]

    ko_text, zh_text, ja_text = SAMPLES[5][0], SAMPLES[4][0], SAMPLES[3][0]
    assert names(ko_text, "Hani", "ko") != names(ko_text, "Hani", "ja")
    assert names(zh_text, "Hani", "zh-Hans") != names(zh_text, "Hani", "ja")
    assert names(ja_text, "Hani", "ja") != names(ja_text, "Hani", "ko")
    zh_latin = SAMPLES[2][0]
    assert names(zh_latin, "Latn", "zh-Hans") != names(zh_latin, "Latn", "en")


def test_committed_dist_matches_a_fresh_build(web_dir, family):
    """The published files match the web build of Roof Rounded byte for byte."""
    published = family.out
    fresh = sorted(p.relative_to(web_dir) for p in web_dir.rglob("*") if p.is_file())
    committed = sorted(p.relative_to(published) for p in published.rglob("*") if p.is_file())
    assert fresh == committed
    for rel in fresh:
        assert (web_dir / rel).read_bytes() == (published / rel).read_bytes(), rel
