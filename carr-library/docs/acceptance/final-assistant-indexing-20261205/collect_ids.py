"""Collect exact whole-module identities without executing test bodies."""
import json
import os
from pathlib import Path
import sys

import pytest


project = Path(sys.argv[1]).resolve()
destination = Path(sys.argv[2]).resolve()
modules = sys.argv[3:]
os.chdir(project)
sys.path[:0] = [str(project / "src"), str(project)]

import carr_library

origin = Path(carr_library.__file__).resolve()
assert origin.is_relative_to(project / "src"), origin


class Inventory:
    def __init__(self):
        self.ids = []
        self.adverse = []

    def pytest_collection_finish(self, session):
        self.ids = [item.nodeid for item in session.items]

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.adverse.append({"nodeid": report.nodeid, "outcome": report.outcome})


inventory = Inventory()
exit_code = pytest.main(
    ["--collect-only", "-q", "-p", "no:cacheprovider", "-o", "addopts=", *modules],
    plugins=[inventory],
)
assert len(inventory.ids) == len(set(inventory.ids)), "Duplicate collected IDs"
result = {
    "project": str(project),
    "origin": str(origin),
    "modules": modules,
    "exit_code": int(exit_code),
    "adverse": inventory.adverse,
    "count": len(inventory.ids),
    "ids": inventory.ids,
}
destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
if exit_code or inventory.adverse:
    raise SystemExit(1)
