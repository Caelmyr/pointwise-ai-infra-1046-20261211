import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from roundkey.gateway.service import Gateway


FIXTURE = Path(__file__).resolve().parents[1] / "data" / "maintenance.json"


def fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def compact():
    return copy.deepcopy(fixture()["releases"][1])


def items(page):
    return [row["item"] for row in page["items"]]


class PathsCase(unittest.TestCase):
    def location(self):
        directory = self.enterContext(TemporaryDirectory())
        return Path(directory) / "index.db"


class FixtureCase(PathsCase):
    def setUp(self):
        self.gateway = self.enterContext(Gateway())
        self.load = self.gateway.load(FIXTURE)
