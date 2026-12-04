"""Bound the actual preflight input stream, including duplicate SHA256 digests."""
from hashlib import sha256
from itertools import repeat

import pytest

from carr_library.ingest import batch_scan

@pytest.fixture(params=["legacy", "paged"])
def scan(request, tmp_path, monkeypatch):
    monkeypatch.setattr(batch_scan, "MAX_EXISTING_ASSETS", 3)
    source = tmp_path / "Ґанок.txt"
    source.write_text("Ґанок і ĺ.", encoding="utf-8")
    def run(values, **options):
        if request.param == "legacy":
            return batch_scan.scan_paths([source], existing_assets=values, **options)
        return batch_scan.scan_paths_page([source], existing_assets=values, **options).rows
    return run, source

@pytest.mark.parametrize("kind", ["repeated", "distinct"])
def test_over_budget_stops_before_source_and_before_fifth_entry(scan, monkeypatch, kind):
    run, _ = scan
    monkeypatch.setattr(batch_scan, "planned_snapshot",
                        lambda *a: pytest.fail("Source opened before validating inventory"))
    def stream():
        for c in "abcd":
            yield (c if kind == "distinct" else "a") * 64
        pytest.fail("Read beyond first excess inventory entry")
    with pytest.raises(ValueError, match="Too many existing assets"):
        run(stream())

def test_exact_budget_preserves_duplicate_classification(scan):
    run, source = scan
    digest = sha256(source.read_bytes()).hexdigest()
    rows = run(repeat(digest, 3))
    assert len(rows) == 1
    assert rows[0]["state"] == "duplicate"
    assert rows[0]["duplicate_of"] == "existing:" + digest

def test_other_inventory_does_not_merge_source(scan):
    run, source = scan
    rows = run(repeat("a" * 64, 3))
    assert len(rows) == 1 and rows[0]["state"] == "queued"
    assert rows[0]["manifest"]["sha256"] == sha256(source.read_bytes()).hexdigest()

def test_malformed_digest_rejected_before_source(scan, monkeypatch):
    run, _ = scan
    monkeypatch.setattr(batch_scan, "planned_snapshot",
                        lambda *a: pytest.fail("Source opened before validating inventory"))
    with pytest.raises(ValueError, match="SHA256"):
        run(["A" * 64])

def test_cancel_during_inventory_preserves_no_source_reads(scan, monkeypatch):
    run, _ = scan
    monkeypatch.setattr(batch_scan, "planned_snapshot",
                        lambda *a: pytest.fail("Source opened after cancellation"))
    cancelled = False
    def stream():
        nonlocal cancelled
        yield "a" * 64
        cancelled = True
        yield "b" * 64
        pytest.fail("Inventory consumed after cancellation")
    with pytest.raises(InterruptedError):
        run(stream(), cancelled=lambda: cancelled)
