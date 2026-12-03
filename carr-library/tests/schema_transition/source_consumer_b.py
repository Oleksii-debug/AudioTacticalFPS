"""Source-only real B consumer of a large archive made by genuine A."""
from dataclasses import asdict
import json
import importlib.metadata
from pathlib import Path
import subprocess
import sys

project, evidence = map(Path, sys.argv[1:3])
expected_source = sys.argv[3]
assert subprocess.check_output(["git", "--no-replace-objects", "rev-parse", "HEAD"], cwd=project, text=True, timeout=15).strip() == expected_source
assert sys.flags.isolated and sys.dont_write_bytecode
try:
    importlib.metadata.distribution("universal-research-library")
except importlib.metadata.PackageNotFoundError:
    pass
else:
    raise AssertionError("The source handoff requires no installed application distribution.")
sys.path[:0] = [str(project / "src"), str(project)]
from carr_library.application import LibraryApp
from carr_library.backup_capacity import capacity
from carr_library.library_backup import verify_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security._files import TrustError
from carr_library.security.schema_transition_health import _migrate_staged, HEALTH_FILE
from carr_library.security.schema_transition_snapshot import (
    backup_profile_manifest, catalog_snapshot, file_snapshot, payload_snapshot)
from carr_library.storage import revisions
assert revisions.CURRENT_SCHEMA_VERSION == 6
a = json.loads((evidence / "producer-a.json").read_text(encoding="utf-8"))
assert a["status"] == "PASS"
profile = a["capacity_profile"]
staged, backup, live = Path(a["staged_root"]), Path(a["backup_root"]), Path(a["live_root"])
assert a["staged_v5"]["bytes"] > capacity()["database"]
try:
    catalog_snapshot(staged, 5, lambda: None)
except TrustError:
    ordinary_refused = True
else:
    raise AssertionError("The ordinary profile unexpectedly admitted the large catalog.")
manifest = backup_profile_manifest(backup, a["backup_manifest_sha256"], lambda: None,
                                   capacity_profile=profile)
assert verify_backup(backup, a["backup_manifest_sha256"]) == manifest
assert catalog_snapshot(staged, 5, lambda: None, capacity_profile=profile) == a["staged_v5"]
expected = dict(database_bytes=a["staged_v5"]["bytes"],
                database_sha256=a["staged_v5"]["sha256"])
after, payload = _migrate_staged(staged, expected, lambda: None, capacity_profile=profile)
assert after["schema"] == 6 and after["bytes"] > capacity()["database"]
assert (after["legacy_sha256"], after["legacy_rows"]) == (
    a["staged_v5"]["legacy_sha256"], a["staged_v5"]["legacy_rows"])
assert payload == a["staged_payload"]
assert file_snapshot(live / "library.sqlite", capacity(profile)["database"], lambda: None) == a["live_catalog"]
assert not (Path(a["work"]) / HEALTH_FILE).exists()
app = LibraryApp(staged)
with app.read(a["workspace"]) as db:
    reference = AcademicLibrary(db, a["workspace"]).get(a["reference"]["id"])
assert json.loads(json.dumps(asdict(reference))) == dict(a["reference"], edition="")
hit, = app.search(a["workspace"], "Exactneedle")
assert hit.edition_id == a["edition_id"]
assert app.copy(a["workspace"], hit.ref, hit.revision, "quote") == "Exactneedle"
assert (app.assets_dir / manifest["assets"][0]["filename"]).read_text(encoding="utf-8") == a["source_text"]
assert payload_snapshot(staged, lambda: None, capacity_profile=profile) == payload
assert file_snapshot(live / "library.sqlite", capacity(profile)["database"], lambda: None) == a["live_catalog"]
result = dict(status="PASS", source_commit=expected_source,
              genuine_a_source=a["source_commit"], ordinary_profile_refused=ordinary_refused,
              staged_v5_bytes=a["staged_v5"]["bytes"], staged_v6=after,
              original_v5_unchanged=True, source_and_private_reference_preserved=True,
              all_non_catalog_staged_bytes_unchanged=True,
              application_build="NOT_RUN", application_install="NOT_RUN",
              installed_b_admission="NOT_RUN", windows_native_lease="NOT_RUN",
              publisher_authority="NOT_RUN")
(evidence / "consumer-b.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=False), flush=True)
