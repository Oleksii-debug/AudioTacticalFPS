"""Real current atomic groups: native commit boundaries and durable acknowledgements.

Only the existing trusted child bootstrap is observed. Every parser, retained
original, checkpoint, publication, receipt, native family and resource lease is
the actual product owner; no successful worker result is manufactured.
"""
from contextlib import closing, contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import capture_process
from carr_library.extract.page_ocr import config_from_dict
from carr_library.ingest import worker
from carr_library.ingest.batches import ImportBatchStore
from carr_library.ingest.group_policy import AtomicImportGroup
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.source_profiles import OriginalTextProfile
from carr_library.operations import ResourceBroker


ANCHOR = "runpy.run_module('carr_library.ingest.worker',run_name='__main__')"


def fixture(tmp_path, *, count=3, field_bytes=70000, profiled=True):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Actual bounded atomic imports')
    selected = tmp_path / 'selected'
    selected.mkdir()
    originals = {}
    for number in range(count):
        fields = (f'Original {number}\r\n' + 'x' * field_bytes, '',
                  f'Whole quote {number}: Незмінний оригінал 🎧.', '')
        raw = b'\xef\xbb\xbf' + '\f'.join(fields).encode('utf-8')
        path = selected / f'{number:03d}.txt'
        path.write_bytes(raw)
        originals[path.name] = (raw, fields)
    profile = OriginalTextProfile(max(256 * 1024, field_bytes * 2),
                                  max(128 * 1024, field_bytes + 1024), 4)
    options = {'source_profile': profile} if profiled else {}
    batch = app.plan_import_batch_page(workspace, [selected], file_budget=1000, **options)
    assert len(batch['rows']) == count
    return app, workspace, selected, originals, profile, batch


def close(app):
    assert app.close_search() is True


def request_path(app, request_id):
    return app.root / 'import-requests' / (request_id + '.json')


def batch_path(app, batch):
    return app.root / 'import-batches' / (batch['batch_id'] + '.json')


def prepare(app, workspace, batch, profile):
    config = config_from_dict(batch['config'])
    return tuple(worker.prepare_request(app.root, workspace, row['source'],
        ImportBatchStore._metadata(row, batch), config, request_id=row['request_id'],
        expected_manifest=row['manifest'], source_profile=profile) for row in batch['rows'])


def native_observer(monkeypatch, *, child_hook=''):
    invoke, start = worker._invoke, capture_process.start_owned_process
    messages, outcomes, processes = [], [], []

    def observed_invoke(message, **options):
        messages.append(deepcopy(message))
        result = invoke(message, **options)
        outcomes.append(deepcopy(result))
        return result

    def observed_start(command, *args, **options):
        if isinstance(command, list) and '-c' in command:
            index = command.index('-c') + 1
            if ANCHOR in command[index]:
                command = list(command)
                if child_hook:
                    assert command[index].count(ANCHOR) == 1
                    command[index] = command[index].replace(
                        ANCHOR, 'exec(' + repr(child_hook) + '); ' + ANCHOR)
                process = start(command, *args, **options)
                processes.append(process)
                return process
        return start(command, *args, **options)

    monkeypatch.setattr(worker, '_invoke', observed_invoke)
    monkeypatch.setattr(capture_process, 'start_owned_process', observed_start)
    return messages, outcomes, processes


def assert_settled(app, processes):
    assert processes and all(process.poll() is not None for process in processes)
    assert ResourceBroker.for_app(app.root).snapshot()['leases'] == []


def assert_publications(app, workspace, batch, originals, profile):
    assert batch['counts']['complete'] == len(batch['rows'])
    assert batch['source_profile'] == profile.to_dict()
    for row in batch['rows']:
        raw, fields = originals[row['file']]
        result = row['result']
        assert result['state'] == 'complete' and result['isolated'] and result['verified']
        assert result['completed'] == result['total'] == len(fields)
        assert result['request_id'] == row['request_id']
        request = worker.load_request(app.root, row['request_id'])
        assert request['state'] == 'complete' and request['result'] == result
        assert request['expected_manifest'] == row['manifest']
        with app.read(workspace) as db:
            assert tuple(item[0] for item in db.execute(
                'SELECT raw FROM page WHERE revision=? ORDER BY ordinal', (result['id'],))) == fields
            assert db.execute('SELECT config FROM revision WHERE id=?',
                              (result['id'],)).fetchone()[0] == canonical(profile.configuration())
            assert tuple(db.execute('SELECT request_id,attempt FROM import_publication '
                'WHERE revision=?', (result['id'],)).fetchone()) == (row['request_id'], request['attempt'])
        assert (app.assets_dir / (sha256(raw).hexdigest() + '.txt')).read_bytes() == raw
        page = app.search_page(workspace, fields[2], limit=5, page_budget=20)
        assert len(page.results) == 1
        hit = page.results[0]
        assert hit.verified and app.copy(workspace, hit.ref, hit.revision, 'quote') == fields[2]
    with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
        assert db.execute("SELECT count(*) FROM job WHERE state='complete'").fetchone()[0] == len(originals)
        assert db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == len(originals) * 4


