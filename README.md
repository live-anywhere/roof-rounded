# Roof Rounded web fonts

Roof Rounded is a rounded sibling of [Roof Sans](https://github.com/live-anywhere/roof-sans): Roof Sans's glyphs, metrics and OpenType features with rounded corners, and a roundness axis `ROND` 0–100 (default 50) next to `wght` 400–1000. It is built in the roof-sans repository (`uv run roofsans-rounded`; the design is in its `docs/ROOF_ROUNDED_DESIGN.md`).

This repository holds only the web files, so that jsDelivr can serve them: jsDelivr refuses a GitHub repository whose tree is over 50 MB, and Roof Rounded's TTF alone is 50.4 MB. For apps, download the TTF from the [Roof Rounded 1.0.0 release](https://github.com/live-anywhere/roof-sans/releases/tag/rounded-v1.0.0) of roof-sans.

## Web usage

```html
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/live-anywhere/roof-rounded@v1.0.0/dist/web/roofrounded-dynamic-subset.css">
```

```css
body { font-family: 'Roof Rounded', sans-serif; }
.rounder { font-variation-settings: "ROND" 80; }
```

- `roofrounded-dynamic-subset.css` splits the font into 245 WOFF2 files, each listed with a `unicode-range`; a browser downloads only the files that hold characters on the page. `roofrounded.css` loads the whole font (13.9 MB) as one file instead.
- Weights 400–1000 come from the `wght` axis (`font-weight: 400 1000`). Language forms follow the HTML `lang` attribute, and the shaping limits across subset files are Roof Sans's: see `docs/ROOF_SANS_WEB_DISTRIBUTION.md` in roof-sans.

## Contents

| Path | What it is |
| --- | --- |
| `dist/web/` | The output of `roofsans-web --font fonts/rounded/RoofRoundedVariable.ttf` in roof-sans. Do not edit it by hand. |
| `OFL.txt` | The license, the same file as `dist/web/OFL.txt`. |

The tag `vX.Y.Z` here is Roof Rounded X.Y.Z, released in roof-sans as `rounded-vX.Y.Z`.

## License

The fonts are licensed under the SIL Open Font License 1.1 (`OFL.txt`), with Roof Sans's copyright and trademark notices.
