"""Released strict-TXT bytes through current source, copy and backup owners.

The legacy revision fixture is explicitly authored with the real current
catalog publisher. It represents a released sealed strict-utf8-v1 revision;
it does not claim that a current importer has admitted an old request.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp, _CatalogPublisher
from carr_library.catalog.registration import Registration
from carr_library.citations.anchors import Identity, Locator
from carr_library.citations.legacy_text_attestation import historical_text_attestor
from carr_library.ingest import historical_text
from carr_library.ingest.historical_text import CONFIG, HistoricalTextProfile, prove_segment
from carr_library.ingest.source_profiles import catalog_profile, profile_from_value
from carr_library.ingest.writer_guard import exclusive_writer
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.storage.revisions import Page, Storage


FINAL = "Exact historical quotation — Київ; Žilina; cafe\u0301."
MIB = 1024 * 1024


def released(tmp_path, *, large=False, config=CONFIG):
    """Publish real sealed historical rows, keeping every empty field ordinal."""
    app = LibraryApp(tmp_path / "library")
    workspace = app.create_workspace("Historical original")
    foreign = app.create_workspace("Unrelated scope")
    # This genuine current import also creates a real current journal component.
    app.add_text(foreign, "Current control", "A current source remains independent.")
    fields = (["", "A" * MIB] + ["B" * MIB] * 64 + [FINAL, ""] if large else
              ["", "First historical field\r\n", ""] +
              [f"Historical filler {index:04d}." for index in range(1001)] +
              [FINAL, ""])
    path = tmp_path / "released.txt"
    digest = sha256()
    with path.open("xb") as stream:
        for index, field in enumerate(fields):
            raw = ((b"\xef\xbb\xbf" if index == 0 else b"\f") + field.encode("utf-8"))
            stream.write(raw)
            digest.update(raw)
    size = path.stat().st_size
    asset, edition, revision, work = digest.hexdigest(), uuid4().hex, uuid4().hex, uuid4().hex
    manifest = {"sha256": asset, "mime": "text/plain", "size": size}
    record = Registration(work, edition, manifest, title="Released source", authors=("Exact author",))
    with exclusive_writer(app.root), closing(Storage(app.database)) as storage:
        retained = app.assets.retain_file(path, "text/plain", asset, size,
                                         profile=HistoricalTextProfile(size))
        _CatalogPublisher(storage, record).publish_revision(
            workspace, edition, revision, asset, config, (Page(field) for field in fields))
    return SimpleNamespace(app=app, workspace=workspace, foreign=foreign,
        path=path, retained=retained, fields=tuple(fields), size=size, asset=asset,
        edition=edition, revision=revision,
        identity=Identity(workspace, edition, asset, revision))


def final_hit(value):
    cursor, found, windows = None, [], 0
    while True:
        page = value.app.search_page(value.workspace, FINAL, cursor=cursor,
            page_budget=100, character_budget=4*MIB, timeout=60)
        found.extend(page.results)
        windows += 1
        assert windows <= len(value.fields) + 1
        if page.next_cursor is None:
            break
        assert type(page.next_cursor) is str and page.next_cursor != cursor
        cursor = page.next_cursor
    hit, = found
    assert hit.verified and hit.quote == FINAL
    assert hit.edition_id == value.edition and hit.revision == value.revision
    assert hit.page == f"Segment {len(value.fields)-1} (unpaginated)"
    return hit


@pytest.mark.parametrize("large", [False, True], ids=["1006-real-fields", "65m-original"])
def test_exact_completed_historical_source_copy_delete_restore_and_rebackup(tmp_path, monkeypatch, large):
    value = released(tmp_path, large=large)
    app = value.app
    try:
        assert (value.size > 64*MIB) is large
        with app.read(value.workspace) as db:
            rows = tuple((row[0], row[1]) for row in db.execute(
                "SELECT ordinal,raw FROM page WHERE revision=? ORDER BY ordinal", (value.revision,)))
            assert rows == tuple(enumerate(value.fields, 1))
            profile = catalog_profile(db, value.asset, "text/plain", value.size)
            assert type(profile) is HistoricalTextProfile if large else profile is None
        hit = final_hit(value)
        assert app.copy(value.workspace, hit.ref, hit.revision, "quote") == FINAL
        page = app.context(value.workspace, hit.ref, hit.revision).page(0)
        assert page.raw_text == FINAL and page.quote == FINAL
        with pytest.raises(ValueError, match="active library|workspace"):
            app.copy(value.foreign, hit.ref, hit.revision, "quote")
        original_digest = sha256(value.retained.read_bytes()).hexdigest()
        assert original_digest == value.asset
        archive = tmp_path / "backup"
        checksum = app.backup(archive, capacity_profile="research-library-v1")
        assert verify_backup(archive, checksum)["version"] == 6
        assert app.close_search()
        value.path.unlink()
        shutil.rmtree(app.root)
        def forbidden(*args, **kwargs):
            pytest.fail("A historical completed-source restore must not start or resume an importer.")
        monkeypatch.setattr(LibraryApp, "run_import_batch", forbidden)
        import subprocess
        monkeypatch.setattr(subprocess, "Popen", forbidden)
        root = restore_backup(archive, tmp_path / "fresh", checksum)
        restored = LibraryApp(root)
        try:
            value.app = restored
            copied = restored.assets.resolve(value.asset, profile=HistoricalTextProfile(value.size))
            assert sha256(copied.read_bytes()).hexdigest() == value.asset
            hit = final_hit(value)
            assert restored.copy(value.workspace, hit.ref, hit.revision, "quote") == FINAL
            with restored.read(value.workspace) as db:
                assert tuple(row[0] for row in db.execute(
                    "SELECT raw FROM page WHERE revision=? ORDER BY ordinal", (value.revision,))) == value.fields
                assert db.execute("SELECT config FROM revision WHERE id=?", (value.revision,)).fetchone()[0] == CONFIG
            again = tmp_path / "rebackup"
            second = restored.backup(again, capacity_profile="research-library-v1")
            assert verify_backup(again, second)["version"] == 6
            assert not (root / ".restore-incomplete").exists()
        finally:
            assert restored.close_search()
    finally:
        assert app.close_search()


def test_private_historical_profile_never_becomes_current_import_permission():
    profile = HistoricalTextProfile(65*MIB)
    for candidate in (profile, {"schema": "strict-utf8-v1", "maximum_bytes": 65*MIB},
                      {"adapter": "strict-utf8-v1", "kind": "logical_segment"}):
        with pytest.raises((TypeError, ValueError)):
            profile_from_value(candidate)
    class ForeignProfile(HistoricalTextProfile):
        pass
    with pytest.raises(TypeError):
        historical_text.retained_profile(ForeignProfile(100))
    for value in (True, 0, -1, 4*1024**3+1):
        with pytest.raises(ValueError):
            HistoricalTextProfile(value)


@pytest.mark.parametrize("damage", ["wrong-config", "foreign-workspace", "physical-locator"])
def test_sealed_config_and_scope_are_required_before_retained_path_access(tmp_path, damage):
    value = released(tmp_path, config=CONFIG if damage != "wrong-config" else
                     '{"adapter":"unknown-old-parser","kind":"logical_segment"}')
    try:
        with value.app.read(value.workspace) as db:
            def forbidden(identity):
                pytest.fail("Rejected historical scope/config must not resolve an original.")
            attest = historical_text_attestor(db, value.workspace, forbidden)
            identity = (Identity(value.foreign, value.edition, value.asset, value.revision)
                        if damage == "foreign-workspace" else value.identity)
            locator = Locator("physical_page", len(value.fields)-1) if damage == "physical-locator" else Locator(
                "logical_segment", len(value.fields)-1)
            assert attest(identity, locator, sha256(FINAL.encode("utf-8")).hexdigest()) is False
    finally:
        assert value.app.close_search()


@pytest.mark.parametrize("damage", ["same-size-restored-mtime", "extra-field", "late-invalid-utf8"])
def test_real_changed_complete_original_never_authorizes_a_historical_quote(tmp_path, damage):
    path = tmp_path / "actual.txt"
    raw = b"\xef\xbb\xbf\fExact quote\fUnquoted final tail\f"
    path.write_bytes(raw)
    if damage == "same-size-restored-mtime":
        before = path.stat()
        altered = raw.replace(b"tail", b"FAIL")
        path.write_bytes(altered)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    elif damage == "extra-field":
        path.write_bytes(raw + b"\f")
    else:
        path.write_bytes(raw[:-2] + b"\xff" + raw[-1:])
    with pytest.raises((ValueError, RuntimeError)):
        prove_segment(path, expected_digest=sha256(raw).hexdigest(),
            expected_size=len(raw), expected_count=4, ordinal=2,
            raw_sha256=sha256(b"Exact quote").hexdigest())
    assert path.read_bytes() != raw


def test_private_full_proof_has_no_caller_callback_after_actual_descriptor_close(tmp_path, monkeypatch):
    path = tmp_path / "actual.txt"
    raw = b"\fExact quote\fFinal tail\f"
    path.write_bytes(raw)
    actual, closed, streams, forbidden_callbacks = historical_text.verified_reader, [], [], []
    @contextmanager
    def observed(*args, **kwargs):
        with actual(*args, **kwargs) as stream:
            streams.append(stream)
            yield stream
        closed.append(True)
    monkeypatch.setattr(historical_text, "verified_reader", observed)
    def cancelled():
        if closed:
            # This would be an actual permitted writer after the descriptor's
            # final proof. It must never be called after that proof returns.
            path.write_bytes(raw.replace(b"tail", b"FAIL"))
            forbidden_callbacks.append(True)
        return False
    assert prove_segment(path, expected_digest=sha256(raw).hexdigest(),
        expected_size=len(raw), expected_count=4, ordinal=2,
        raw_sha256=sha256(b"Exact quote").hexdigest(), cancelled=cancelled)
    assert closed == [True] and streams[0].closed
    assert forbidden_callbacks == [] and path.read_bytes() == raw


@pytest.mark.parametrize("outcome", ["cancel", "mutation"])
def test_last_supplied_callback_runs_inside_real_reader_identity_proof(tmp_path, monkeypatch, outcome):
    path = tmp_path / "actual.txt"
    raw = b"\fExact quote\fFinal tail\f"
    path.write_bytes(raw)
    actual, streams, events = historical_text.verified_reader, [], []
    @contextmanager
    def observed(*args, **kwargs):
        with actual(*args, **kwargs) as stream:
            streams.append(stream)
            yield stream
    monkeypatch.setattr(historical_text, "verified_reader", observed)
    def cancelled():
        if streams and not streams[-1].closed and streams[-1].tell() == len(raw) and not events:
            events.append("held-eof")
            if outcome == "cancel":
                return True
            try:
                path.write_bytes(raw.replace(b"tail", b"FAIL"))
            except PermissionError:
                events.append("native-writer-denied")
                raise
            else:
                events.append("actual-mutation")
        return False
    with pytest.raises((InterruptedError, RuntimeError, PermissionError)):
        prove_segment(path, expected_digest=sha256(raw).hexdigest(),
            expected_size=len(raw), expected_count=4, ordinal=2,
            raw_sha256=sha256(b"Exact quote").hexdigest(), cancelled=cancelled)
    assert events[0] == "held-eof" and streams[-1].closed
    if outcome == "mutation":
        if os.name == "nt":
            assert events == ["held-eof", "native-writer-denied"] and path.read_bytes() == raw
        else:
            assert events == ["held-eof", "actual-mutation"] and path.read_bytes() != raw


def test_public_copy_does_not_reopen_callback_authority_after_its_final_historical_proof(tmp_path, monkeypatch):
    from carr_library.citations import legacy_text_attestation
    value = released(tmp_path)
    try:
        hit = final_hit(value)
        actual, completions = legacy_text_attestation.prove_segment, []
        def proved(*args, **kwargs):
            result = actual(*args, **kwargs)
            if result:
                completions.append(True)
            return result
        monkeypatch.setattr(legacy_text_attestation, "prove_segment", proved)
        assert value.app.copy(value.workspace, hit.ref, hit.revision, "quote") == FINAL
        per_copy = len(completions)
        assert per_copy == 3  # real anchor, context and fresh clipboard resolution
        completions.clear()
        mutations = []
        def cancelled():
            if len(completions) == per_copy:
                raw = value.retained.read_bytes()
                value.retained.write_bytes(raw.replace(b"filler 0000", b"FAILED 0000"))
                mutations.append(True)
            return False
        assert value.app.copy(value.workspace, hit.ref, hit.revision, "quote", cancelled=cancelled) == FINAL
        assert len(completions) == per_copy and mutations == []
        assert sha256(value.retained.read_bytes()).hexdigest() == value.asset
    finally:
        assert value.app.close_search()


def test_public_copy_cancels_during_actual_historical_original_read_and_keeps_old_selection(tmp_path, monkeypatch):
    value = released(tmp_path)
    try:
        hit = final_hit(value)
        selected = dict(value.app._selections)
        actual, streams, stopped = historical_text.verified_reader, [], []
        @contextmanager
        def observed(*args, **kwargs):
            with actual(*args, **kwargs) as stream:
                streams.append(stream)
                yield stream
        monkeypatch.setattr(historical_text, "verified_reader", observed)
        def cancelled():
            if streams and not streams[-1].closed and streams[-1].tell() > 0:
                stopped.append(True)
                return True
            return False
        with pytest.raises(InterruptedError):
            value.app.copy(value.workspace, hit.ref, hit.revision, "quote", cancelled=cancelled)
        assert stopped and all(stream.closed for stream in streams)
        assert value.app._selections == selected
        assert sha256(value.retained.read_bytes()).hexdigest() == value.asset
        assert value.app.copy(value.workspace, hit.ref, hit.revision, "quote") == FINAL
    finally:
        assert value.app.close_search()