@pytest.mark.parametrize('maximum_requests,expected_sizes', [(1, [1, 1, 1]), (2, [2, 1]), (1000, [3])])
def test_one_real_family_per_bounded_group_and_only_committed_progress(
        tmp_path, monkeypatch, maximum_requests, expected_sizes):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path)
    messages, outcomes, processes = native_observer(monkeypatch)
    progress = []
    try:
        def observed(value):
            with app.read(workspace) as db:
                durable = db.execute('SELECT count(*) FROM import_publication').fetchone()[0]
            completed = value['counts']['complete']
            assert completed <= durable
            if not progress or completed != progress[-1]:
                progress.append(completed)
        result = app.run_import_batch(workspace, batch['batch_id'], timeout=90,
            atomic_group=AtomicImportGroup(maximum_requests=maximum_requests), progress=observed)
        assert [len(value['requests']) for value in messages] == expected_sizes
        assert all(value['action'] == 'import_group' for value in messages)
        assert len(processes) == len(expected_sizes)
        assert [value['completed'] for value in outcomes] == expected_sizes
        expected_progress = [0]
        for count in expected_sizes:
            expected_progress.append(expected_progress[-1] + count)
        assert progress == expected_progress
        assert_publications(app, workspace, result, originals, profile)
        assert_settled(app, processes)
        assert {path.name: path.read_bytes() for path in selected.iterdir()} == {
            name: raw for name, (raw, _) in originals.items()}
    finally:
        close(app)


def test_default_route_still_launches_one_original_request_per_source(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path, count=2)
    messages, outcomes, processes = native_observer(monkeypatch)
    try:
        result = app.run_import_batch(workspace, batch['batch_id'], timeout=90)
        assert len(messages) == len(processes) == 2
        assert all(value.get('action') != 'import_group' and 'request_id' in value for value in messages)
        assert_publications(app, workspace, result, originals, profile)
        assert_settled(app, processes)
    finally:
        close(app)


@pytest.mark.parametrize('reason', ['ordinary-plan', 'source-bytes', 'fragments'])
def test_explicit_group_refuses_incompatible_or_oversized_member_before_preparation(
        tmp_path, monkeypatch, reason):
    app, workspace, selected, originals, profile, batch = fixture(
        tmp_path, count=2, profiled=reason != 'ordinary-plan')
    messages, outcomes, processes = native_observer(monkeypatch)
    before = batch_path(app, batch).read_bytes()
    policy = (AtomicImportGroup(maximum_source_bytes=1) if reason == 'source-bytes' else
              AtomicImportGroup(maximum_fragments=3) if reason == 'fragments' else AtomicImportGroup())
    try:
        with pytest.raises(ValueError):
            app.run_import_batch(workspace, batch['batch_id'], timeout=90, atomic_group=policy)
        assert batch_path(app, batch).read_bytes() == before
        directory = app.root / 'import-requests'
        assert not directory.exists() or not any(directory.iterdir())
        assert messages == outcomes == processes == []
        assert app.browse(workspace) == ()
    finally:
        close(app)


