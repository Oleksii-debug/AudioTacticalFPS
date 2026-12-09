"""Actual current native owners used by the external maintenance host.

No unconditional idle callback or public lock token is substituted. The child
case executes the installed current guards through the owned-family runner.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_process import run_process
from carr_library.audio.capture_types import AudioBudget
from carr_library.ingest.writer_guard import (
    LOCK_NAME, WriterBusy, WriterGuardError, exclusive_writer, _maintenance_writer,
)
from carr_library.library_backup import create_backup, restore_backup
from carr_library.operations import ResourceBroker, ResourceRequest
from carr_library.operations.models import ResourceTimeout, ResourceCancelled, ResourceStateError
from carr_library.security._files import TrustError
from carr_library.security.maintenance import _idle_library


@pytest.fixture
def library(tmp_path):
    app = LibraryApp(tmp_path / 'research')
    workspace = app.create_workspace('External maintenance ownership')
    book = app.add_text(workspace, 'Retained source', 'Exact Україна 😀 source.')
    yield app, workspace, book


def writer_attempt(root):
    try:
        with exclusive_writer(root):
            return 'entered'
    except WriterBusy:
        return 'blocked'


def admission_attempt(broker):
    try:
        with broker._gate(time.monotonic() + .1, lambda: False):
            return 'entered'
    except ResourceTimeout:
        return 'blocked'


def test_private_scope_allows_real_nested_full_backup_but_retains_both_native_owners(library, tmp_path):
    app, workspace, book = library
    broker = ResourceBroker.for_app(app.root)
    original = app.database.read_bytes()
    with ThreadPoolExecutor(max_workers=1) as worker:
        with _idle_library(app, lambda: False):
            with exclusive_writer(app.root):
                with exclusive_writer(app.root):
                    assert broker.snapshot()['leases'] == []
                    assert worker.submit(writer_attempt, app.root).result(timeout=5) == 'blocked'
                    assert worker.submit(admission_attempt, broker).result(timeout=5) == 'blocked'
            assert worker.submit(writer_attempt, app.root).result(timeout=5) == 'blocked'
            archive = tmp_path / 'actual-full-backup'
            digest = create_backup(app, archive)
            assert worker.submit(admission_attempt, broker).result(timeout=5) == 'blocked'
        assert worker.submit(writer_attempt, app.root).result(timeout=5) == 'entered'
        assert worker.submit(admission_attempt, broker).result(timeout=5) == 'entered'
    restored = LibraryApp(restore_backup(archive, tmp_path / 'fresh-restored', digest))
    row = restored.search(workspace, 'Україна')[0]
    assert restored.copy(workspace, row.ref, row.revision, 'quote') == 'Україна'
    assert restored.assets.resolve(book['asset']).read_bytes() == app.assets.resolve(book['asset']).read_bytes()
    assert app.database.read_bytes() == original


def test_ordinary_gate_and_writer_remain_nonreentrant(library):
    app, *_ = library
    broker = ResourceBroker.for_app(app.root)
    with exclusive_writer(app.root):
        with pytest.raises(WriterBusy):
            with exclusive_writer(app.root):
                pytest.fail('An ordinary nested writer must not borrow maintenance authority.')
        with pytest.raises(WriterBusy):
            with _maintenance_writer(app.root):
                pytest.fail('Maintenance cannot adopt an existing ordinary writer.')
    with broker._gate(time.monotonic() + 1, lambda: False):
        with pytest.raises(ResourceTimeout):
            with broker._gate(time.monotonic() + .02, lambda: False):
                pytest.fail('An ordinary nested admission must not borrow maintenance authority.')


@pytest.mark.parametrize('interruption', [RuntimeError, KeyboardInterrupt, SystemExit])
def test_interrupted_private_scope_releases_actual_owners_and_its_borrowing_state(library, interruption):
    app, *_ = library
    broker = ResourceBroker.for_app(app.root)
    with pytest.raises(interruption):
        with _idle_library(app, lambda: False):
            with exclusive_writer(app.root):
                assert broker.snapshot()['leases'] == []
                raise interruption('Actual owner body interrupted.')
    with ThreadPoolExecutor(max_workers=1) as worker:
        assert worker.submit(writer_attempt, app.root).result(timeout=5) == 'entered'
        assert worker.submit(admission_attempt, broker).result(timeout=5) == 'entered'
    with exclusive_writer(app.root):
        with pytest.raises(WriterBusy):
            with exclusive_writer(app.root):
                pytest.fail('Maintenance borrowing leaked into an ordinary operation.')


def test_active_native_resource_reservation_refuses_maintenance_without_revoking_it(library):
    app, *_ = library
    broker = ResourceBroker.for_app(app.root)
    with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='actual-owner') as lease:
        with pytest.raises(TrustError, match='Finish current library operations'):
            with _idle_library(app, lambda: False):
                pytest.fail('A live resource owner cannot be assumed idle.')
        assert lease._lock.held and not lease._released
        assert broker.snapshot()['leases'][0]['id'] == lease.id
    assert broker.snapshot()['leases'] == []
    with _idle_library(app, lambda: False):
        assert broker.snapshot()['leases'] == []


def test_cancelled_nested_snapshot_preserves_outer_native_ownership(library):
    app, *_ = library
    broker = ResourceBroker.for_app(app.root)
    with _idle_library(app, lambda: False):
        with pytest.raises(ResourceCancelled):
            broker.snapshot(cancelled=lambda: True)
        with ThreadPoolExecutor(max_workers=1) as worker:
            assert worker.submit(admission_attempt, broker).result(timeout=5) == 'blocked'
            assert worker.submit(writer_attempt, app.root).result(timeout=5) == 'blocked'
        assert broker.snapshot()['leases'] == []


CHILD = r"""
import json,sys,time
from pathlib import Path
sys.path[:0] = sys.argv[2:4]
import carr_library.ingest.writer_guard as selected_writer
assert Path(selected_writer.__file__).resolve() == Path(sys.argv[4]).resolve()
from carr_library.ingest.writer_guard import exclusive_writer,WriterBusy
from carr_library.operations import ResourceBroker
from carr_library.operations.models import ResourceTimeout
result={}
try:
    with exclusive_writer(sys.argv[1]):
        result['writer']='entered'
