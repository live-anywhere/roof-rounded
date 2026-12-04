# Agent notes for Roof Rounded

Read [the design](docs/ROOF_ROUNDED_DESIGN.md) for the rounding rules and acceptance criteria, and [the build notes](docs/ROOF_ROUNDED_BUILD_NOTES.md) for measurements, tolerances and release history.

## Commands

Run these from the repository root.

```sh
git submodule update --init
uv sync
uv run roofrounded-build
uv run roofrounded-web
uv run pytest -m "not acceptance"
ROOF_ROUNDED=fonts/RoofRoundedVariable.ttf uv run pytest
```

`--roof` and `--out` select the input and output TTF for the font build. The web build accepts `--font`, `--out` and `--jobs`. It reads verified slicing inputs under `inputs/`. The font build takes about 20 minutes and the web build about 80 seconds.

## Rules

- The owner commits. Agents must not commit, stash or reset. An explicit request from the owner to make a release authorizes the release commits and tags in the README.
- Never edit files inside `roof-sans/`. Change the submodule pin only on purpose. A pin change can alter the input TTF, notices, shared algorithms or pinned dependencies. Sync dependencies, rebuild both outputs and rerun the full suite.
- Keep the tagged repository tree under 50 MB so jsDelivr can serve it. Never commit `fonts/`. The TTF ships as a release asset.
- `dist/web/` is the web build of Roof Rounded from the committed Roof Sans pin. Regenerate it after a font change. Every file must match a fresh build byte for byte. Include the generated distribution with the change.
- The font build is deterministic. Keep the dependency versions locked, the timestamp fixed and the point and glyph order reproducible. Record the SHA-256 when a font changes. Document a dependency or design change in the build notes with its reason and measurements.
- Keep the source font's notices (name IDs 0, 7, 13 and 14). The build copies the `OFL.txt` next to the Roof Sans input, and the web build copies that file again. The root copy must have the same bytes. Font files are OFL 1.1 and code is MIT.
- Roof Rounded must shape like Roof Sans. Preserve its glyph order, cmap, horizontal advances, OpenType behavior and overlap flags. Keep the sharp outlines at `ROND` 0 within the design's tolerance. The design records the limits for vertical origins and interpolated outlines.
- `site/index.html` states facts about the font: version, glyph count, axis ranges, release file names and sizes, the subset count, the copyright and trademark notices and the Roof Sans version it is compared with. Update them with every font change or release.
- There is no `dev` branch or test CI in this repository. The only workflow publishes the specimen page from `main`. Merge work branches into `main` after the full tests pass locally.

## Tests

`tests/conftest.py` marks tests that use font fixtures as acceptance tests. The unit tests run without building a font. The source fixture reads `ROOF_FONT` or the submodule's `fonts/RoofSansVariable.ttf`. Without `ROOF_ROUNDED` the Rounded fixture builds into `build/test/`. Web tests build into `build/test-web/`. Set `ROOF_ROUNDED_WEB` to a separate web build to reuse it. The committed distribution is compared with a separate build.

Measure advances at a variation location from the phantom points or a fontTools instance. Reading `TTGlyphSet[name].width` before drawing the glyph returns the default advance.
