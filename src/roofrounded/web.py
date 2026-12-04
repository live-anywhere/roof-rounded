"""Build the full Roof Rounded WOFF2 and its dynamic subsets."""

import argparse
from pathlib import Path

from roofsans import web
from roofsans.inputs import ensure_files

FAMILY = web.Family("Roof Rounded", Path("fonts/RoofRoundedVariable.ttf"), Path("dist/web"), "roofrounded")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="roofrounded-web", description=__doc__)
    parser.add_argument("--font", type=Path, default=FAMILY.source, help="built font to split")
    parser.add_argument("--out", type=Path, default=FAMILY.out, help="output directory")
    parser.add_argument("--jobs", type=int, help="parallel subset processes")
    args = parser.parse_args(argv)
    slicings = web.load_slicings(ensure_files(set(web.SLICING_ORDER)))
    result = web.build_web(args.font, slicings, args.out, args.jobs, FAMILY)
    print(f"{result.out_dir}: {len(result.chunks)} subset files")