def test_matching_complete_sidecar_cannot_promote_atomic_row_without_receipt(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path, count=1)
    request, = prepare(app, workspace, batch, profile)
    forged = dict(request, state='complete', result=dict(state='complete',
        edition=batch['rows'][0]['edition_id'], request_id=request['request_id'],
        completed=4, total=4, id='a' * 64, isolated=True, verified=True))
    worker._store(app.root, request['request_id'], forged)
    before = request_path(app, request['request_id']).read_bytes()
    messages, outcomes, processes = native_observer(monkeypatch)
    try:
        # The unchanged ordinary observation can display an external completion.
        # The explicit group must independently load the still-queued saved row.
        assert app.import_batch(workspace, batch['batch_id'])['counts']['complete'] == 1
        assert json.loads(batch_path(app, batch).read_bytes())['rows'][0]['state'] == 'queued'
        result = app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                                      atomic_group=AtomicImportGroup())
        assert result['counts']['complete'] == 0 and result['counts']['failed'] == 1
        assert 'receipt' in result['rows'][0]['message']
        assert messages == outcomes == processes == []
        assert request_path(app, request['request_id']).read_bytes() == before
        with app.read(workspace) as db:
            assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM page').fetchone()[0] == 0
        assert ResourceBroker.for_app(app.root).snapshot()['leases'] == []
    finally:
        close(app)


def test_actual_broker_constructor_cancellation_preserves_fresh_requests(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path, count=2)
    records = prepare(app, workspace, batch, profile)
    before = {record['request_id']: request_path(app, record['request_id']).read_bytes()
              for record in records}
    messages, outcomes, processes = native_observer(monkeypatch)
    original = ResourceBroker._gate
    entered = []

    @contextmanager
    def actual_gate(self, deadline, cancelled):
        entered.append(self.root)
        with original(self, deadline, cancelled):
            yield

    try:
        with monkeypatch.context() as patch:
            patch.setattr(ResourceBroker, '_gate', actual_gate)
            result = worker.run_request_group(app.root, workspace,
                tuple(record['request_id'] for record in records),
                atomic_group=AtomicImportGroup(), cancelled=lambda: bool(entered), timeout=90)
        assert entered and all(value['state'] == 'cancelled' for value in result)
        assert [value['request_id'] for value in result] == [record['request_id'] for record in records]
        assert messages == outcomes == processes == []
        assert {identity: request_path(app, identity).read_bytes() for identity in before} == before
        assert all(worker.load_request(app.root, identity).get('attempt') is None for identity in before)
        assert ResourceBroker.for_app(app.root).snapshot()['leases'] == []
    finally:
        close(app)


def boundary_hook(marker, *, phase, stop):
    return f"""
import os, json, time, sqlite3
from contextlib import closing
from pathlib import Path
from carr_library.ingest.group_publication import _AtomicCatalogGroup
from carr_library.ingest.pipeline import Ingest
marker = Path({str(marker)!r})
phase = {phase!r}
original = getattr(_AtomicCatalogGroup, 'finish_sources' if phase == 'before' else 'settle')
def boundary(self, *args, **kwargs):
    if phase == 'journal':
        assert self.committed and not self.storage.db.in_transaction
        actual_set = Ingest._set
        changed = []
        def after_first(journal, *values, **options):
            value = actual_set(journal, *values, **options)
            changed.append(values[0])
            if len(changed) == 1:
                assert journal.db.in_transaction
                states = [list(row) for row in journal.db.execute('SELECT state,count FROM job ORDER BY id')]
                assert sum(state == 'complete' for state, _ in states) == 1
                with closing(sqlite3.connect(self.app.database.as_uri() + '?mode=ro', uri=True)) as db:
                    receipts = db.execute('SELECT count(*) FROM import_publication').fetchone()[0]
                assert receipts == len(self.entries)
                checkpoints = journal.db.execute('SELECT count(*) FROM checkpoint').fetchone()[0]
                assert checkpoints == len(self.entries) * 4
                temporary = marker.with_suffix('.pending')
                temporary.write_text(json.dumps(dict(phase=phase, receipts=receipts, states=states,
                    checkpoints=checkpoints, pid=os.getpid())), encoding='utf-8')
                temporary.replace(marker)
                {'os._exit(73)' if stop == 'crash' else 'time.sleep(120)'}
            return value
        Ingest._set = after_first
        return original(self, *args, **kwargs)
    if phase == 'before':
        value = original(self, *args, **kwargs)
        assert self.storage.db.in_transaction and not self.committed
        receipts = self.storage.db.execute('SELECT count(*) FROM import_publication').fetchone()[0]
    else:
        assert self.committed and not self.storage.db.in_transaction
        with closing(sqlite3.connect(self.app.database.as_uri() + '?mode=ro', uri=True)) as db:
            receipts = db.execute('SELECT count(*) FROM import_publication').fetchone()[0]
    with closing(sqlite3.connect((self.app.root / 'imports.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        states = [list(row) for row in db.execute('SELECT state,count FROM job ORDER BY id')]
        checkpoints = db.execute('SELECT count(*) FROM checkpoint').fetchone()[0]
    assert receipts == len(self.entries)
    assert checkpoints == len(self.entries) * 4
    assert all(state != 'complete' and count == 4 for state, count in states)
    temporary = marker.with_suffix('.pending')
    temporary.write_text(json.dumps(dict(phase=phase, receipts=receipts, states=states,
        checkpoints=checkpoints, pid=os.getpid())), encoding='utf-8')
    temporary.replace(marker)
    {'os._exit(73)' if stop == 'crash' else 'time.sleep(120)'}
    return value if phase == 'before' else original(self, *args, **kwargs)
setattr(_AtomicCatalogGroup, 'finish_sources' if phase == 'before' else 'settle', boundary)
"""


