"""Build RoofRoundedVariable.ttf: Roof Sans with rounded corners on a ROND axis (the roofrounded-build CLI)."""

from __future__ import annotations

import argparse
from pathlib import Path

from fontTools.misc.timeTools import timestampFromString
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._f_v_a_r import Axis

from roofsans import finalize
from roofrounded import corners

DEFAULT_ROOF = Path("roof-sans/fonts/RoofSansVariable.ttf")
# Its own folder with its own OFL.txt, so it ships apart from Roof Sans.
DEFAULT_OUT = Path("fonts/RoofRoundedVariable.ttf")
VERSION = "1.101"
TIMESTAMP = timestampFromString("Mon Dec 07 00:00:00 2026")
# Allo's ROND axis: its default and its STAT labels; flag 2 makes the default one elidable.
ROND_DEFAULT = 50.0
ROND_LABELS = ((0.0, "Sharp", 0), (50.0, "Friendly", 2), (100.0, "Round", 0))


# The notices (name IDs 0, 7, 13 and 14) stay the source font's.
NAMES = {
    1: "Roof Rounded",
    2: "Regular",
    3: f"{VERSION};ROOF;RoofRounded-Regular",
    4: "Roof Rounded Regular",
    5: f"Version {VERSION}",
    6: "RoofRounded-Regular",
    25: "RoofRounded",
}


def _add_rond_axis(font: TTFont) -> None:
    """The ROND axis (0-100, default 50) in fvar and STAT; the named instances sit at 50."""
    name, fvar, stat = font["name"], font["fvar"], font["STAT"].table
    axis = Axis()
    axis.axisTag, axis.axisNameID, axis.flags = "ROND", name.addName("Roundness"), 0
    axis.minValue, axis.defaultValue, axis.maxValue = 0.0, ROND_DEFAULT, 100.0
    fvar.axes.append(axis)
    for instance in fvar.instances:
        instance.coordinates["ROND"] = axis.defaultValue
    record = otTables.AxisRecord()
    record.AxisTag, record.AxisNameID = "ROND", axis.axisNameID
    record.AxisOrdering = index = len(stat.DesignAxisRecord.Axis)
    stat.DesignAxisRecord.Axis.append(record)
    stat.DesignAxisCount = len(stat.DesignAxisRecord.Axis)
    for value, label, flags in ROND_LABELS:
        v = otTables.AxisValue()
        v.Format, v.AxisIndex, v.Flags, v.ValueNameID, v.Value = 1, index, flags, name.addName(label), value
        stat.AxisValueArray.AxisValue.append(v)
    stat.AxisValueCount = len(stat.AxisValueArray.AxisValue)
    # A variation region names every fvar axis; Roof Sans's kerning does not vary with ROND.
    regions = font["GDEF"].table.VarStore.VarRegionList
    regions.RegionAxisCount = len(fvar.axes)
    for region in regions.Region:
        rond = otTables.VarRegionAxis()
        rond.StartCoord = rond.PeakCoord = rond.EndCoord = 0.0
        region.VarRegionAxis.append(rond)


def _finalize(font: TTFont) -> None:
    name = font["name"]
    for rec in name.names:
        text = rec.toUnicode()
        renamed = text.replace("RoofSans", "RoofRounded").replace("Roof Sans", "Roof Rounded")
        if rec.nameID >= 256 and renamed != text:
            rec.string = renamed
    for name_id, text in NAMES.items():
        for platform in finalize.NAME_PLATFORMS[name_id]:
            name.setName(text, name_id, *platform)
    head = font["head"]
    head.fontRevision = float(VERSION)
    head.created = head.modified = TIMESTAMP


def build(out: Path, roof_path: Path = DEFAULT_ROOF) -> Path:
    """Write ``out`` and, next to it, the source font's OFL.txt."""
    # Read the license first: the font must not be written without it.
    ofl = (roof_path.parent / "OFL.txt").read_bytes()
    roof = TTFont(roof_path, recalcTimestamp=False)
    corners.round_font(roof)
    _add_rond_axis(roof)
    _finalize(roof)
    out.parent.mkdir(parents=True, exist_ok=True)
    roof.save(out)
    if out.parent.resolve() != roof_path.parent.resolve():
        (out.parent / "OFL.txt").write_bytes(ofl)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="roofrounded-build", description=__doc__)
    parser.add_argument("--roof", type=Path, default=DEFAULT_ROOF, help=f"built Roof Sans (default {DEFAULT_ROOF})")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"output font (default {DEFAULT_OUT})")
    args = parser.parse_args(argv)
    print(build(args.out, args.roof))
