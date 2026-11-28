"""Real released-format evidence, current-owner adoption and passive recovery.

The old request envelope is explicitly authored from its released schema.
Its original/journal/checkpoint bytes come from the real current strict-UTF8
Ingest producer; no old executable, queue or publication authority is revived.
"""
from contextlib import closing
from dataclasses import asdict, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
from uuid import uuid4

import pytest

from tests.storage.backup_compat_fixture import released_v5_snapshot

from carr_library.application import LibraryApp, _CatalogPublisher
from carr_library.catalog.intake import snapshot
from carr_library.catalog.registration import Registration
from carr_library.extract.page_ocr import Config
from carr_library.ingest.pipeline import Ingest, canonical
from carr_library.ingest import historical_adoption as adopting
from carr_library.ingest.historical_identity import (
    HistoricalImportBudget, ORIGIN_SCHEMA, record_budget, origin_value, request_origin,
)
from carr_library.ingest.historical_scan import scan_cursor_digest
from carr_library.ingest.source_profiles import OriginalTextProfile, LargeTextProfile, PdfProfile
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.ingest import worker
from carr_library.ingest.publication_identity import PublicationAttempt, request_identity
from carr_library import backup_historical_pending as historical
from carr_library.backup_historical import DIRECTORY, _file_key
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.operations import ResourceBroker
from carr_library.storage.revisions import Storage


MIB = 1024**2
FINAL = "Preserved original — Київ; Žilina; cafe\u0301."
FIELDS = ("", "First original field\r\n", "", FINAL, "")


def bytes_map(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(Path(root).rglob("*")) if path.is_file()}


