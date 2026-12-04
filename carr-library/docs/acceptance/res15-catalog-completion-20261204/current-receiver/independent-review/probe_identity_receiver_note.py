"""Independent exact-source catalog acknowledgement / journal identity probe."""
import argparse
import contextlib
import errno
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True, type=Path)
parser.add_argument("--ref", required=True)
parser.add_argument("--output", required=True, type=Path)
args = parser.parse_args()
repo, head = args.source.resolve(), args.ref
paths = [
    "carr-library/src/carr_library/ingest/pipeline.py",
    "carr-library/src/carr_library/ingest/streamed_ingest.py",
    "carr-library/src/carr_library/ingest/file_pdf_ingest.py",
    "carr-library/tests/ingest/test_res12_catalog_commit.py",
]

def source_identity():
    blobs = {}
    for path in paths:
        expected = subprocess.check_output(["git", "show", head + ":" + path], cwd=repo)
        assert (repo / path).read_bytes() == expected, path
        blobs[path] = subprocess.check_output(
            ["git", "rev-parse", head + ":" + path], cwd=repo, text=True).strip()
    return blobs

before = source_identity()
sys.path[:0] = [str(repo / "carr-library/src"), str(repo / "carr-library")]
spec = importlib.util.spec_from_file_location("independent_catalog_fixture", repo / paths[-1])
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
results = []
for route in ("ordinary", "streamed", "file-pdf"):
    with tempfile.TemporaryDirectory(prefix="res2140-identity-") as directory:
        root = Path(directory)
        source, steps = fixture._source(root, route)
        original_source = source.read_bytes()
        target, journal = root / "catalog.sqlite", root / "imports.sqlite"
        primary = OSError(errno.EIO, "catalog acknowledgement")
        flags = {"armed": False, "fired": False, "mutated": False}
        original_connect = sqlite3.connect

        class Fault(sqlite3.Connection):
            def commit(self):
                if flags["armed"]:
                    flags["armed"] = False
                    flags["fired"] = True
                    super().commit()
                    raise primary
                return super().commit()

        def connect(database, *positional, **keywords):
            if database == target:
                keywords["factory"] = Fault
            return original_connect(database, *positional, **keywords)

        with patch.object(sqlite3, "connect", connect):
            with contextlib.closing(fixture.Storage(target)) as storage:
                with contextlib.closing(fixture._engine(journal, storage, route)) as ingest:
                    job = ingest.start("A", "edition", root, source.name)
                    assert ingest.run("A", job, root, source.name,
                                      max_steps=steps)["state"] == "pending"
                    checkpoints = fixture._checkpoints(ingest, job)
                    original_transaction = ingest.transaction

                    @contextlib.contextmanager
                    def transaction():
                        if flags["fired"] and not flags["mutated"]:
                            assert not ingest.db.in_transaction
                            flags["mutated"] = True
                            ingest.db.execute(
                                "UPDATE job SET edition=? WHERE id=?",
                                ("changed-edition", job))
                        with original_transaction():
                            yield

                    ingest.transaction = transaction
                    flags["armed"] = True
                    try:
                        ingest.run("A", job, root, source.name)
                    except OSError as caught:
                        assert caught is primary
                    else:
                        raise AssertionError("Original catalog error was not retained")
                    row = dict(ingest._job("A", job))
                    catalog = dict(storage.db.execute(
                        "SELECT * FROM revision WHERE id=?", (job,)).fetchone())
                    assert flags["fired"] and flags["mutated"]
                    assert row["edition"] == "changed-edition"
                    assert catalog["edition"] == "edition"
                    assert fixture._checkpoints(ingest, job) == checkpoints
                    assert source.read_bytes() == original_source
                    assert not storage.db.in_transaction and not ingest.db.in_transaction
                    results.append({
                        "route": route,
                        "real_commit_then_EIO": flags["fired"],
                        "journal_mutation_before_reconciliation": flags["mutated"],
                        "journal_edition": row["edition"],
                        "catalog_edition": catalog["edition"],
                        "state": row["state"],
                        "error": row["error"],
                        "same_primary": True,
                        "checkpoints_unchanged": True,
                        "source_bytes_unchanged": True,
                        "transactions_settled": True,
                        "false_completion": row["state"] in ("complete", "superseded"),
                        "notes": primary.__notes__,
                    })

assert source_identity() == before
passed = all(row["state"] == "pending" and not row["false_completion"]
             and any("publication reconciliation did not finish" in note for note in row["notes"])
             for row in results)
result = {
    "schema": "resonance.independent-journal-identity-probe/1",
    "source_commit": head,
    "source_blobs": before,
    "scope": "Three actual SQLite probes: exact durable catalog COMMIT, original EIO, "
             "journal edition corruption before reconciliation; no product modification.",
    "status": "PASS_REFUSED_MISMATCH" if passed else "FINDING_FALSE_COMPLETION",
    "results": results,
}
encoded = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
with args.output.open("xb") as stream:
    stream.write(encoded)
print(encoded.decode(), end="")
raise SystemExit(0 if passed else 1)

