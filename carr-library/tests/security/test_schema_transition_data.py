"""Real V5 preparation under one owner; normal child access uses a separate root."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
import uuid

import pytest

from carr_library.ingest.writer_guard import WriterGuardError, writer_lease
from carr_library.ingest.restore import RestoreError
from carr_library.library_backup import verify_backup
from carr_library.research.academic_library import AcademicLibrary
from carr_library.security._files import TrustError
from carr_library.security.schema_transition_data import (
    PreparedTransitionData, prepare_transition_data)
from carr_library.security.updates import UpdateCancelled, require_verified_package
from .test_schema_transition_review import transition, tree_bytes


CHILD = '''
import json, sys
from carr_library.application import LibraryApp
from carr_library.ingest.writer_guard import WriterBusy
from carr_library.research.academic_library import AcademicLibrary
try:
    LibraryApp(sys.argv[1])
except WriterBusy:
    pass
else:
    raise AssertionError('The live library writer owner was released')
staged = LibraryApp(sys.argv[2])
with staged.read(sys.argv[3]) as db:
    row = AcademicLibrary(db, sys.argv[3]).get(sys.argv[4])
assert row.notes == 'Keep this private note'
assert staged.search(sys.argv[3], 'Immutable')[0].quote == 'Immutable'
print(json.dumps({'live_owner': 'HELD', 'independent_v5_root': 'READABLE'}))
'''


def assert_live_fixture_preserved(root, before):
    # The existing native writer/backup guards may create or remove only these
    # empty mutex files (Windows/POSIX FileLock lifetimes differ). They are not
    # research payloads; every other source byte must remain exactly unchanged.
    mutexes = {'.carr-ingest-writer.lock', 'keyboard-shortcuts.json.lock'}

    def payload(files):
        return {name: raw for name, raw in files.items()
                if not (name in mutexes and raw == b'')}

    actual = {}
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        name = str(path.relative_to(root))
        info = path.lstat()
        if name in mutexes and info.st_size == 0:
            # The actual retained Windows lock prevents even an EOF byte read.
            # Keep this fixture oracle independent of the production snapshot.
            assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            assert not getattr(info, 'st_file_attributes', 0) & 0x400
            continue
        actual[name] = path.read_bytes()
    assert actual == payload(before)


def work_path(data):
    return data.app.root.parent / ('.resonance-schema-' + uuid.uuid4().hex)


def review(data):
    return data.reviewer.review(data.repository.root, 'transition.json', data.app.root)


def test_real_v5_backup_and_independent_root_preserve_the_live_owner(transition):
    data = transition
    approved_review = review(data)
    before = tree_bytes(data.app.root)
    work = work_path(data)
    with writer_lease(data.app.root) as owner:
        prepared = prepare_transition_data(data.app, approved_review, work, writer_owner=owner)
        assert type(prepared) is PreparedTransitionData
        with pytest.raises(TrustError):
            require_verified_package(prepared)
        assert sha256((work / 'prepared.json').read_bytes()).hexdigest() == prepared.preparation_manifest_sha256
        record = json.loads((work / 'prepared.json').read_bytes())
        assert record['status'] == 'PREPARED_V5_ONLY' and record['staged']['schema'] == 5
        assert record['staged']['database_sha256'] == sha256(
            (prepared.staged_root / 'library.sqlite').read_bytes()).hexdigest()
        intent = json.loads((work / 'intent.json').read_bytes())
        assert intent['source_database']['sha256'] == approved_review.library.database_sha256
        assert intent['binding']['plan_sha256'] == approved_review.plan_sha256
        assert intent['binding']['application']['sha256'] == approved_review.application.sha256
        assert record['intent_sha256'] == sha256((work / 'intent.json').read_bytes()).hexdigest()
        verify_backup(prepared.backup_root, prepared.backup_manifest_sha256)
        backup_manifest = json.loads((prepared.backup_root / 'manifest.json').read_bytes())
        assert backup_manifest['schema_version'] == 5
        child = subprocess.run([sys.executable, '-B', '-c', CHILD,
            str(data.app.root), str(prepared.staged_root), data.workspace, data.reference.id],
            capture_output=True, text=True, timeout=30)
        assert child.returncode == 0, child.stderr
        assert json.loads(child.stdout) == {'live_owner': 'HELD', 'independent_v5_root': 'READABLE'}
        owner.check(data.app.root)
        assert_live_fixture_preserved(data.app.root, before)


def test_missing_or_foreign_owner_cannot_prepare_data(transition, tmp_path):
    data = transition
    approved_review = review(data)
    work = work_path(data)
    with pytest.raises(TrustError, match='actual live-root writer owner'):
        prepare_transition_data(data.app, approved_review, work, writer_owner=None)
    other = tmp_path / 'other-root'
    other.mkdir()
    with writer_lease(other) as foreign:
        with pytest.raises(WriterGuardError):
            prepare_transition_data(data.app, approved_review, work, writer_owner=foreign)
    assert not work.exists()


def test_changed_live_data_requires_a_new_review_before_preparation(transition):
    data = transition
    approved_review = review(data)
    with data.app.write(data.workspace) as db:
        AcademicLibrary(db, data.workspace).update(data.reference.id,
            expected=data.reference, notes='A newer private note must remain')
    before = tree_bytes(data.app.root)
    work = work_path(data)
    with writer_lease(data.app.root) as owner:
        with pytest.raises(TrustError, match='changed after transition review'):
            prepare_transition_data(data.app, approved_review, work, writer_owner=owner)
        owner.check(data.app.root)
    assert not work.exists()
    assert_live_fixture_preserved(data.app.root, before)


def test_existing_work_is_never_overwritten(transition):
    data = transition
    approved_review = review(data)
    work = work_path(data)
    work.mkdir()
    (work / 'foreign.txt').write_bytes(b'Retain this existing content')
    with writer_lease(data.app.root) as owner:
        with pytest.raises(FileExistsError):
            prepare_transition_data(data.app, approved_review, work, writer_owner=owner)
    assert tree_bytes(work) == {'foreign.txt': b'Retain this existing content'}


def test_stop_before_preparation_keeps_data_and_destinations_unchanged(transition):
    data = transition
    approved_review = review(data)
    before = tree_bytes(data.app.root)
    work = work_path(data)
    with writer_lease(data.app.root) as owner:
        with pytest.raises(UpdateCancelled):
            prepare_transition_data(data.app, approved_review, work,
                                    writer_owner=owner, cancelled=lambda: True)
        owner.check(data.app.root)
    assert not work.exists()
    assert_live_fixture_preserved(data.app.root, before)


def test_backup_refusal_retains_only_owned_incomplete_preparation(transition):
    data = transition
    approved_review = review(data)
    (data.app.root / '.restore-incomplete').write_bytes(b'Incomplete source restoration')
    before = tree_bytes(data.app.root)
    work = work_path(data)
    with writer_lease(data.app.root) as owner:
        with pytest.raises(RestoreError, match='incomplete'):
            prepare_transition_data(data.app, approved_review, work, writer_owner=owner)
        owner.check(data.app.root)
        assert (work / 'intent.json').is_file()
        assert not (work / 'prepared.json').exists()
        assert_live_fixture_preserved(data.app.root, before)


def test_preparation_rejects_a_retargeted_review(transition):
    data = transition
    approved_review = review(data)
    forged = replace(approved_review, library=replace(approved_review.library, root=data.cache))
    work = work_path(data)
    with writer_lease(data.app.root) as owner:
        with pytest.raises(TrustError, match='matching fixed'):
            prepare_transition_data(data.app, forged, work, writer_owner=owner)
    assert not work.exists()


def test_full_backup_verification_observes_cancellation_before_reading_the_archive(
        transition, monkeypatch):
    from carr_library.security import schema_transition_data as preparation

    data = transition
    approved_review = review(data)
    before = tree_bytes(data.app.root)
    work = work_path(data)
    stopped, completed = [False], []
    original = preparation.verify_backup

    def cancel_before_verification(*args, **kwargs):
        stopped[0] = True
        result = original(*args, **kwargs)
        completed.append(result)
        return result

    monkeypatch.setattr(preparation, 'verify_backup', cancel_before_verification)
    with writer_lease(data.app.root) as owner:
        with pytest.raises(InterruptedError):
            prepare_transition_data(data.app, approved_review, work, writer_owner=owner,
                                    cancelled=lambda: stopped[0])
        owner.check(data.app.root)
    # The actual complete verifier must stop, rather than finish its expensive
    # work and notice cancellation only before the following restore.
    assert completed == []
    assert (work / 'backup-v5/manifest.json').is_file()
    assert not (work / 'prepared.json').exists()
    assert not (work / 'staged-data').exists()
    assert_live_fixture_preserved(data.app.root, before)
