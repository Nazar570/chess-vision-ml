import json

import pytest

from tests.helpers import FIXTURES, load_elements


@pytest.fixture(scope="session")
def qc_elements():
    return load_elements("qc_game_pages_8_10_elements.json")


@pytest.fixture(scope="session")
def workbook_elements():
    return load_elements("workbook_pages_elements.json")


@pytest.fixture(scope="session")
def qc_study():
    return json.loads((FIXTURES / "qc_game_pages_8_10_study.json").read_text())