except WriterBusy:
    result['writer']='blocked'
try:
    ResourceBroker.for_app(sys.argv[1])
    result['admission']='entered'
except ResourceTimeout:
    result['admission']='blocked'
print(json.dumps(result),flush=True)
"""


def child(root):
    import bootstrap
    import carr_library.ingest.writer_guard as selected_writer
    package = Path(selected_writer.__file__).resolve().parents[2]
    boot = Path(bootstrap.__file__).resolve().parent.parent
    result = run_process([sys.executable, '-I', '-B', '-c', CHILD, str(root),
                          str(package), str(boot), str(Path(selected_writer.__file__).resolve())],
                         budget=AudioBudget(timeout=12, reserve_disk_bytes=0), owned_tree=True)
    assert result.returncode == 0
    return json.loads(result.stdout)


def test_actual_owned_child_cannot_borrow_parent_maintenance_scope(library):
    app, *_ = library
    with _idle_library(app, lambda: False):
        assert child(app.root) == {'writer': 'blocked', 'admission': 'blocked'}
    assert child(app.root) == {'writer': 'entered', 'admission': 'entered'}


@pytest.mark.parametrize('owner', ['writer', 'admission'])
@pytest.mark.parametrize('replacement', ['root', 'leaf'])
def test_changed_actual_root_or_lock_leaf_cannot_borrow_and_original_owner_can_recover(
        library, owner, replacement):
    app, *_ = library
    broker = ResourceBroker.for_app(app.root)
    root = app.root if owner == 'writer' else broker.root
    leaf = root / (LOCK_NAME if owner == 'writer' else '.admission.lock')
    context = (_maintenance_writer(root) if owner == 'writer'
               else broker._maintenance_gate(time.monotonic() + 1, lambda: False))
    def nested():
        return (exclusive_writer(root) if owner == 'writer'
                else broker._gate(time.monotonic() + .1, lambda: False))
    with context:
        target = root if replacement == 'root' else leaf
        old = target.with_name(target.name + '-held-original')
        before = target.lstat()
        try:
            target.rename(old)
        except PermissionError:
            assert os.name == 'nt'
            after = target.lstat()
            assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
            with nested():
                pass
        else:
            try:
                if replacement == 'root':
                    target.mkdir()
                    (target / leaf.name).touch()
                else:
                    target.touch()
                with pytest.raises((WriterGuardError, ResourceStateError)):
                    with nested():
                        pytest.fail('A replaced namespace cannot borrow the retained native owner.')
            finally:
                if replacement == 'root':
                    (target / leaf.name).unlink()
                    target.rmdir()
                else:
                    target.unlink()
                old.rename(target)
            with nested():
                pass
    assert writer_attempt(app.root) == 'entered'
    assert admission_attempt(broker) == 'entered'


@pytest.mark.parametrize('replacement', ['root', 'leaf'])
def test_false_cancellation_callback_cannot_replace_a_borrowed_admission_identity(library, replacement):
    app, *_ = library
    broker = ResourceBroker.for_app(app.root)
    leaf = broker.root / '.admission.lock'
    target = broker.root if replacement == 'root' else leaf
    old = target.with_name(target.name + '-callback-original')
    moved, denied = [], []
    def replace_then_continue():
        try:
            target.rename(old)
        except PermissionError:
            assert os.name == 'nt'
            denied.append(True)
        else:
            moved.append(True)
            if replacement == 'root':
                target.mkdir()
                (target / leaf.name).touch()
            else:
                target.touch()
        return False
    with broker._maintenance_gate(time.monotonic() + 1, lambda: False):
        before = target.lstat()
        try:
            try:
                with broker._gate(time.monotonic() + .1, replace_then_continue):
                    assert denied and not moved
                    after = target.lstat()
                    assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
            except ResourceStateError:
                assert moved and not denied
        finally:
            if moved:
                if replacement == 'root':
                    (target / leaf.name).unlink()
                    target.rmdir()
                else:
                    target.unlink()
                old.rename(target)
        with broker._gate(time.monotonic() + .1, lambda: False):
            assert broker.snapshot()['leases'] == []
    assert admission_attempt(broker) == 'entered'