def write_json(path, value):
    raw = (canonical(value) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return dict(filename=path.name, size_bytes=len(raw), sha256=sha256(raw).hexdigest())


def digest_manifest(backup, value):
    entry = write_json(backup / "manifest.json", value)
    return entry["sha256"]


def fixture_backup(tmp_path, *, batch=False, current_receipt=False, large_field=False):
    """Make genuine partial strict-TXT checkpoints, then a released v2 envelope."""
    app = LibraryApp(tmp_path / "old-library")
    workspace = app.create_workspace("Archived imports")
    fields = ("First", "X" * (9*MIB), FINAL) if large_field else FIELDS
    path = tmp_path / "old-original.txt"
    path.write_bytes(b"\xef\xbb\xbf" + "\f".join(fields).encode("utf-8"))
    asset = snapshot(path.parent, path.name)
    work, edition, request_id = uuid4().hex, uuid4().hex, uuid4().hex
    metadata = dict(title="Historical source", authors=["Exact author"], language="uk",
                    edition=None, volume=None, collections=[], work_id=work, edition_id=edition)
    if current_receipt:
        other = tmp_path / "committed-control.txt"
        other.write_text("A genuine committed control.", encoding="utf-8")
        result = worker.run_request(app.root, workspace, other,
            dict(metadata, title="Committed control", work_id=uuid4().hex, edition_id=uuid4().hex),
            Config(), timeout=60)
        assert result["state"] == "complete"
    with exclusive_writer(app.root), closing(Storage(app.database)) as storage:
        retained = app.assets.retain(asset.data, asset.mime, asset.digest)
        publication = _CatalogPublisher(storage, Registration(
            work, edition, asset.manifest(), "Historical source", ("Exact author",), "uk"))
        with closing(Ingest(app.root / "imports.sqlite", publication)) as ingest:
            job = ingest.start(workspace, edition, retained.parent, retained.name)
            partial = ingest.run(workspace, job, retained.parent, retained.name, max_steps=1)
            assert partial["completed"] == 1 and partial["state"] == "pending"
    backup = tmp_path / "old-backup"
    app.backup(backup)
    manifest = json.loads((backup / "manifest.json").read_bytes())
    released_v5_snapshot(backup, manifest)
    pending = manifest["pending"]
    assert pending["version"] == 1
    # Retain every genuine sidecar while converting the current dedicated tree
    # to the released root-relative envelope. The actual committed worker also
    # saves its current resource policy; its bytes remain passive evidence.
    sidecar_root = backup / "sidecars"
    sidecar_bytes = bytes_map(sidecar_root)
    assert set(sidecar_bytes) == ({"state/operations/resources.json"} if current_receipt else set())
    assert set(sidecar_bytes) == {entry["path"] for entry in manifest["sidecars"]}
    historical_sidecars = []
    for entry in manifest["sidecars"]:
        raw = sidecar_bytes[entry["path"]]
        assert len(raw) == entry["size_bytes"] and sha256(raw).hexdigest() == entry["sha256"]
        destination = backup / entry["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        (sidecar_root / entry["path"]).rename(destination)
        historical_sidecars.append(dict(filename=entry["path"],
            size_bytes=entry["size_bytes"], sha256=entry["sha256"]))
    assert not bytes_map(sidecar_root)
    shutil.rmtree(sidecar_root)
    request = dict(version=2, request_id=request_id, data_dir=str(app.root),
        workspace=workspace, source=str(path), metadata=metadata, config=asdict(Config()),
        state="pending", asset_sha256=asset.digest, job=job,
        expected_manifest=asset.manifest(), import_budget=HistoricalImportBudget().to_dict())
    name = "import-requests/" + request_id + ".json"
    if batch:
        # This is a released lexical page with one genuinely reviewed original.
        # The cursor is retained as data and is never passed to a current scanner.
        batch_id, row_id = uuid4().hex, uuid4().hex
        cursor = dict(schema="carr-import-scan/1", roots=[str(path)], recursive=False,
            root_index=1, stack=[], visited=1, planned=1, complete=True)
        initial = dict(cursor, root_index=0, visited=0, planned=0, complete=False)
        row = dict(row_id=row_id, work_id=work, edition_id=edition, request_id=request_id,
            source=str(path), file=path.name, title="Historical source", state="queued",
            message="Ready to import.", manifest=asset.manifest(), duplicate_of=None, result=None)
        counts = dict.fromkeys(historical.STATES, 0)
        counts["queued"] = 1
        record = dict(version=3, batch_id=batch_id, data_dir=str(app.root), workspace=workspace,
            created="2026-11-27T00:00:00+00:00", updated="2026-11-27T00:00:00+00:00",
            state="queued", collections=[], recursive=False, config=asdict(Config()),
            rows=[row], counts=counts, total=1, import_budget=HistoricalImportBudget().to_dict(),
            scan=dict(version=1, session_id=batch_id, page=0, previous=None, next=None,
                start_sha256=scan_cursor_digest(initial), cursor=cursor, reason="complete",
                limits=dict(max_files=1000, max_entries=20000, timeout=60.0, max_bytes=4*MIB),
                review_required=False, classification_complete=True))
        name = "import-batches/" + batch_id + ".json"
        # The partial journal is evidence for the same original; no old request
        # was prepared for this retained row.
        row_identity = row_id
    else:
        record, row_identity = request, None
    entry = write_json(backup / "pending" / name, record)
    pending["files"].append(dict(entry, filename=name))
    pending["sources"].append(dict(filename=name, row_id=row_identity,
                                   source=str(path), asset_sha256=asset.digest))
    # The backup producer above supplied the exact database, original, current
    # request and journal files. Only the released outer/request envelopes are
    # authored here; every declared hash below binds real bytes.
    historical_manifest = {key: manifest[key] for key in (
        "kind", "schema_version", "schema_fingerprint", "database", "assets")}
    historical_manifest.update(version=4, sidecars=historical_sidecars,
                               generated_audio_included=False, pending=pending)
    checksum = digest_manifest(backup, historical_manifest)
    assert app.close_search()
    return SimpleNamespace(app=app, workspace=workspace, path=path, backup=backup, checksum=checksum,
        manifest=historical_manifest, old_request=request, record=record, name=name,
        row_id=row_identity, request_id=request_id, job=job, asset=asset.digest,
        metadata=metadata, fields=tuple(fields),
        external=(path, other) if current_receipt else (path,), sidecar_bytes=sidecar_bytes)


def restored_fixture(tmp_path, **options):
    value = fixture_backup(tmp_path, **options)
    expected = bytes_map(value.backup / "pending")
    for original in value.external:
        original.unlink()
    shutil.rmtree(value.app.root)
    root = restore_backup(value.backup, tmp_path / "restored", value.checksum)
    app = LibraryApp(root)
    archive = root / DIRECTORY / value.checksum
    assert (archive / "manifest.json").read_bytes() == (value.backup / "manifest.json").read_bytes()
    assert {name: (archive / "pending" / _file_key(name)).read_bytes() for name in expected} == expected
    assert {name: (archive / "files" / _file_key(name)).read_bytes()
            for name in value.sidecar_bytes} == value.sidecar_bytes
    assert app.import_requests(value.workspace) == ()
    assert not (root / "imports.sqlite").exists()
    value.app, value.archive, value.expected = app, archive, expected
    return value


def selected(value):
    owner = value.app.historical_imports(value.workspace)
    items = owner.list_saved()
    item, = [item for item in items if item.request_id == value.request_id]
    return owner, item


def review(value, *, profile=None):
    owner, item = selected(value)
    result = owner.review(item, source_profile=profile or OriginalTextProfile(MIB), config=Config())
    payload = json.loads(result.payload)
    assert payload["request_id"] == value.request_id
    assert payload["old_import_budget"] == HistoricalImportBudget().to_dict()
    assert payload["action"] == "prepare-separate-current-request"
    assert payload["current_source_profile"] != payload["old_import_budget"]
    return owner, result


def quote(app, workspace):
    page = app.search_page(workspace, FINAL, character_budget=4*MIB, timeout=60)
    found = list(page.results)
    while page.next_cursor is not None:
        page = app.search_page(workspace, FINAL, character_budget=4*MIB,
                               cursor=page.next_cursor, timeout=60)
        found.extend(page.results)
    hit, = found
    assert hit.verified and app.copy(workspace, hit.ref, hit.revision, "quote") == FINAL
    return hit


def test_real_restore_review_adopt_explicit_resume_and_rebackup(tmp_path, monkeypatch):
    value = restored_fixture(tmp_path, current_receipt=True)
    app = value.app
    original = bytes_map(value.archive)
    actual_run = worker.run_request
    def forbidden(*args, **kwargs):
        pytest.fail("Restore, review and Prepare must never run or resume an importer.")
    monkeypatch.setattr(worker, "run_request", forbidden)
    try:
        owner, preview = review(value)
        with pytest.raises(ValueError, match="Explicitly acknowledge"):
            owner.adopt(preview)
        assert app.import_requests(value.workspace) == ()
        prepared = owner.adopt(preview, acknowledge_new_request=True)
        assert prepared.prepared and prepared.state == "pending" and prepared.request_id != value.request_id
        current = worker.load_request(app.root, prepared.request_id)
        assert current["source_profile"] == OriginalTextProfile(MIB).to_dict()
        assert current["historical_origin"] == json.loads(prepared.origin)
        assert current["historical_origin"]["job"] == value.job
        assert current["historical_origin"]["checkpoints"] == 1
        assert current["historical_origin"]["source_sha256"] == value.asset
        assert not any(key in current for key in ("attempt", "job", "publication_candidate", "import_budget"))
        assert owner.adopt(preview, acknowledge_new_request=True).request_id == prepared.request_id
        assert len(app.import_requests(value.workspace)) == 1
        assert bytes_map(value.archive) == original
        assert not (app.root / "imports.sqlite").exists()
        monkeypatch.setattr(worker, "run_request", actual_run)
        result = app.resume_import(value.workspace, prepared.request_id, timeout=60)
        assert result["state"] == "complete" and result["completed"] == len(value.fields)
        assert result["id"] != value.job
        with app.read(value.workspace) as db:
            assert tuple(row[0] for row in db.execute(
                "SELECT raw FROM page WHERE revision=? ORDER BY ordinal", (result["id"],))) == value.fields
            receipt = db.execute("SELECT request_id FROM import_publication WHERE revision=?",
                                 (result["id"],)).fetchone()
            assert receipt[0] == prepared.request_id
            assert db.execute("SELECT count(*) FROM import_publication").fetchone()[0] == 2
        quote(app, value.workspace)
        assert bytes_map(value.archive) == original
        second = tmp_path / "current-backup"
        checksum = app.backup(second, capacity_profile="research-library-v1")
        assert verify_backup(second, checksum)["version"] == 6
        assert app.close_search()
        shutil.rmtree(app.root)
        monkeypatch.setattr(worker, "run_request", forbidden)
        third = LibraryApp(restore_backup(second, tmp_path / "fresh-again", checksum))
        try:
            assert bytes_map(third.root / DIRECTORY / value.checksum) == original
            resumed = worker.load_request(third.root, prepared.request_id)
            assert resumed["historical_origin"] == current["historical_origin"]
            assert resumed["source_profile"] == current["source_profile"]
            assert resumed["state"] == "complete"
            quote(third, value.workspace)
            value.app = third
            new_owner, new_review = review(value)
            # A restored current request retains its linked identity; adoption
            # inspection does not prepare a second request for the same decision.
            assert new_owner.adopt(new_review, acknowledge_new_request=True).request_id == prepared.request_id
            assert len(third.import_requests(value.workspace)) == 1
        finally:
            assert third.close_search()
    finally:
        assert app.close_search()


def test_unprepared_released_batch_row_uses_current_fragment_owner_without_old_scan(tmp_path, monkeypatch):
    value = restored_fixture(tmp_path, batch=True, large_field=True)
    before = bytes_map(value.archive)
    try:
        from carr_library.ingest import scan_pages
        def forbidden(*args, **kwargs):
            pytest.fail("An archived lexical cursor must never scan external files.")
        monkeypatch.setattr(scan_pages, "scan_page", forbidden)
        owner, preview = review(value, profile=LargeTextProfile(16*MIB))
        adopted = owner.adopt(preview, acknowledge_new_request=True)
        origin = json.loads(adopted.origin)
        assert origin["record"] == value.name and origin["row_id"] == value.row_id
        assert origin["job"] is None and origin["checkpoints"] == 0
        result = value.app.resume_import(value.workspace, adopted.request_id, timeout=60)
        assert result["state"] == "complete" and result["completed"] > len(value.fields)
        quote(value.app, value.workspace)
        assert bytes_map(value.archive) == before
        assert not (value.app.root / "import-batches").exists() or not tuple(
            (value.app.root / "import-batches").glob("*.json"))
    finally:
        assert value.app.close_search()


@pytest.mark.parametrize("field,value", [
    ("source_bytes", True), ("source_bytes", 0), ("segment_bytes", 64*MIB+1),
    ("segments", 2**31), ("steps", 1002), ("seconds", float("nan")),
    ("memory_bytes", MIB), ("library_bytes", 1), ("temporary_bytes", 1),
])
def test_exact_passive_budget_codec_rejects_malformed_policy(field, value):
    saved = HistoricalImportBudget().to_dict()
    saved[field] = value
    with pytest.raises(ValueError):
        HistoricalImportBudget.from_dict(saved)


def test_budget_wire_is_preserved_and_never_a_current_profile():
    value = HistoricalImportBudget(source_bytes=128*MIB, segment_bytes=MIB, segments=5000,
        steps=73, seconds=600, memory_bytes=3*1024**3, library_bytes=1024**3, temporary_bytes=1024**3)
    assert HistoricalImportBudget.from_dict(value.to_dict()).to_dict() == value.to_dict()
    assert record_budget({"version": 2, "import_budget": value.to_dict()}) == value
    from carr_library.ingest.source_profiles import profile_from_value
    for candidate in (value, value.to_dict()):
        with pytest.raises((TypeError, ValueError)):
            profile_from_value(candidate)
    for candidate in ({"version": 1, "import_budget": value.to_dict()}, {"version": 2},
                      {"version": 3, "import_budget": value.to_dict()}):
        with pytest.raises(ValueError):
            record_budget(candidate)


@pytest.mark.parametrize("damage", ["budget", "checkpoint", "binding", "extra-file"])
def test_rehashed_old_archive_still_requires_real_schema_checkpoint_and_source_relations(tmp_path, damage):
    value = fixture_backup(tmp_path)
    manifest = value.manifest
    if damage == "budget":
        record = dict(value.record, import_budget=dict(value.record["import_budget"], steps=999999))
        path = value.backup / "pending" / value.name
        entry = write_json(path, record)
        for item in manifest["pending"]["files"]:
            if item["filename"] == value.name:
                item.update(size_bytes=entry["size_bytes"], sha256=entry["sha256"])
    elif damage == "checkpoint":
        import sqlite3
        path = value.backup / "pending" / "imports.sqlite"
        with closing(sqlite3.connect(path)) as db:
            raw = db.execute("SELECT payload FROM checkpoint WHERE job=? AND ordinal=1", (value.job,)).fetchone()[0]
            payload = json.loads(raw)
            payload["raw_text"] = "Forged checkpoint"
            replacement = canonical(payload)
            db.execute("UPDATE checkpoint SET payload=?,digest=? WHERE job=? AND ordinal=1",
                       (replacement, sha256(replacement.encode()).hexdigest(), value.job))
            db.commit()
        for item in manifest["pending"]["files"]:
            if item["filename"] == "imports.sqlite":
                item.update(size_bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())
    elif damage == "binding":
        manifest["pending"]["sources"][-1]["source"] = str(tmp_path / "different.txt")
    else:
        (value.backup / "pending" / "unlisted.txt").write_text("Unlisted evidence", encoding="utf-8")
    checksum = digest_manifest(value.backup, manifest)
    try:
        with pytest.raises((ValueError, RuntimeError)):
            restore_backup(value.backup, tmp_path / "refused", checksum)
        assert not (tmp_path / "refused").exists()
    finally:
        assert value.app.close_search()


@pytest.mark.parametrize("choice", ["foreign-item", "cloned-preview", "too-small", "wrong-format", "cancelled"])
def test_only_current_issued_scope_profile_and_acknowledgement_can_prepare(tmp_path, choice):
    value = restored_fixture(tmp_path)
    try:
        owner, item = selected(value)
        if choice == "foreign-item":
            with pytest.raises(ValueError, match="issued"):
                owner.review(replace(item), source_profile=OriginalTextProfile(MIB), config=Config())
        elif choice in ("too-small", "wrong-format"):
            profile = OriginalTextProfile(1) if choice == "too-small" else PdfProfile(MIB)
            with pytest.raises(ValueError, match="does not cover"):
                owner.review(item, source_profile=profile, config=Config())
        else:
            preview = owner.review(item, source_profile=OriginalTextProfile(MIB), config=Config())
            if choice == "cloned-preview":
                with pytest.raises(ValueError, match="exact current"):
                    owner.adopt(replace(preview), acknowledge_new_request=True)
            else:
                with pytest.raises((InterruptedError, RuntimeError)):
                    owner.adopt(preview, acknowledge_new_request=True, cancelled=lambda: True)
        assert value.app.import_requests(value.workspace) == ()
        assert not (value.app.root / "imports.sqlite").exists()
    finally:
        assert value.app.close_search()


def test_same_size_archived_record_change_after_real_retention_is_refused_before_prepare(tmp_path, monkeypatch):
    value = restored_fixture(tmp_path)
    try:
        owner, preview = review(value)
        path = value.archive / "pending" / _file_key(value.name)
        before = path.stat()
        raw = path.read_bytes()
        actual = value.app.assets.retain_file
        seen = []
        def retain(*args, **kwargs):
            result = actual(*args, **kwargs)
            altered = raw.replace(b"Historical source", b"Historical SOURCE")
            assert altered != raw and len(altered) == len(raw)
            path.write_bytes(altered)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            seen.append(result)
            return result
        monkeypatch.setattr(value.app.assets, "retain_file", retain)
        with pytest.raises(ValueError, match="changed after review"):
            owner.adopt(preview, acknowledge_new_request=True)
        assert seen and value.app.import_requests(value.workspace) == ()
        assert not (value.app.root / "imports.sqlite").exists()
    finally:
        assert value.app.close_search()


def test_cancel_after_real_prepare_keeps_one_durable_current_request_and_no_native_execution(tmp_path, monkeypatch):
    value = restored_fixture(tmp_path)
    stopped = []
    actual = adopting.prepare_request
    def prepare(*args, **kwargs):
        result = actual(*args, **kwargs)
        stopped.append(result["request_id"])
        return result
    try:
        owner, preview = review(value)
        monkeypatch.setattr(adopting, "prepare_request", prepare)
        result = owner.adopt(preview, acknowledge_new_request=True, cancelled=lambda: bool(stopped))
        assert stopped == [result.request_id] and result.state == "pending"
        assert worker.load_request(value.app.root, result.request_id)["state"] == "pending"
        assert not (value.app.root / "imports.sqlite").exists()
        assert not ResourceBroker.for_app(value.app.root).snapshot()["leases"]
    finally:
        assert value.app.close_search()


def test_actual_callback_reentry_cannot_replace_the_current_review_owner(tmp_path):
    value = restored_fixture(tmp_path)
    try:
        owner = value.app.historical_imports(value.workspace)
        entered = []
        def cancelled():
            if not entered:
                entered.append(True)
                with pytest.raises(ValueError, match="already running"):
                    owner.list_saved()
            return False
        assert owner.list_saved(cancelled=cancelled)
        assert entered and not ResourceBroker.for_app(value.app.root).snapshot()["leases"]
    finally:
        assert value.app.close_search()


def make_origin(asset):
    return dict(schema=ORIGIN_SCHEMA, archive_sha256="1"*64, record_sha256="2"*64,
        request_id="3"*32, record="import-requests/" + "3"*32 + ".json", row_id=None,
        job=None, checkpoints=0, source_sha256=asset, review_sha256="4"*64)


@pytest.mark.parametrize("damage", ["missing-manifest", "wrong-original", "wrong-pinned"])
def test_provenance_link_must_match_the_current_owned_source(damage):
    origin = make_origin("5"*64)
    manifest = dict(sha256="5"*64, mime="text/plain", size=100)
    pinned = None
    if damage == "missing-manifest":
        manifest = None
    elif damage == "wrong-original":
        manifest["sha256"] = "6"*64
    else:
        pinned = "7"*64
    with pytest.raises(ValueError, match="current original source"):
        request_origin(origin, manifest, pinned)


@pytest.mark.parametrize("mutation", ["add", "remove", "change"])
def test_actual_catalog_publication_refuses_added_removed_or_changed_origin_after_launch(tmp_path, mutation):
    app = LibraryApp(tmp_path / "library")
    workspace = app.create_workspace("Launch authority")
    source = tmp_path / "source.txt"
    source.write_text(FINAL, encoding="utf-8")
    manifest = dict(sha256=sha256(source.read_bytes()).hexdigest(), mime="text/plain", size=source.stat().st_size)
    metadata = dict(title="Current source", authors=[], language=None, edition=None,
        volume=None, collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    origin = make_origin(manifest["sha256"])
    original_origin = None if mutation == "add" else origin
    current = worker.prepare_request(app.root, workspace, source, metadata, Config(),
        expected_manifest=manifest, source_profile=OriginalTextProfile(MIB), historical_origin=original_origin)
    attempt = PublicationAttempt(uuid4().hex, request_identity(current))
    current["attempt"] = attempt.attempt_id
    if mutation == "add":
        current["historical_origin"] = origin
    elif mutation == "remove":
        current.pop("historical_origin")
    else:
        current["historical_origin"] = dict(origin, record_sha256="8"*64)
    worker._store(app.root, current["request_id"], current)
    try:
        with pytest.raises(ValueError, match="attempt changed"):
            app._import_file(workspace, source, **metadata, config=Config(),
                _request_id=current["request_id"], _expected_manifest=manifest,
                _source_profile=OriginalTextProfile(MIB), _publication_attempt=attempt)
        with app.read(workspace) as db:
            assert db.execute("SELECT count(*) FROM import_publication").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM sealed").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM page").fetchone()[0] == 0
    finally:
        assert app.close_search()


def test_released_v2_record_never_becomes_a_current_request_by_renaming_its_root(tmp_path):
    value = restored_fixture(tmp_path)
    try:
        candidate = dict(value.old_request, data_dir=str(value.app.root))
        worker._store(value.app.root, value.request_id, candidate)
        with pytest.raises((TypeError, ValueError)):
            worker.load_request(value.app.root, value.request_id)
        assert not (value.app.root / "imports.sqlite").exists()
        assert (value.archive / "pending" / _file_key(value.name)).read_bytes() == value.expected[value.name]
    finally:
        assert value.app.close_search()


def test_source_link_is_enforced_by_current_prepare_load_receipt_and_backup_codec(tmp_path):
    from carr_library import pending_backup
    app = LibraryApp(tmp_path / "library")
    workspace = app.create_workspace("Current provenance")
    path = tmp_path / "original.txt"
    path.write_text(FINAL, encoding="utf-8")
    manifest = dict(sha256=sha256(path.read_bytes()).hexdigest(), mime="text/plain", size=path.stat().st_size)
    metadata = dict(title="Source", authors=[], language=None, edition=None, volume=None,
        collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    origin = make_origin(manifest["sha256"])
    wrong = dict(origin, source_sha256="a"*64)
    try:
        with pytest.raises(ValueError, match="current original source"):
            worker.prepare_request(app.root, workspace, path, metadata, Config(),
                expected_manifest=manifest, source_profile=OriginalTextProfile(MIB), historical_origin=wrong)
        assert app.import_requests(workspace) == ()
        record = worker.prepare_request(app.root, workspace, path, metadata, Config(),
            expected_manifest=manifest, source_profile=OriginalTextProfile(MIB), historical_origin=origin)
        changed = dict(record, historical_origin=wrong)
        worker._store(app.root, record["request_id"], changed)
        with pytest.raises(ValueError, match="current original source"):
            worker.load_request(app.root, record["request_id"])
        with pytest.raises(ValueError, match="current original source"):
            request_identity(changed)
        with app.read(workspace) as db:
            with pytest.raises(ValueError, match="current original source"):
                pending_backup._request(changed, changed["request_id"], str(app.root), db)
        with pytest.raises(ValueError, match="current original source"):
            request_identity(dict(record, asset_sha256="b"*64))
        with pytest.raises(ValueError, match="current original source"):
            worker.prepare_request(app.root, workspace, path, metadata, Config(),
                source_profile=OriginalTextProfile(MIB), historical_origin=origin)
    finally:
        assert app.close_search()


def test_final_adoption_proof_streams_every_declared_payload_after_real_retention(tmp_path, monkeypatch):
    value = restored_fixture(tmp_path)
    actual_retain, actual_read = value.app.assets.retain_file, historical._read_file
    retained, reads = [], []
    original = bytes_map(value.archive)
    try:
        owner, preview = review(value)
        def retain(*args, **kwargs):
            result = actual_retain(*args, **kwargs)
            retained.append(result)
            return result
        def read(path, entry, cancelled, **kwargs):
            result = actual_read(path, entry, cancelled, **kwargs)
            if retained:
                reads.append((Path(path).name, entry["sha256"], kwargs))
            return result
        monkeypatch.setattr(value.app.assets, "retain_file", retain)
        monkeypatch.setattr(historical, "_read_file", read)
        prepared = owner.adopt(preview, acknowledge_new_request=True)
        expected = [(_file_key(entry["filename"]), entry["sha256"], {})
                    for entry in value.manifest["pending"]["files"]]
        assert reads == expected
        assert len(retained) == 1 and prepared.state == "pending"
        assert worker.load_request(value.app.root, prepared.request_id)["historical_origin"] == json.loads(prepared.origin)
        assert bytes_map(value.archive) == original
        assert not (value.app.root / "imports.sqlite").exists()
    finally:
        assert value.app.close_search()


@pytest.mark.parametrize("payload", ["original", "journal"])
def test_final_adoption_refuses_actual_payload_changes_after_retention(tmp_path, monkeypatch, payload):
    import sqlite3
    value = restored_fixture(tmp_path)
    try:
        owner, preview = review(value)
        name = ("imports.sqlite" if payload == "journal" else
                next(name for name in value.expected if name.startswith("originals/")))
        path = value.archive / "pending" / _file_key(name)
        before, raw = path.stat(), path.read_bytes()
        actual = value.app.assets.retain_file
        changed = []
        def retain(*args, **kwargs):
            result = actual(*args, **kwargs)
            if payload == "journal":
                with closing(sqlite3.connect(path)) as db:
                    assert db.execute("UPDATE job SET error=? WHERE id=?",
                                      ("Changed after retention", value.job)).rowcount == 1
                    db.commit()
            else:
                altered = raw.replace(b"First original field", b"Other original field")
                assert altered != raw and len(altered) == len(raw)
                path.write_bytes(altered)
            assert path.read_bytes() != raw and path.stat().st_size == before.st_size
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            changed.append(result)
            return result
        def forbidden(*args, **kwargs):
            pytest.fail("Changed archived evidence must not prepare a current request.")
        monkeypatch.setattr(value.app.assets, "retain_file", retain)
        monkeypatch.setattr(adopting, "prepare_request", forbidden)
        with pytest.raises(ValueError, match="changed after review"):
            owner.adopt(preview, acknowledge_new_request=True)
        assert changed and value.app.import_requests(value.workspace) == ()
        assert not (value.app.root / "imports.sqlite").exists()
    finally:
        assert value.app.close_search()
