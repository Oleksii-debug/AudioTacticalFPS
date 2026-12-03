"""Source-only genuine A producer under the exact checked package loader."""
from contextlib import closing
from dataclasses import asdict
import importlib.util
import importlib.metadata
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

project, case, work_parent, evidence = map(Path, sys.argv[1:5])
expected_source = sys.argv[5]
assert subprocess.check_output(["git", "--no-replace-objects", "rev-parse", "HEAD"], cwd=project, text=True, timeout=15).strip() == expected_source
assert sys.flags.isolated and sys.dont_write_bytecode
try:
    importlib.metadata.distribution("universal-research-library")
except importlib.metadata.PackageNotFoundError:
    pass
else:
    raise AssertionError("The source handoff requires no installed application distribution.")
assert not any(name == root or name.startswith(root + ".")
               for name in sys.modules for root in ("carr_library", "bootstrap"))
entry = project / "packaging/windows_installer/schema_bridge.py"
spec = importlib.util.spec_from_file_location("reviewed_exact_a_loader", entry)
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
package, bootstrap = project / "src/carr_library", project / "bootstrap"
inventories = {name: host._inventory(path) for name, path in
               (("carr_library", package), ("bootstrap", bootstrap))}
for name, path in (("carr_library", package), ("bootstrap", bootstrap)):
    sys.meta_path.insert(0, host._ExactPackage(path, inventories[name], package_name=name))

from carr_library.application import LibraryApp
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE, capacity
from carr_library.ingest.writer_guard import writer_lease
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security.schema_transition_command import _idle_library
from carr_library.security.schema_transition_snapshot import (
    SOURCE_FINGERPRINT, backup_profile_manifest, catalog_snapshot, file_snapshot,
    payload_snapshot)
from carr_library.storage import revisions
assert revisions.CURRENT_SCHEMA_VERSION == 5 and set(revisions.SCHEMAS) == {1, 2, 3, 4, 5}

app = LibraryApp(case / "live-v5")
workspace = app.create_workspace("Synthetic large A to B handoff")
source = "Exactneedle original source. Україна & {literal}."
app.add_text(workspace, "Retained original", source)
hit, = app.search(workspace, "Exactneedle")
with app.write(workspace) as db:
    reference = AcademicLibrary(db, workspace).create(
        title="Exact private reference", edition_id=hit.edition_id,
        notes="Preserve this private note & {literal}")
with closing(sqlite3.connect(app.database)) as db:
    db.execute("CREATE TABLE capacity_fixture(payload BLOB)")
    db.execute("INSERT INTO capacity_fixture VALUES(zeroblob(?))", (capacity()["database"] + 4096,))
    db.commit()
    db.execute("DROP TABLE capacity_fixture")
    db.commit()
    assert db.execute("PRAGMA freelist_count").fetchone()[0] > 0
assert capacity()["database"] < app.database.stat().st_size < 514 * 1024**2
original = file_snapshot(app.database, capacity(LARGE_SOURCE_PROFILE)["database"], lambda: None)
work = work_parent / (".resonance-schema-" + uuid4().hex)
work.mkdir()
backup = work / "backup-v5"
with _idle_library(app.root, lambda: False), writer_lease(app.root) as writer:
    manifest_digest = create_backup(app, backup, writer_owner=writer,
                                    capacity_profile=LARGE_SOURCE_PROFILE)
    writer.check(app.root)
manifest = backup_profile_manifest(backup, manifest_digest, lambda: None,
                                   capacity_profile=LARGE_SOURCE_PROFILE)
assert verify_backup(backup, manifest_digest) == manifest
assert manifest["schema_version"] == 5 and manifest["schema_fingerprint"] == SOURCE_FINGERPRINT
assert manifest["database"]["size_bytes"] > capacity()["database"]
staged = restore_backup(backup, work / "staged-data", manifest_digest)
before = catalog_snapshot(staged, 5, lambda: None, capacity_profile=LARGE_SOURCE_PROFILE)
payload = payload_snapshot(staged, lambda: None, capacity_profile=LARGE_SOURCE_PROFILE)
assert file_snapshot(app.database, capacity(LARGE_SOURCE_PROFILE)["database"], lambda: None) == original
for name, path in (("carr_library", package), ("bootstrap", bootstrap)):
    host._loaded_origins(path, inventories[name], package_name=name)
    assert host._inventory(path) == inventories[name]
result = dict(status="PASS", source_commit=expected_source, source_only=True,
              exact_loader_backup_executed=True, real_maintenance_gate=True,
              package_files={name: len(value) for name, value in inventories.items()},
              live_root=str(app.root), live_catalog=original, work=str(work),
              staged_root=str(staged), backup_root=str(backup),
              backup_manifest_sha256=manifest_digest, capacity_profile=LARGE_SOURCE_PROFILE,
              staged_v5=before, staged_payload=payload, workspace=workspace,
              reference=asdict(reference), source_text=source, edition_id=hit.edition_id,
              application_build="NOT_RUN", application_install="NOT_RUN",
              windows_operator_admission="NOT_RUN")
(evidence / "producer-a.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=False), flush=True)
