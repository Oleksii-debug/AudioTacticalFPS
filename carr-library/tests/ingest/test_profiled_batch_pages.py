"""Explicit batch source profiles through actual current workers and passive backups."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pytest

from carr_library.application import LibraryApp
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
from carr_library.ingest import source_profiles, worker
from carr_library.ingest.batches import ImportBatchStore
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.scan_pages import (
    selection_binding, successor_id, validate_cursor, validate_scan_relations,
)
from carr_library.ingest.source_profiles import OriginalTextProfile
from carr_library.library_backup import restore_backup, verify_backup


def close(app):
    callback = getattr(app, 'close_search', None)
    if callback is not None:
        assert callback(), 'The actual retained reader must close before fixture deletion.'


def setup(tmp_path, count=3):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Original fields in explicit scan pages')
    selected = tmp_path / 'selected originals'
    selected.mkdir()
    originals = {}
    for number in range(count):
        fields = (f'Field {number} ' + 'x' * 70000, '',
                  f'Exactneedle {number} untouched Привіт 🎧.', '')
        raw = b'\xef\xbb\xbf' + '\f'.join(fields).encode('utf-8')
        path = selected / f'{number:03d}.txt'
        path.write_bytes(raw)
        originals[path.name] = (raw, fields)
    profile = OriginalTextProfile(256 * 1024, 128 * 1024, 4)
    return app, workspace, selected, originals, profile


def journal(app, batch):
    return app.root / 'import-batches' / (batch['batch_id'] + '.json')


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def assert_published(app, workspace, batch, originals, profile):
    assert batch['version'] == 3 and batch['source_profile'] == profile.to_dict()
    assert batch['counts']['complete'] == len(batch['rows'])
    for row in batch['rows']:
        raw, fields = originals[row['file']]
        result = row['result']
        assert result['state'] == 'complete' and result['isolated'] and result['verified']
        assert result['completed'] == result['total'] == len(fields)
        assert result['edition'] == row['edition_id']
        request = worker.load_request(app.root, row['request_id'])
        assert request['request_id'] == result['request_id'] == row['request_id']
        assert request['source_profile'] == profile.to_dict() and request['state'] == 'complete'
        with app.read(workspace) as db:
            assert tuple(item[0] for item in db.execute(
                'SELECT raw FROM page WHERE revision=? ORDER BY ordinal', (result['id'],))) == fields
            assert db.execute('SELECT config FROM revision WHERE id=?',
                              (result['id'],)).fetchone()[0] == canonical(profile.configuration())
            receipt = db.execute('SELECT request_id,attempt FROM import_publication WHERE revision=?',
                                 (result['id'],)).fetchone()
            assert tuple(receipt) == (row['request_id'], request['attempt'])
        assert (app.assets_dir / (sha256(raw).hexdigest() + '.txt')).read_bytes() == raw
        page = app.search_page(workspace, fields[2], limit=5, page_budget=20)
        assert len(page.results) == 1 and page.results[0].verified
        hit = page.results[0]
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == fields[2]


def test_default_v1_v2_shapes_and_cursor_binding_remain_exact(tmp_path):
    app, workspace, selected, originals, profile = setup(tmp_path)
    try:
        old = app.plan_import_batch(workspace, [selected])
        page = app.plan_import_batch_page(workspace, [selected], file_budget=1)
        expected = {'version', 'batch_id', 'data_dir', 'workspace', 'created', 'updated',
                    'state', 'collections', 'recursive', 'config', 'rows', 'counts', 'total'}
        assert old['version'] == 1 and set(old) == expected
        assert page['version'] == 2 and set(page) == expected | {'scan'}
        roots = page['scan']['roots']
        encoded = json.dumps([roots, True], ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
        binding = sha256(encoded).hexdigest()
        assert selection_binding(roots, True) == binding
        assert validate_cursor(page['scan']['next_cursor'])['binding'] == binding
        before = journal(app, page).read_bytes()
        assert LibraryApp(app.root).import_batch(workspace, page['batch_id']) == page
        assert journal(app, page).read_bytes() == before
        assert not (app.root / 'import-requests').exists() or not any((app.root / 'import-requests').iterdir())
    finally:
        close(app)


def test_v3_saved_successors_use_same_profile_real_workers_and_exact_formfeed_fields(tmp_path):
    app, workspace, selected, originals, profile = setup(tmp_path, 2)
    reopened = None
    try:
        first = app.plan_import_batch_page(workspace, [selected], file_budget=1,
                                           source_profile=profile)
        assert first['version'] == 3 and first['scan']['next_cursor']
        assert first['source_profile'] == profile.to_dict()
        assert not (app.root / 'import-requests').exists() or not any((app.root / 'import-requests').iterdir())
        state = validate_cursor(first['scan']['next_cursor'])
        assert state['binding'] == selection_binding(first['scan']['roots'], True,
                                                     source_profile=profile)
        assert state['binding'] != selection_binding(first['scan']['roots'], True)
        first = app.run_import_batch(workspace, first['batch_id'], timeout=90)
        assert_published(app, workspace, first, originals, profile)
        request_bytes = (app.root / 'import-requests' /
                         (first['rows'][0]['request_id'] + '.json')).read_bytes()
        close(app)
        reopened = LibraryApp(app.root)
        second = reopened.continue_import_scan(workspace, first['batch_id'])
        assert second['source_profile'] == first['source_profile']
        assert second['scan']['previous_batch'] == first['batch_id']
        assert second['scan']['next_cursor'] is not None
        second = reopened.run_import_batch(workspace, second['batch_id'], timeout=90)
        assert_published(reopened, workspace, second, originals, profile)
        terminal = reopened.continue_import_scan(workspace, second['batch_id'])
        assert terminal['rows'] == [] and terminal['scan']['next_cursor'] is None
        assert terminal['source_profile'] == first['source_profile']
        assert terminal['scan']['previous_batch'] == second['batch_id']
        again = reopened.run_import_batch(workspace, first['batch_id'], timeout=90)
        assert again['rows'][0]['result'] == first['rows'][0]['result']
        assert (app.root / 'import-requests' /
                (first['rows'][0]['request_id'] + '.json')).read_bytes() == request_bytes
        with reopened.read(workspace) as db:
            assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2
        assert {p.name: p.read_bytes() for p in selected.iterdir()} == {
            name: raw for name, (raw, _) in originals.items()}
    finally:
        if reopened is not None:
            close(reopened)
        close(app)


@pytest.mark.parametrize('changed', ['profile', 'cursor', 'mime'])
def test_resigned_v3_metadata_cannot_retarget_saved_profile_or_cursor(tmp_path, changed):
    app, workspace, selected, originals, profile = setup(tmp_path)
    try:
        page = app.plan_import_batch_page(workspace, [selected], file_budget=1,
                                          source_profile=profile)
        altered = deepcopy(page)
        if changed == 'profile':
            altered['source_profile']['maximum_bytes'] -= 1
        elif changed == 'cursor':
            value = json.loads(urlsafe_b64decode(altered['scan']['next_cursor']))
            value['binding'] = '0' * 64
            altered['scan']['next_cursor'] = urlsafe_b64encode(
                json.dumps(value, separators=(',', ':')).encode()).decode('ascii')
        else:
            altered['rows'][0]['manifest']['mime'] = 'application/pdf'
        path = journal(app, page)
        path.write_text(json.dumps(altered, ensure_ascii=False), encoding='utf-8')
        before = path.read_bytes()
        with pytest.raises(ValueError):
            app.import_batch(workspace, page['batch_id'])
        assert path.read_bytes() == before
        assert not (app.root / 'import-requests').exists() or not any((app.root / 'import-requests').iterdir())
    finally:
        close(app)


def test_cancel_after_actual_profile_snapshot_leaves_parent_and_child_unpublished(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile = setup(tmp_path)
    try:
        first = app.plan_import_batch_page(workspace, [selected], file_budget=1,
                                           source_profile=profile)
        before = journal(app, first).read_bytes()
        original = source_profiles.inspect_source
        observed = []
        def cancel_after_snapshot(path, selected_profile, **kwargs):
            value = original(path, selected_profile, **kwargs)
            observed.append((Path(path), value.digest, value.size))
            return value
        with monkeypatch.context() as patch:
            patch.setattr(source_profiles, 'inspect_source', cancel_after_snapshot)
            with pytest.raises(InterruptedError):
                app.continue_import_scan(workspace, first['batch_id'],
                                         cancelled=lambda: bool(observed))
        assert len(observed) == 1 and observed[0][0].name == '001.txt'
        assert observed[0][1:] == (sha256(originals['001.txt'][0]).hexdigest(),
                                   len(originals['001.txt'][0]))
        assert journal(app, first).read_bytes() == before
        child = successor_id(first['batch_id'], first['scan']['next_cursor'])
        assert not (app.root / 'import-batches' / (child + '.json')).exists()
        second = app.continue_import_scan(workspace, first['batch_id'])
        assert second['rows'][0]['file'] == '001.txt'
        assert second['source_profile'] == profile.to_dict()
    finally:
        close(app)


def test_v3_child_relation_rejects_another_explicit_valid_profile(tmp_path):
    app, workspace, selected, originals, profile = setup(tmp_path)
    try:
        first = app.plan_import_batch_page(workspace, [selected], file_budget=1,
                                           source_profile=profile)
        second = app.continue_import_scan(workspace, first['batch_id'])
        first = app.import_batch(workspace, first['batch_id'])
        records = {first['batch_id']: first, second['batch_id']: second}
        validate_scan_relations(records)
        changed = deepcopy(records)
        changed[second['batch_id']]['source_profile']['maximum_bytes'] -= 1
        with pytest.raises(ValueError, match='same paged batch profile'):
            validate_scan_relations(changed)
        assert app.import_batch(workspace, second['batch_id']) == second
    finally:
        close(app)


def test_actual_committed_worker_reply_reconciles_only_its_same_profile(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile = setup(tmp_path, 1)
    reopened = None
    try:
        first = app.plan_import_batch_page(workspace, [selected], source_profile=profile)
        actual = ImportBatchStore._store
        interrupted = []
        def stop_before_batch_result(self, record, **kwargs):
            if record['batch_id'] == first['batch_id'] and record['rows'][0]['state'] == 'complete':
                # The real worker returned and the actual publication is independently visible.
                row = record['rows'][0]
                request = worker.load_request(self.root, row['request_id'])
                assert request['state'] == 'complete'
                with self.app.read(workspace) as db:
                    assert db.execute('SELECT request_id FROM import_publication WHERE revision=?',
                                      (row['result']['id'],)).fetchone()[0] == row['request_id']
                interrupted.append(deepcopy(row['result']))
                raise OSError('Interrupted before the completed batch row was stored.')
            return actual(self, record, **kwargs)
        with monkeypatch.context() as patch:
            patch.setattr(ImportBatchStore, '_store', stop_before_batch_result)
            with pytest.raises(OSError, match='completed batch row'):
                app.run_import_batch(workspace, first['batch_id'], timeout=90)
        assert len(interrupted) == 1
        saved = json.loads(journal(app, first).read_bytes())
        assert saved['rows'][0]['state'] == 'running'
        request_path = app.root / 'import-requests' / (saved['rows'][0]['request_id'] + '.json')
        request_bytes = request_path.read_bytes()
        changed = json.loads(request_bytes)
        changed['source_profile']['maximum_bytes'] -= 1
        request_path.write_text(json.dumps(changed, ensure_ascii=False), encoding='utf-8')
        with pytest.raises(ValueError, match='batch identity'):
            app.import_batch(workspace, first['batch_id'])
        request_path.write_bytes(request_bytes)
        close(app)
        reopened = LibraryApp(app.root)
        observed = reopened.import_batch(workspace, first['batch_id'])
        assert observed['rows'][0]['result'] == interrupted[0]
        with monkeypatch.context() as patch:
            patch.setattr(worker, '_invoke', lambda *a, **k: pytest.fail('Completed receipt was reexecuted.'))
            complete = reopened.run_import_batch(workspace, first['batch_id'], timeout=90)
        assert complete['counts']['complete'] == 1
        assert request_path.read_bytes() == request_bytes
        assert_published(reopened, workspace, complete, originals, profile)
    finally:
        if reopened is not None:
            close(reopened)
        close(app)


def test_progress_interruption_keeps_actual_committed_row_and_resumes_remaining_same_ids(tmp_path):
    app, workspace, selected, originals, profile = setup(tmp_path, 2)
    reopened = None
    try:
        first = app.plan_import_batch_page(workspace, [selected], source_profile=profile)
        committed = []
        def interrupt_after_saved_progress(value):
            if value['counts']['complete'] == 1:
                assert json.loads(journal(app, first).read_bytes()) == value
                committed.append(deepcopy(value['rows'][0]['result']))
                raise SystemExit(73)
        with pytest.raises(SystemExit) as outcome:
            app.run_import_batch(workspace, first['batch_id'], timeout=90,
                                 progress=interrupt_after_saved_progress)
        assert outcome.value.code == 73 and len(committed) == 1
        assert not (app.root / 'import-requests' / (first['rows'][1]['request_id'] + '.json')).exists()
        first_request = app.root / 'import-requests' / (first['rows'][0]['request_id'] + '.json')
        receipt_bytes = first_request.read_bytes()
        close(app)
        reopened = LibraryApp(app.root)
        complete = reopened.run_import_batch(workspace, first['batch_id'], timeout=90)
        assert [row['request_id'] for row in complete['rows']] == [
            row['request_id'] for row in first['rows']]
        assert complete['rows'][0]['result'] == committed[0]
        assert first_request.read_bytes() == receipt_bytes
        assert_published(reopened, workspace, complete, originals, profile)
    finally:
        if reopened is not None:
            close(reopened)
        close(app)


def test_v3_full_backup_is_passive_then_explicit_run_and_rebackup_keep_profiles(tmp_path, monkeypatch):
    app, workspace, selected, originals, profile = setup(tmp_path)
    restored = again = None
    try:
        first = app.plan_import_batch_page(workspace, [selected], file_budget=1,
                                           source_profile=profile)
        second = app.continue_import_scan(workspace, first['batch_id'])
        archive = tmp_path / 'backup'
        checksum = app.backup(archive, capacity_profile=LARGE_SOURCE_PROFILE)
        manifest = json.loads((archive / 'manifest.json').read_bytes())
        assert manifest['version'] == 6 and manifest['pending']['version'] == 4
        assert manifest['capacity_profile'] == LARGE_SOURCE_PROFILE
        assert len(manifest['pending']['source_profiles']) == 2
        archive_bytes = inventory(archive)
        close(app)
        shutil.rmtree(selected)
        shutil.rmtree(app.root)
        with monkeypatch.context() as patch:
            patch.setattr(worker, '_invoke', lambda *a, **k: pytest.fail('Passive restore launched an importer.'))
            patch.setattr(worker, 'run_request', lambda *a, **k: pytest.fail('Passive restore adopted an import.'))
            verify_backup(archive, checksum)
            target = restore_backup(archive, tmp_path / 'restored', checksum)
        restored = LibraryApp(target)
        assert restored.browse(workspace) == ()
        pages = [restored.import_batch(workspace, item['batch_id']) for item in (first, second)]
        assert all(row['version'] == 3 and row['source_profile'] == profile.to_dict()
                   and row['scan']['resumable'] is False for row in pages)
        assert all(Path(row['source']).parent == restored.assets_dir
                   for batch in pages for row in batch['rows'])
        assert not (restored.root / 'import-requests').exists() or not any((restored.root / 'import-requests').iterdir())
        assert restored.continue_import_scan(workspace, first['batch_id'])['batch_id'] == second['batch_id']
        with pytest.raises(ValueError, match='historical only'):
            restored.continue_import_scan(workspace, second['batch_id'])
        for page in pages:
            completed = restored.run_import_batch(workspace, page['batch_id'], timeout=90)
            assert_published(restored, workspace, completed, originals, profile)
        rebackup = tmp_path / 'rebackup'
        second_hash = restored.backup(rebackup, capacity_profile=LARGE_SOURCE_PROFILE)
        close(restored)
        again = LibraryApp(restore_backup(rebackup, tmp_path / 'twice-restored', second_hash))
        for original in pages:
            rebound = again.import_batch(workspace, original['batch_id'])
            assert rebound['counts']['complete'] == 1 and rebound['source_profile'] == profile.to_dict()
            assert rebound['scan']['resumable'] is False
            request = worker.load_request(again.root, rebound['rows'][0]['request_id'])
            assert not any(name in request for name in ('attempt', 'publication_candidate', 'publication_watermark'))
        assert inventory(archive) == archive_bytes
        assert len(again.search_page(workspace, 'Exactneedle', page_budget=20).results) == 2
    finally:
        for owner in (again, restored, app):
            if owner is not None:
                close(owner)


def test_explicit_batch_timeout_is_bounded_by_its_selected_profile_before_work(tmp_path):
    app, workspace, selected, originals, profile = setup(tmp_path, 1)
    try:
        ordinary = app.plan_import_batch_page(workspace, [selected])
        with pytest.raises(ValueError, match='source profile'):
            app.run_import_batch(workspace, ordinary['batch_id'], timeout=601)
        explicit = app.plan_import_batch_page(workspace, [selected], source_profile=profile)
        with pytest.raises(ValueError, match='execution options'):
            app.run_import_batch(workspace, explicit['batch_id'], timeout=7201)
        stopped = app.run_import_batch(workspace, explicit['batch_id'], timeout=601,
                                      cancelled=lambda: True)
        assert stopped['counts']['queued'] == 1 and stopped['source_profile'] == profile.to_dict()
        assert not (app.root / 'import-requests').exists() or not any((app.root / 'import-requests').iterdir())
    finally:
        close(app)


def test_selected_txt_profile_does_not_admit_a_real_pdf_as_text(tmp_path):
    from reportlab.pdfgen.canvas import Canvas
    app, workspace, selected, originals, profile = setup(tmp_path, 1)
    try:
        pdf = selected / 'real.pdf'
        canvas = Canvas(str(pdf), invariant=1)
        canvas.drawString(30, 700, 'A real PDF remains a PDF.')
        canvas.save()
        before = pdf.read_bytes()
        page = app.plan_import_batch_page(workspace, [selected], source_profile=profile)
        rows = {row['file']: row for row in page['rows']}
        assert page['counts']['queued'] == page['counts']['rejected'] == 1
        assert rows['real.pdf']['manifest'] is None and rows['real.pdf']['state'] == 'rejected'
        assert rows['000.txt']['manifest']['mime'] == 'text/plain'
        assert pdf.read_bytes() == before
        assert not (app.root / 'import-requests').exists() or not any((app.root / 'import-requests').iterdir())
    finally:
        close(app)


def test_full_backup_refuses_a_different_profile_on_a_real_completed_batch(tmp_path):
    app, workspace, selected, originals, profile = setup(tmp_path, 1)
    try:
        first = app.plan_import_batch_page(workspace, [selected], source_profile=profile)
        complete = app.run_import_batch(workspace, first['batch_id'], timeout=90)
        assert_published(app, workspace, complete, originals, profile)
        path = journal(app, first)
        before = path.read_bytes()
        request_path = app.root / 'import-requests' / (first['rows'][0]['request_id'] + '.json')
        request_bytes = request_path.read_bytes()
        altered = json.loads(before)
        assert altered['scan']['next_cursor'] is None
        altered['source_profile']['maximum_bytes'] -= 1
        path.write_text(json.dumps(altered, ensure_ascii=False), encoding='utf-8')
        with pytest.raises(ValueError):
            app.backup(tmp_path / 'refused-profile-backup', capacity_profile=LARGE_SOURCE_PROFILE)
        assert not (tmp_path / 'refused-profile-backup').exists()
        assert request_path.read_bytes() == request_bytes
        path.write_bytes(before)
        assert_published(app, workspace, app.import_batch(workspace, first['batch_id']), originals, profile)
    finally:
        close(app)