@pytest.mark.parametrize('phase', ['before', 'after', 'journal'])
@pytest.mark.parametrize('stop', ['crash', 'cancel'])
def test_real_child_death_and_cancel_preserve_atomic_commit_and_same_id_resume(
        tmp_path, monkeypatch, phase, stop):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path)
    marker = tmp_path / 'actual-boundary.json'
    try:
        with monkeypatch.context() as patch:
            messages, outcomes, processes = native_observer(patch,
                child_hook=boundary_hook(marker, phase=phase, stop=stop))
            first = app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                atomic_group=AtomicImportGroup(), cancelled=lambda: stop == 'cancel' and marker.exists())
        assert marker.is_file(), first
        observed = json.loads(marker.read_text(encoding='utf-8'))
        assert observed['phase'] == phase and observed['receipts'] == 3
        assert observed['checkpoints'] == 12 and len(observed['states']) == 3
        assert len(messages) == len(processes) == len(outcomes) == 1
        assert len(messages[0]['requests']) == 3
        assert observed['pid'] == processes[0].pid
        if stop == 'crash':
            assert processes[0].returncode == 73
        assert_settled(app, processes)
        assert all(worker.load_request(app.root, row['request_id'])['asset_sha256']
                   == row['manifest']['sha256'] for row in batch['rows'])
        with app.read(workspace) as db:
            assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == (
                0 if phase == 'before' else 3)
            assert db.execute('SELECT count(*) FROM page').fetchone()[0] == (
                0 if phase == 'before' else 12)
        with closing(sqlite3.connect(app.root / 'imports.sqlite')) as db:
            assert db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 12
            states = tuple(row[0] for row in db.execute('SELECT state FROM job'))
        if phase == 'before':
            assert first['counts']['complete'] == 0
            assert all(state != 'complete' for state in states)
            expected = 'failed' if stop == 'crash' else 'cancelled'
            assert all(row['result']['state'] == expected for row in first['rows'])
        else:
            assert_publications(app, workspace, first, originals, profile)
            assert states == ('complete',) * 3
            expected = 'failed' if stop == 'crash' else 'cancelled'
            assert all(row['result']['worker_state'] == expected
                       and row['result']['recovered_publication'] for row in first['rows'])
        # The exact retained originals, request IDs and checkpoint rows recover
        # without reopening any now-deleted external input.
        for path in selected.iterdir():
            path.unlink()
        with monkeypatch.context() as patch:
            resumed_messages, resumed_outcomes, resumed_processes = native_observer(patch)
            resumed = app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                atomic_group=AtomicImportGroup(), retry_failed=True)
        assert [row['request_id'] for row in resumed['rows']] == [
            row['request_id'] for row in batch['rows']]
        assert_publications(app, workspace, resumed, originals, profile)
        if phase == 'before':
            assert len(resumed_messages) == len(resumed_processes) == 1
            assert_settled(app, resumed_processes)
        else:
            assert resumed_messages == resumed_outcomes == resumed_processes == []
    finally:
        close(app)


