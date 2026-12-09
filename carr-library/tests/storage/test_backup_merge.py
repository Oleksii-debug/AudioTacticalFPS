"""Real complete backups, SQLite catalogs, immutable sources and merge history."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library import backup_merge as merge
from carr_library import backup_merge_history as history
from carr_library.library_backup import create_backup, restore_backup, verify_backup, INCOMPLETE
from .test_backup_unified_audio import combined
from .test_res12_real_complete_graph import graph


def tree_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}


@pytest.fixture
def forks(tmp_path):
    app = LibraryApp(tmp_path / 'original-library')
    workspace = app.create_workspace('Immutable source Ω')
    app.add_text(workspace, 'Original source', 'Exact source quotation. Точний текст.')
    topic = app.create_topic(workspace, 'Research')
    hit, = app.search(workspace, 'Exact')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Original note')
    base = tmp_path / 'base-backup'
    checksum = create_backup(app, base)
    apps, folders, checksums = [], [], []
    for side in ('first', 'second'):
        branch = LibraryApp(restore_backup(base, tmp_path / (side + '-library'), checksum))
        with branch.write(workspace) as db:
            db.execute('UPDATE research_evidence SET note=? WHERE id=?', (side + ' note Ω', evidence))
        branch.create_topic(workspace, side + ' independent topic')
        folder = tmp_path / (side + '-backup')
        apps.append(branch)
        folders.append(folder)
        checksums.append(create_backup(branch, folder))
    return {'original': app, 'apps': apps, 'folders': folders, 'checksums': checksums,
            'workspace': workspace, 'topic': topic, 'evidence': evidence, 'destination': tmp_path / 'merged Ω'}


def args(value):
    return (value['folders'][0], value['checksums'][0], value['folders'][1],
            value['checksums'][1], value['destination'])


def preview(value):
    return merge.preview_merge(*args(value))


def apply(value, review, side='second', **options):
    return merge.merge_backups(*args(value), review_sha256=review['review_sha256'],
        decisions={row['id']: side for row in review['conflicts']}, **options)


@pytest.mark.parametrize('side', ['first', 'second'])
def test_real_review_and_merge_retains_both_topics_exact_source_and_losing_note(forks, side):
    before = [tree_bytes(path) for path in forks['folders']]
    original = tree_bytes(forks['original'].root)
    review = preview(forks)
    assert not forks['destination'].exists()
    assert review['blockers'] == []
    assert [row['label'].split(':')[0] for row in review['conflicts']] == ['research_evidence']
    assert review['conflicts'][0]['first_preview'] == {'note': 'first note Ω'}
    assert review['review_sha256'] == preview(forks)['review_sha256']
    receipt = apply(forks, review, side)
    result = LibraryApp(forks['destination'])
    assert result.evidence(forks['workspace'], forks['topic'])[0].note == side + ' note Ω'
    assert len(result.topics(forks['workspace'])) == 3
    anchor = forks['original'].evidence(forks['workspace'], forks['topic'])[0].anchor
    assert result.evidence(forks['workspace'], forks['topic'])[0].anchor == anchor
    hit, = result.search(forks['workspace'], 'Exact')
    original_hit, = forks['original'].search(forks['workspace'], 'Exact')
    # Search selection refs are deliberately fresh per application session.
    assert (hit.revision, hit.quote, hit.citation) == (original_hit.revision, original_hit.quote, original_hit.citation)
    assert receipt['verified'] and not receipt['credentials_copied'] and not receipt['execution_resumed']
    archived = result.root / history.DIRECTORY / receipt['history_sha256']
    manifest = json.loads((archived / 'manifest.json').read_bytes())
    lost, = [row for row in manifest['entries'] if row['kind'] == 'catalog']
    record = json.loads((archived / 'files' / lost['sha256']).read_bytes())
    assert record['record']['note'] == ('second' if side == 'first' else 'first') + ' note Ω'
    assert manifest['inputs'] == forks['checksums']
    assert manifest['review_sha256'] == review['review_sha256']
    assert [tree_bytes(path) for path in forks['folders']] == before
    assert tree_bytes(forks['original'].root) == original


@pytest.mark.parametrize('failure', ['missing', 'extra', 'wrong-choice', 'wrong-review', 'changed-destination'])
def test_unresolved_or_changed_review_never_creates_destination(forks, failure):
    review = preview(forks)
    decisions = {row['id']: 'first' for row in review['conflicts']}
    checksum = review['review_sha256']
    if failure == 'missing': decisions.clear()
    elif failure == 'extra': decisions['0' * 64] = 'first'
    elif failure == 'wrong-choice': decisions[next(iter(decisions))] = 'newer'
    elif failure == 'wrong-review': checksum = '0' * 64
    else: forks['destination'] = forks['destination'].with_name('other-destination')
    before = [tree_bytes(path) for path in forks['folders']]
    with pytest.raises(ValueError):
        merge.merge_backups(*args(forks), review_sha256=checksum, decisions=decisions)
    assert not forks['destination'].exists()
    assert [tree_bytes(path) for path in forks['folders']] == before
    assert not list(forks['destination'].parent.glob('.carr-merge-*'))


@pytest.mark.parametrize('part', ['manifest.json', 'library.sqlite', 'original'])
def test_changed_source_after_review_is_refused_before_publication(forks, part):
    review = preview(forks)
    target = (next((forks['folders'][1] / 'originals').iterdir()) if part == 'original'
              else forks['folders'][1] / part)
    target.write_bytes(target.read_bytes() + b'changed')
    with pytest.raises(ValueError):
        apply(forks, review)
    assert not forks['destination'].exists()
    assert not list(forks['destination'].parent.glob('.carr-merge-*'))


def test_independent_libraries_with_page_one_merge_without_changing_citations(tmp_path):
    values, sources = [], []
    for side in ('first', 'second'):
        app = LibraryApp(tmp_path / side)
        workspace = app.create_workspace(side)
        app.add_text(workspace, side, side + ' immutable content')
        topic = app.create_topic(workspace, side + ' notes')
        hit, = app.search(workspace, 'immutable')
        app.save_hit(workspace, topic, hit.ref, hit.revision, side + ' evidence')
        sources.append((workspace, topic, app.evidence(workspace, topic)[0].anchor))
        with app.read(workspace) as db:
            assert db.execute('SELECT id FROM page').fetchone()[0] == 1
        folder = tmp_path / (side + '-backup')
        values.extend((folder, create_backup(app, folder)))
    destination = tmp_path / 'merged'
    review = merge.preview_merge(*values, destination)
    assert review['conflicts'] == review['blockers'] == []
    receipt = merge.merge_backups(*values, destination, review_sha256=review['review_sha256'], decisions={})
    assert receipt['verified']
    result = LibraryApp(destination)
    for workspace, topic, anchor in sources:
        assert result.evidence(workspace, topic)[0].anchor == anchor
        hit, = result.search(workspace, 'immutable')
        assert hit.revision == anchor.identity.revision
    with result.read() as db:
        assert [row[0] for row in db.execute('SELECT id FROM page ORDER BY id')] == [1, 2]
        assert db.execute('SELECT count(*) FROM indexed').fetchone()[0] == 2


def test_same_edition_with_different_originals_is_an_immutable_blocker(tmp_path, monkeypatch):
    import carr_library.application as application
    values = []
    for side in ('first', 'second'):
        app = LibraryApp(tmp_path / side)
        with monkeypatch.context() as change:
            change.setattr(application, 'uuid4', lambda: SimpleNamespace(hex='a' * 32))
            workspace = app.create_workspace('Shared identity')
        app.add_text(workspace, side, side + ' distinct immutable original',
                     work_id='b' * 32, edition_id='c' * 32)
        folder = tmp_path / (side + '-backup')
        values.extend((folder, create_backup(app, folder)))
    destination = tmp_path / 'merged'
    before = [tree_bytes(values[0]), tree_bytes(values[2])]
    review = merge.preview_merge(*values, destination)
    assert any(row['label'].startswith('catalog_edition:') and 'asset' in row['reason']
               for row in review['blockers'])
    with pytest.raises(ValueError, match='immutable'):
        merge.merge_backups(*values, destination, review_sha256=review['review_sha256'],
                           decisions={row['id']: 'first' for row in review['conflicts']})
    assert not destination.exists()
    assert [tree_bytes(values[0]), tree_bytes(values[2])] == before


def test_released_v5_input_upgrades_only_private_copy(forks):
    from .backup_compat_fixture import academic_v5_snapshot
    source = forks['folders'][0]
    manifest = json.loads((source / 'manifest.json').read_bytes())
    academic_v5_snapshot(source, manifest)
    raw = history.canonical(manifest)
    (source / 'manifest.json').write_bytes(raw)
    forks['checksums'][0] = sha256(raw).hexdigest()
    assert verify_backup(source, forks['checksums'][0])['schema_version'] == 5
    before = tree_bytes(source)
    receipt = apply(forks, preview(forks))
    assert receipt['verified'] and tree_bytes(source) == before
    with closing(sqlite3.connect(forks['destination'] / 'library.sqlite')) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 6


def test_actual_partial_import_journal_and_source_resume_after_explicit_new_action(tmp_path):
    from .test_pending_backup import _partial
    from carr_library.ingest.worker import load_request
    app = LibraryApp(tmp_path / 'partial-app')
    workspace, source, request, partial = _partial(app, tmp_path)
    first = tmp_path / 'partial-backup'; checksum = create_backup(app, first)
    second = tmp_path / 'partial-copy'
    copied = LibraryApp(restore_backup(first, tmp_path / 'partial-copy-app', checksum))
    second_sha = create_backup(copied, second)
    destination = tmp_path / 'merged-partial'
    review = merge.preview_merge(first, checksum, second, second_sha, destination)
    assert review['conflicts'] == review['blockers'] == []
    merge.merge_backups(first, checksum, second, second_sha, destination,
                        review_sha256=review['review_sha256'], decisions={})
    source.unlink()
    result = LibraryApp(destination)
    retained = load_request(destination, request['request_id'])
    assert retained['state'] == 'cancelled' and 'attempt' not in retained
    with closing(sqlite3.connect(destination / 'imports.sqlite')) as db:
        assert db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == partial['completed'] == 1
    completed = result._import_file(workspace, Path(retained['source']), **retained['metadata'],
        _request_id=retained['request_id'], _resume_job=retained['job'],
        _expected_manifest=retained['expected_manifest'])
    assert completed['state'] == 'complete' and completed['id'] == partial['id']
    assert len(result.search(workspace, 'Original')) == 3


def test_interrupted_final_publication_retains_unopenable_marker(forks, monkeypatch):
    review = preview(forks)
    before = [tree_bytes(path) for path in forks['folders']]
    original = merge.backup._publish_verified_payload
    def fail(source, target, entry, cancelled, **options):
        if Path(target).parent == forks['destination'] / 'originals':
            raise OSError(28, 'Synthetic final publication disk full')
        return original(source, target, entry, cancelled, **options)
    monkeypatch.setattr(merge.backup, '_publish_verified_payload', fail)
    with pytest.raises(OSError, match='disk full'):
        apply(forks, review)
    assert (forks['destination'] / INCOMPLETE).is_file()
    with pytest.raises(ValueError, match='incomplete'):
        LibraryApp(forks['destination'])
    assert [tree_bytes(path) for path in forks['folders']] == before
    assert not list(forks['destination'].parent.glob('.carr-merge-*'))


def test_history_survives_rebackup_and_rejects_resigned_outer_tamper(forks, tmp_path):
    receipt = apply(forks, preview(forks))
    app = LibraryApp(forks['destination'])
    folder = tmp_path / 'merged-backup'
    checksum = create_backup(app, folder)
    restored = restore_backup(folder, tmp_path / 'merged-restored', checksum)
    assert tree_bytes(restored / history.DIRECTORY) == tree_bytes(app.root / history.DIRECTORY)
    manifest = json.loads((folder / 'manifest.json').read_bytes())
    row = next(row for row in manifest['sidecars'] if row['path'].startswith(history.DIRECTORY)
               and '/files/' in row['path'])
    path = folder / 'sidecars' / row['path']
    raw = bytearray(path.read_bytes()); raw[-1] ^= 1; path.write_bytes(raw)
    row['sha256'] = sha256(raw).hexdigest()
    (folder / 'manifest.json').write_bytes(history.canonical(manifest))
    forged = sha256((folder / 'manifest.json').read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='checksum'):
        verify_backup(folder, forged)
    assert receipt['history_sha256'] in {path.name for path in (app.root / history.DIRECTORY).iterdir()}


def test_two_real_planned_import_batches_merge_with_retained_sources_and_no_resume(forks, tmp_path):
    for side, app in enumerate(forks['apps']):
        source = tmp_path / ('queued-' + str(side) + '.txt')
        source.write_text('Distinct queued original ' + str(side), encoding='utf-8')
        app.plan_import_batch(forks['workspace'], [source])
        folder = tmp_path / ('queued-backup-' + str(side))
        forks['folders'][side] = folder
        forks['checksums'][side] = create_backup(app, folder)
        source.unlink()
    review = preview(forks)
    assert not review['blockers']
    assert review['review_sha256'] == preview(forks)['review_sha256']
    receipt = apply(forks, review)
    batches = list((forks['destination'] / 'import-batches').glob('*.json'))
    assert len(batches) == 2
    for path in batches:
        value = json.loads(path.read_bytes())
        assert value['data_dir'] == str(forks['destination'])
        assert value['rows'][0]['state'] == 'queued'
        assert Path(value['rows'][0]['source']).is_relative_to(forks['destination'] / 'originals')
        assert Path(value['rows'][0]['source']).is_file()
    assert not receipt['execution_resumed']
    with closing(sqlite3.connect(forks['destination'] / 'imports.sqlite')) as db:
        # The original published quotation already has its completed import.
        # Merger construction never starts either newly queued source.
        assert db.execute('SELECT count(*) FROM job WHERE state<>\'complete\'').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM job').fetchone()[0] == 1


def test_cancel_and_disk_full_leave_inputs_and_no_openable_output(forks, monkeypatch):
    review = preview(forks)
    before = [tree_bytes(path) for path in forks['folders']]
    with pytest.raises(InterruptedError):
        apply(forks, review, cancelled=lambda: True)
    assert not forks['destination'].exists()
    def full(*args, **kwargs):
        raise OSError(28, 'Synthetic no space during private assembly')
    monkeypatch.setattr(merge, 'copy_checked', full)
    with pytest.raises(OSError, match='space'):
        apply(forks, review)
    assert not forks['destination'].exists()
    assert [tree_bytes(path) for path in forks['folders']] == before
    assert not list(forks['destination'].parent.glob('.carr-merge-*'))


def test_existing_destination_is_unchanged(forks):
    forks['destination'].mkdir()
    keep = forks['destination'] / 'keep.txt'; keep.write_bytes(b'Keep exactly')
    with pytest.raises(FileExistsError):
        preview(forks)
    assert keep.read_bytes() == b'Keep exactly'


def test_every_existing_typed_complete_graph_survives_one_real_merge(combined, tmp_path):
    """Use actual passive producers; no inference or process-execution claim."""
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.assistant.translation import TranslationService, language_approval
    from carr_library.assistant.translation_structure import capture_library
    from carr_library.audio import media_backup
    from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT
    from tests.assistant.test_translation import Vault, Transport, SECRET
    from tests.assistant.test_translation_structure import submit
    from tests.audio.test_res12_media_graph import fixture as media_fixture
    from tests.audio.voice_profile_fixtures import prepared as voice_prepared, bound
    from .test_transcription_backup import prepared as asr_prepared, artifacts

    app, _, page, _, _, _ = combined
    voice, _, saved = voice_prepared(tmp_path)
    bound(voice, saved)
    _, asr_job, definition, _, models = asr_prepared(tmp_path)
    artifacts(asr_job, definition, models, complete=True, run_scoped=True)
    media_source = tmp_path / 'media-fixture'
    media_fixture(media_source, committed=2, acknowledged=1, status='running')
    shutil.move(str(media_source / media_backup.DIRECTORY), str(app.root / media_backup.DIRECTORY))
    source_text = tmp_path / 'Queued source.txt'; source_text.write_bytes(b'Queued original snapshot.')
    app.plan_import_batch(page.location.workspace, [source_text])
    assistant = AssistantService(app)
    output = tmp_path / 'approved-output'; output.mkdir()
    identity = assistant.submit(Plan(Scope(page.location.workspace, output_root=output),
                                     (Step('library.search', {'query': 'Exact'}),)))
    assert assistant.run(identity).status == 'complete'
    vault, transport = Vault(), Transport()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    selected = profiles.save(ProviderProfile('synthetic-google', 'Synthetic local fixture',
        'google-translation-v2', GOOGLE_TRANSLATION_ENDPOINT, 'nmt', ('translation',)), secret=SECRET)
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), vault=vault, transport=transport)
    translation = TranslationService(app.root, gateway=gateway, profiles=profiles)
    translation.refresh_languages(selected, approval=language_approval(selected))
    document = capture_library(app, [{'workspace': page.location.workspace, 'edition': page.location.edition,
                                      'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    completed = submit(translation, selected, document)
    assert translation.resume(completed)['status'] == 'complete'
    queued = submit(translation, selected, document)
    source = tmp_path / 'complete-graph-backup'
    checksum = create_backup(app, source)
    source_text.unlink()
    destination = tmp_path / 'complete-graph-merged'
    before = tree_bytes(source)
    review = merge.preview_merge(source, checksum, source, checksum, destination)
    assert review['conflicts'] == review['blockers'] == []
    receipt = merge.merge_backups(source, checksum, source, checksum, destination,
        review_sha256=review['review_sha256'], decisions={})
    assert receipt['verified']
    destination_graph, source_graph = graph(destination / 'library.sqlite'), graph(source / 'library.sqlite')
    # The local search rowid may change. Every persisted source key stays exact.
    for value in (destination_graph, source_graph):
        value['page'] = sorted(row[1:] for row in value['page'])
    assert destination_graph == source_graph
    manifest = json.loads((source / 'manifest.json').read_bytes())
    assert len(manifest['sidecars']) > 25
    for row in manifest['sidecars']:
        assert sha256((destination / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    restored_assistant = AssistantService(LibraryApp(destination))
    with pytest.raises(PermissionError, match='review and submit'):
        restored_assistant.resume(identity)
    moved = TranslationService(destination)
    assert moved.export(completed, tmp_path / 'offline-translated-export')['status'] == 'complete'
    with pytest.raises(PermissionError, match='moved/restored'):
        moved.resume(queued)
    assert tree_bytes(source) == before
    assert not (destination / INCOMPLETE).exists()
