# Roof Rounded

Roof Rounded gives [Roof Sans](https://github.com/live-anywhere/roof-sans) rounded corners. One variable font holds both axes. Weight (`wght`) runs from 400 to 1000. Roundness (`ROND`) runs from 0 (Roof Sans's sharp outlines) through 50 (the default) to 100 (the roundest). Horizontal text keeps Roof Sans's glyphs, spacing, kerning and OpenType features. In vertical text, rounding can move a glyph's vertical origin by a few units. See the [design](docs/ROOF_ROUNDED_DESIGN.md) and [build notes](docs/ROOF_ROUNDED_BUILD_NOTES.md).

## Specimen page

`site/index.html` is the public specimen page: a roundness and weight tester, a comparison with Roof Sans and the usage notes. GitHub Pages publishes it from `main` at <https://live-anywhere.github.io/roof-rounded/> once Pages is enabled for the repository. The Pages workflow copies `dist/web/` next to the page as `web/`, so the page loads this repository's own web build. Preview it locally the same way:

```sh
rm -rf build/site && mkdir -p build/site && cp -R site/. build/site/ && cp -R dist/web build/site/web && uv run python -m http.server 8766 --bind 0.0.0.0 -d build/site
```

## Build and test

Clone with the pinned Roof Sans submodule, then run the commands from the repository root. An existing clone can populate the submodule with `git submodule update --init`.

```sh
git clone --recurse-submodules https://github.com/live-anywhere/roof-rounded.git
cd roof-rounded
uv sync
uv run roofrounded-build
uv run roofrounded-web
```

The font build reads `roof-sans/fonts/RoofSansVariable.ttf` and its adjacent license. It writes `fonts/RoofRoundedVariable.ttf` and `fonts/OFL.txt` in about 20 minutes. The web build downloads and verifies the slicing inputs, then writes the full WOFF2, 245 WOFF2 subsets, two stylesheets and the license to `dist/web/` in about 80 seconds.

```sh
uv run pytest -m "not acceptance"
ROOF_ROUNDED=fonts/RoofRoundedVariable.ttf uv run pytest
```

The first command runs the corner unit tests. The second runs the full suite, including the two-build determinism check and a byte comparison of a fresh web build against `dist/web/`. Without `ROOF_ROUNDED`, the tests build their own TTF in `build/test/`.

## Web usage

```html
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/live-anywhere/roof-rounded@v1.0.0/dist/web/roofrounded-dynamic-subset.css">
```

```css
body { font-family: 'Roof Rounded', sans-serif; }
.rounder {
  font-weight: 700;
  font-variation-settings: "ROND" 80;
}
```

The browser uses each subset's `unicode-range` to download just the subsets needed for the page. Both axes work in every subset. Set the HTML `lang` attribute for language-specific glyph forms. To load one WOFF2 (13.9 MB) and shape across subset boundaries, use `roofrounded.css` from the same directory. The [web distribution notes](https://github.com/live-anywhere/roof-sans/blob/main/docs/ROOF_SANS_WEB_DISTRIBUTION.md) describe the split and its shaping limits.

## Flutter usage

Download `RoofRoundedVariable.ttf` from the [1.0.0 release](https://github.com/live-anywhere/roof-sans/releases/tag/rounded-v1.0.0) or build it locally. Register the single asset in your app's `pubspec.yaml`.

```yaml
flutter:
  fonts:
    - family: Roof Rounded
      fonts:
        - asset: assets/fonts/RoofRoundedVariable.ttf
```

```dart
import 'dart:ui' show FontVariation;
import 'package:flutter/painting.dart';

const style = TextStyle(
  fontFamily: 'Roof Rounded',
  fontVariations: [FontVariation('wght', 700), FontVariation('ROND', 80)],
);
```

## Update Roof Sans

Choose a Roof Sans commit deliberately. From the repository root, replace `<commit>` with its SHA and update the submodule pin.

```sh
git -C roof-sans fetch origin
git -C roof-sans checkout --detach <commit>
git add roof-sans
uv lock
uv sync
uv run roofrounded-build
uv run roofrounded-web
ROOF_ROUNDED=fonts/RoofRoundedVariable.ttf uv run pytest
```

Roof Sans supplies the source font, license and shared build code. A new source font changes Roof Rounded. Review the rebuilt web files and the notices, keep the root `OFL.txt` identical to `fonts/OFL.txt`, and include the pin, any lockfile change and the rebuilt distribution together.

## Release

The 50.4 MB TTF ships as a release asset. The repository excludes `fonts/` so jsDelivr can serve the tagged tree within its 50 MB repository limit and 20 MB limit per file. The 1.0.0 assets stay on roof-sans's [rounded-v1.0.0 release](https://github.com/live-anywhere/roof-sans/releases/tag/rounded-v1.0.0). Publish later releases here.

1. Set the package and font versions for X.Y.Z and update the lockfile. Rebuild the TTF and web files from the committed submodule pin with the commands above. Run the full tests.
2. Commit the rebuilt `dist/web/` and the release changes. Tag that commit `vX.Y.Z` and push the commit and tag.
3. Create a GitHub release here at that tag. Attach `fonts/RoofRoundedVariable.ttf`, `dist/web/woff2/RoofRoundedVariable.woff2`, a zip of `dist/web/` named `roof-rounded-web-X.Y.Z.zip`, and `OFL.txt`.
4. Request every published web file through jsDelivr. Run this from the tagged checkout, with the actual tag in `tag`. Each GET must succeed.

```sh
tag=vX.Y.Z
git ls-files dist/web | while IFS= read -r file; do
  curl --fail --silent --show-error --location --output /dev/null \
    "https://cdn.jsdelivr.net/gh/live-anywhere/roof-rounded@${tag}/${file}" || exit 1
done
```

## License

The fonts use the SIL Open Font License 1.1 with the copyright and trademark notices of the Roof Sans build they came from. Keep the font license with redistributed files. The build code and tests use the MIT license. See [OFL.txt](OFL.txt) and [LICENSE](LICENSE).