def spill_hook(marker):
    return f"""
import json, sqlite3
from contextlib import closing
from pathlib import Path
from carr_library.ingest.group_publication import _AtomicCatalogGroup
marker = Path({str(marker)!r})
initialize = _AtomicCatalogGroup.__init__
defer = _AtomicCatalogGroup.defer
observed = []
def initialized(self, *args, **kwargs):
    initialize(self, *args, **kwargs)
    assert self.storage.db.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
    self.storage.db.execute('PRAGMA cache_size=1')
    self.storage.db.execute('PRAGMA cache_spill=ON')
def deferred(self, *args, **kwargs):
    result = defer(self, *args, **kwargs)
    assert self.storage.db.in_transaction and not self.committed
    assert self.storage.db.execute('PRAGMA cache_size').fetchone()[0] == 1
    try:
        with closing(sqlite3.connect(self.app.database.as_uri() + '?mode=ro',
                                     uri=True, timeout=0)) as reader:
            reader.execute('SELECT count(*) FROM page').fetchone()
    except sqlite3.OperationalError as exc:
        assert exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
        observed.append(len(self.staged))
    else:
        raise AssertionError('The actual cache-spilled writer must exclude this separate reader.')
    temporary = marker.with_suffix('.pending')
    temporary.write_text(json.dumps(observed), encoding='utf-8')
    temporary.replace(marker)
    return result
_AtomicCatalogGroup.__init__ = initialized
_AtomicCatalogGroup.defer = deferred
"""


def test_two_real_members_finish_under_actual_exclusive_cache_spill(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile, batch = fixture(
        tmp_path, count=2, field_bytes=2 * 1024**2)
    marker = tmp_path / 'actual-spill.json'
    messages, outcomes, processes = native_observer(monkeypatch, child_hook=spill_hook(marker))
    try:
        result = app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                                      atomic_group=AtomicImportGroup())
        assert marker.is_file(), result
        assert json.loads(marker.read_text(encoding='utf-8')) == [1, 2]
        assert len(messages) == len(processes) == 1 and len(messages[0]['requests']) == 2
        assert_publications(app, workspace, result, originals, profile)
        assert_settled(app, processes)
    finally:
        close(app)


def test_actual_committed_group_recovers_lost_batch_ack_without_another_child(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path)
    original_store = ImportBatchStore._store
    intercepted = []
    try:
        def before_ack(self, record, **options):
            if (record['batch_id'] == batch['batch_id']
                    and all(row['state'] == 'complete' for row in record['rows'])):
                with self.app.read(workspace) as db:
                    assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 3
                intercepted.append(deepcopy(record))
                raise SystemExit(73)
            return original_store(self, record, **options)
        with monkeypatch.context() as patch:
            patch.setattr(ImportBatchStore, '_store', before_ack)
            messages, outcomes, processes = native_observer(patch)
            with pytest.raises(SystemExit) as stopped:
                app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                                      atomic_group=AtomicImportGroup())
        assert stopped.value.code == 73 and len(intercepted) == 1
        assert len(messages) == len(processes) == 1
        assert_settled(app, processes)
        saved = json.loads(batch_path(app, batch).read_bytes())
        assert saved['counts']['complete'] == 0
        assert {row['state'] for row in saved['rows']} == {'running'}
        attempts = {row['request_id']: worker.load_request(app.root, row['request_id'])['attempt']
                    for row in batch['rows']}
        for path in selected.iterdir():
            path.unlink()
        with monkeypatch.context() as patch:
            calls, replies, children = native_observer(patch)
            result = app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                                          atomic_group=AtomicImportGroup())
        assert calls == replies == children == []
        assert {row['request_id']: worker.load_request(app.root, row['request_id'])['attempt']
                for row in batch['rows']} == attempts
        assert_publications(app, workspace, result, originals, profile)
    finally:
        close(app)


def test_late_progress_owner_rebind_does_not_authorize_another_group(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile, batch = fixture(tmp_path)
    root, database, assets = app.root, app.database, app.assets_dir
    other = LibraryApp(tmp_path / 'other')
    messages, outcomes, processes = native_observer(monkeypatch)
    try:
        def progress(record):
            if record['counts']['complete'] == 1:
                app.root, app.database, app.assets_dir = other.root, other.database, other.assets_dir
        with pytest.raises(ValueError, match='captured import batch library changed'):
            app.run_import_batch(workspace, batch['batch_id'], timeout=90,
                atomic_group=AtomicImportGroup(maximum_requests=1), progress=progress)
        assert len(messages) == len(processes) == 1
        app.root, app.database, app.assets_dir = root, database, assets
        with app.read(workspace) as db:
            assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 1
        saved = json.loads(batch_path(app, batch).read_bytes())
        assert saved['counts']['complete'] == 1
        assert_settled(app, processes)
        with closing(sqlite3.connect(other.database)) as db:
            assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    finally:
        app.root, app.database, app.assets_dir = root, database, assets
        close(app)
        close(other)
