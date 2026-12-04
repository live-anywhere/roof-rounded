import os
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from roofrounded.build import DEFAULT_ROOF, build


FONT_FIXTURES = {"roof", "roof_path", "rounded", "rounded_path"}


def pytest_configure(config):
    config.addinivalue_line("markers", "acceptance: needs a built font")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    for item in items:
        if FONT_FIXTURES & set(getattr(item, "fixturenames", ())):
            item.add_marker(pytest.mark.acceptance)


@pytest.fixture(scope="session")
def roof_path():
    return Path(os.environ.get("ROOF_FONT") or DEFAULT_ROOF)


@pytest.fixture(scope="session")
def roof(roof_path):
    return TTFont(roof_path)


@pytest.fixture(scope="session")
def rounded_path(roof_path):
    if os.environ.get("ROOF_ROUNDED"):
        return Path(os.environ["ROOF_ROUNDED"])
    return build(Path("build/test/RoofRoundedVariable.ttf"), roof_path)


@pytest.fixture(scope="session")
def rounded(rounded_path):
    return TTFont(rounded_path)
