"""Bounded progress markers for the unchanged required audio pytest selection.

The wrapper forwards every argument and pytest's actual exit status. It exposes
the last active test without printing potentially very long parameter IDs.
"""
import json
from pathlib import Path
import sys
import time

import pytest


class CaseProgress:
    @staticmethod
    def _write_marker(name, line):
        # Collection preflight creates this directory before any case starts.
        # Persist in the child so the parent need not rewrite every output line.
        (Path('audio-ci-results') / name).write_text(line[:512] + '\n', encoding='utf-8')

    def pytest_sessionstart(self, session):
        self.reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        self.number = 0

    def pytest_collection_finish(self, session):
        # CPython's Windows putenv checks name=value in UTF-16 code units.
        # Include pytest's longest phase suffix and a terminating NUL.
        limit = 32767
        maximum_value = maximum_assignment = oversized = 0
        labels = []
        for item in session.items:
            value = (item.nodeid + " (teardown)").replace("\x00", "(null)")
            value_units = len(value.encode("utf-16-le", errors="surrogatepass")) // 2 + 1
            assignment_units = len("PYTEST_CURRENT_TEST=") + value_units
            maximum_value = max(maximum_value, value_units)
            maximum_assignment = max(maximum_assignment, assignment_units)
            if assignment_units > limit:
                oversized += 1
                if len(labels) < 10:
                    labels.append(item.nodeid.partition("[")[0][:240])
        report = dict(
            collected=len(session.items),
            limit_utf16_units=limit,
            max_value_utf16_units_with_nul=maximum_value,
            max_assignment_utf16_units_with_nul=maximum_assignment,
            oversized_count=oversized,
            oversized_labels=labels,
        )
        destination = Path("audio-ci-results") / "audio-collection.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")
        self.reporter.write_line("COLLECTION_PREFLIGHT " + json.dumps(report, sort_keys=True))
        if oversized:
            raise pytest.UsageError(
                f"{oversized} test IDs exceed the Windows PYTEST_CURRENT_TEST limit; "
                "provide explicit short parameter IDs without changing test inputs."
            )

    def pytest_runtest_logstart(self, nodeid, location):
        self.number += 1
        self.started = time.monotonic()
        label = nodeid.partition("[")[0][:240]
        line = f"CASE_START {self.number:03d} {label}"
        self._write_marker('audio-source-last-start.txt', line)
        self.reporter.write_line(line)

    def pytest_runtest_logfinish(self, nodeid, location):
        elapsed = time.monotonic() - self.started
        line = f"CASE_END {self.number:03d} {elapsed:.3f}s"
        self._write_marker('audio-source-last-end.txt', line)
        self.reporter.write_line("")
        self.reporter.write_line(line)


if __name__ == "__main__":
    raise SystemExit(pytest.main(sys.argv[1:], plugins=[CaseProgress()]))
