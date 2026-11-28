"""Durable corpus coverage and current source authority over real SQLite files."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from unittest.mock import patch
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.catalog.membership import Catalog
from carr_library.catalog.registration import Registration, register_batch
from carr_library.citations.text_attestation import CONFIG
from carr_library.library_backup import create_backup, restore_backup
from carr_library.semantic_cache import EmbeddingCache, model_identity
from carr_library.semantic import APPROVED_MANIFEST
from carr_library.semantic_corpus import CorpusBudget, CorpusIndex
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION, Page, Storage
from tests.search.corpus_fixtures import TEST_BUDGET, make_app, seed


@pytest.fixture
def corpus(tmp_path):
    app, ranker = make_app(tmp_path)
    workspace = app.create_workspace('Corpus')
    return app, ranker, workspace


def index_for(app, workspace, *, budget=TEST_BUDGET):
    return CorpusIndex(app.root, workspace, app.semantic_cache.model, budget=budget)


def build(app, workspace, **options):
    return app.index_semantic(workspace, budget=TEST_BUDGET, **options)


def status(app, workspace, **options):
    return app.semantic_index_status(workspace, budget=TEST_BUDGET, **options)


def search(app, workspace, query='railway', **options):
    return app.search_indexed(workspace, query, budget=TEST_BUDGET, **options)


def test_absent_requires_explicit_build_and_status_is_not_model_inference(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway source.'])
    before = app.database.read_bytes()
    observed = status(app, workspace)
    assert observed.state == 'absent' and not observed.complete and observed.indexed_scope is None
    assert not index_for(app, workspace).path.exists()
    assert ranker.engine.calls == []
    with pytest.raises(ValueError, match='Build or resume'):
        search(app, workspace)
    assert app.database.read_bytes() == before
    assert app._selections == {}


def test_real_batches_reopen_resume_without_reembedding_committed_sources(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway one.', 'Railway two.', 'Railway three.'])
    seen = []
    first = build(app, workspace, batch_windows=1, max_batches=1, progress=seen.append)
    assert first.state == 'building' and first.indexed_sources == first.indexed_windows == 1
    assert first.next_position and len(seen) == 1 and seen[0] == first
    assert first.to_dict()['requested_scope']['collection'] is None
    reopened = LibraryApp(app.root, semantic_ranker=ranker)
    ranker.engine.calls.clear()
    complete = build(reopened, workspace, batch_windows=1)
    assert complete.complete and complete.generation == first.generation
    assert complete.indexed_sources == complete.indexed_windows == 3
    assert sum(map(len, ranker.engine.calls)) == 2
    ranker.engine.calls.clear()
    assert build(reopened, workspace) == complete
    assert ranker.engine.calls == []


def test_cancel_after_committed_batch_survives_reopen(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway first.', 'Railway next.'])
    stop = [False]
    observations = []
    def progress(value):
        observations.append(value)
        stop[0] = True
    with pytest.raises(TimeoutError):
        build(app, workspace, batch_windows=1, cancelled=lambda: stop[0], progress=progress)
    assert len(observations) == 1 and observations[0].indexed_sources == 1
    reopened = LibraryApp(app.root, semantic_ranker=ranker)
    assert status(reopened, workspace).state == 'building'
    ranker.engine.calls.clear()
    assert build(reopened, workspace).complete
    assert sum(map(len, ranker.engine.calls)) == 1


def test_partial_long_page_cursor_is_exact_and_durable(corpus):
    app, ranker, workspace = corpus
    raw = 'Залізниця e\u0301 і\u0308 🇺🇦 ' * 90
    seed(app, workspace, [raw])
    first = build(app, workspace, batch_windows=1, max_batches=1)
    assert first.state == 'building' and first.indexed_sources == 0 and first.indexed_windows == 1
    assert first.next_position[3] is not None and 0 < first.next_position[3] < len(raw)
    complete = build(LibraryApp(app.root, semantic_ranker=ranker), workspace, batch_windows=1)
    assert complete.complete and complete.indexed_sources == 1 and complete.indexed_windows > 1
    hit, = search(app, workspace, 'Залізниця', limit=1)
    assert hit.quote in raw and hit.verified
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote
    index = index_for(app, workspace)
    with index.open() as db:
        spans = [tuple(row) for row in db.execute('SELECT start,end FROM window ORDER BY start')]
    assert spans[0][0] == 0 and spans[-1][1] == len(raw)
    assert all(left[1] == right[0] for left, right in zip(spans, spans[1:]))


def test_whole_scope_finds_relevant_source_after_512_unrelated_pages(corpus):
    app, ranker, workspace = corpus
    raw = '\f'.join(['ordinary botany source'] * 512 + ['Rare railway evidence at the very end.'])
    seed(app, workspace, [raw])
    complete = build(app, workspace, batch_windows=127)
    assert complete.complete and complete.indexed_sources == complete.indexed_windows == 513
    result = search(app, workspace, 'rare', limit=1)
    assert result.scanned_segments == 513 and result.indexed_windows == 513
    assert result.next_cursor is None and result.requested_limit == 1 and len(result) == 1
    assert result[0].quote == 'Rare railway evidence at the very end.'
    assert app.copy(workspace, result[0].ref, result[0].revision, 'quote') == result[0].quote


def test_explicit_top_k_above_one_hundred_preserves_every_action_handle(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway entry ' + str(i) for i in range(129)])
    assert build(app, workspace).complete
    rows = search(app, workspace, limit=129)
    assert len(rows) == len({row.ref for row in rows}) == 129
    assert all(row.verified for row in rows)
    assert [row.edition_id for row in rows] == sorted(row.edition_id for row in rows)
    for row in (rows[0], rows[-1]):
        assert app.copy(workspace, row.ref, row.revision, 'quote') == row.quote
    with pytest.raises(ValueError, match='result budget'):
        search(app, workspace, limit=TEST_BUDGET.max_results + 1)


def test_new_scope_replaces_coverage_but_reuses_exact_authorized_vectors(corpus):
    app, ranker, workspace = corpus
    selected = app.create_collection(workspace, 'Subset')
    seed(app, workspace, ['Railway selected.'], collection=selected)
    seed(app, workspace, ['Railway outside subset.'])
    whole = build(app, workspace)
    assert whole.complete and whole.indexed_sources == 2
    different = status(app, workspace, collection=selected)
    assert different.state == 'stale'
    assert dict(different.indexed_scope)['collection'] is None
    with pytest.raises(ValueError, match='exact selected scope'):
        search(app, workspace, collection=selected)
    ranker.engine.calls.clear()
    subset = build(app, workspace, collection=selected)
    assert subset.complete and subset.indexed_sources == 1 and subset.generation != whole.generation
    assert ranker.engine.calls == []
    assert status(app, workspace).state == 'stale'
    hit, = search(app, workspace, collection=selected)
    assert hit.quote == 'Railway selected.'


def test_foreign_workspace_never_enters_native_bm25_statistics(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway railway short.', 'Railway plus several other terms.'])
    assert build(app, workspace).complete
    index = index_for(app, workspace)
    def lexical_scores():
        with index.open() as db:
            return [tuple(row) for row in db.execute(
                "SELECT rowid,bm25(source_text) FROM source_text WHERE source_text MATCH 'railway' ORDER BY rowid")]
    before = lexical_scores()
    other = app.create_workspace('Foreign')
    seed(app, other, ['Railway foreign ' * 100] * 7)
    assert build(app, other).complete
    assert lexical_scores() == before
    assert all(row.workspace == workspace and 'foreign' not in row.quote for row in search(app, workspace))


@pytest.mark.parametrize('change', ['catalog', 'collection', 'active_revision'])
def test_current_source_change_invalidates_complete_generation(corpus, change):
    app, ranker, workspace = corpus
    collection = app.create_collection(workspace, 'Sources')
    edition, = seed(app, workspace, ['Railway historical source.'], collection=collection)
    before = build(app, workspace, collection=collection)
    if change == 'catalog':
        with app.write(workspace) as db:
            db.execute('UPDATE catalog_work SET title=? WHERE workspace=? AND id=(SELECT work FROM catalog_edition WHERE id=?)',
                       ('Changed catalog title', workspace, edition))
    elif change == 'collection':
        with app.catalog_transaction(workspace) as catalog:
            catalog.remove(collection, edition)
    else:
        with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
            with storage.transaction():
                asset = storage.db.execute('SELECT asset FROM catalog_edition WHERE id=?', (edition,)).fetchone()[0]
                storage.stage_revision(workspace, edition, uuid4().hex, asset, CONFIG,
                                       (Page('Railway historical source.'),))
    assert status(app, workspace, collection=collection).state == 'stale'
    with pytest.raises(ValueError, match='exact selected scope'):
        search(app, workspace, collection=collection)
    current = build(app, workspace, collection=collection)
    assert current.complete and current.generation != before.generation


def test_model_identity_has_separate_coverage_and_vectors(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway model identity.'])
    first = build(app, workspace)
    old_path = index_for(app, workspace).path
    app.semantic_cache = EmbeddingCache(app.root / 'semantic-cache',
        model_identity(APPROVED_MANIFEST, runtime='explicit-test-runtime-change'))
    assert status(app, workspace).state == 'absent'
    ranker.engine.calls.clear()
    second = build(app, workspace)
    assert second.complete and second.generation != first.generation
    assert index_for(app, workspace).path != old_path and old_path.exists()
    assert sum(map(len, ranker.engine.calls)) == 1


@pytest.mark.parametrize('damage', ['vector_bytes', 'vector_delete', 'window_delete', 'lexical_text', 'cursor'])
def test_corrupt_coverage_refuses_query_and_explicit_build_repairs(corpus, damage):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway intact original.'])
    original = build(app, workspace)
    index = index_for(app, workspace)
    with sqlite3.connect(index.path) as db:
        if damage == 'vector_bytes':
            db.execute("UPDATE vector SET value=?", (b'x' * 3072,))
        elif damage == 'vector_delete':
            db.execute('DELETE FROM vector')
        elif damage == 'window_delete':
            db.execute('DELETE FROM window')
        elif damage == 'lexical_text':
            db.execute("UPDATE source_text SET text='tampered lexical content'")
        else:
            raw = json.loads(db.execute('SELECT record FROM manifest').fetchone()[0])
            raw['position'] = None
            payload = json.dumps(raw, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
            db.execute('UPDATE manifest SET record=?,checksum=?',
                       (payload, sha256(payload.encode('ascii')).hexdigest()))
    assert status(app, workspace).state == 'blocked'
    with pytest.raises(ValueError):
        search(app, workspace)
    assert app._selections == {}
    fixed = build(app, workspace)
    assert fixed.complete and fixed.generation != original.generation
    hit, = search(app, workspace)
    assert hit.quote == 'Railway intact original.' and hit.verified


def test_eviction_cache_and_unbound_vectors_do_not_prove_complete_coverage(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway first.', 'Railway second.'])
    first = build(app, workspace, batch_windows=1, max_batches=1)
    index = index_for(app, workspace)
    with index.open() as db:
        assert db.execute('SELECT count(*) FROM vector').fetchone()[0] == 1
    assert not first.complete and first.indexed_sources == 1
    with pytest.raises(ValueError, match='Build or resume'):
        search(app, workspace)
    assert build(app, workspace).complete


@pytest.mark.parametrize('missing', ['no_revision', 'mixed_with_valid'])
def test_missing_selected_source_is_blocked_not_false_eof(corpus, missing):
    app, ranker, workspace = corpus
    raw = 'Railway retained but unextracted.'
    data = raw.encode()
    digest = sha256(data).hexdigest()
    app.assets.retain(data, 'text/plain', digest)
    edition, revision, work = uuid4().hex, uuid4().hex, uuid4().hex
    with closing(Storage(app.database, schema_version=CURRENT_SCHEMA_VERSION)) as storage:
        with storage.transaction():
            register_batch(Catalog(storage.db, workspace), (Registration(work, edition,
                dict(sha256=digest, size=len(data), mime='text/plain'), title='Missing extraction'),))
    if missing == 'mixed_with_valid':
        seed(app, workspace, ['Railway valid selected source.'])
    observed = build(app, workspace)
    assert observed.state == 'blocked' and not observed.complete
    assert observed.scope_editions == (2 if missing == 'mixed_with_valid' else 1)
    assert observed.indexed_sources == (1 if missing == 'mixed_with_valid' else 0)
    with pytest.raises(ValueError):
        search(app, workspace)


def test_overbudget_source_does_not_advance_cursor_or_claim_completion(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway ' * 26_000])
    observed = build(app, workspace)
    assert observed.state == 'blocked' and observed.next_position is None
    assert observed.indexed_sources == observed.indexed_windows == 0
    assert 'budget' in observed.reason


def test_entry_budget_blocks_then_explicit_larger_budget_resumes(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway first.', 'Railway second.'])
    small = replace(TEST_BUDGET, max_entries=1)
    first = app.index_semantic(workspace, budget=small, batch_windows=1)
    assert first.state == 'blocked' and first.indexed_sources == 1 and first.indexed_windows == 1
    ranker.engine.calls.clear()
    final = build(app, workspace, batch_windows=1)
    assert final.complete and final.generation == first.generation
    assert sum(map(len, ranker.engine.calls)) == 1


def test_inference_has_no_library_read_lock_and_changed_scope_cannot_commit(corpus):
    app, ranker, workspace = corpus
    edition, = seed(app, workspace, ['Railway before inference.'])
    original = ranker.engine.embed
    changed = [False]
    def mutate(texts, batch_size):
        if not changed[0]:
            changed[0] = True
            with app.write(workspace) as db:
                db.execute('UPDATE catalog_work SET title=? WHERE workspace=? AND id=(SELECT work FROM catalog_edition WHERE id=?)',
                           ('Changed during actual embedding boundary', workspace, edition))
        yield from original(texts, batch_size)
    with patch.object(ranker.engine, 'embed', side_effect=mutate):
        with pytest.raises(ValueError, match='source scope changed'):
            build(app, workspace)
    assert changed[0]
    record = index_for(app, workspace).manifest()
    assert record['indexed_windows'] == 0 and record['position'] is None and not record['complete']
    assert status(app, workspace).state == 'stale'
    assert build(app, workspace).complete


@pytest.mark.parametrize('damage', ['remove', 'replace'])
def test_current_retained_original_is_verified_again_before_display_and_actions(corpus, damage):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway authentic source.'])
    assert build(app, workspace).complete
    hit, = search(app, workspace)
    source = next(app.assets_dir.iterdir())
    if damage == 'remove':
        source.unlink()
    else:
        source.write_bytes(b'X' * source.stat().st_size)
    previous = dict(app._selections)
    with pytest.raises((ValueError, FileNotFoundError)):
        search(app, workspace)
    assert app._selections == previous
    with pytest.raises((ValueError, FileNotFoundError)):
        app.copy(workspace, hit.ref, hit.revision, 'quote')


def test_cancelled_query_never_replaces_existing_action_handles(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway original.'])
    assert build(app, workspace).complete
    hit, = search(app, workspace)
    before = dict(app._selections)
    stop = [False]
    def report(message):
        stop[0] = True
    with pytest.raises(TimeoutError):
        search(app, workspace, cancelled=lambda: stop[0], on_status=report)
    assert app._selections == before
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote


def test_archive_authorization_precedes_any_index_mutation(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway source.'])
    assert build(app, workspace).complete
    path = index_for(app, workspace).path
    before = path.read_bytes()
    app.archive_workspace(workspace)
    for operation in (lambda: build(app, workspace), lambda: status(app, workspace), lambda: search(app, workspace)):
        with pytest.raises(ValueError, match='archived'):
            operation()
    assert path.read_bytes() == before


def test_backup_excludes_derivative_and_restore_requires_explicit_rebuild(corpus, tmp_path):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway preserved original.'])
    assert build(app, workspace).complete
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    assert not list(backup.rglob('corpus-v1-*.sqlite'))
    restored_root = restore_backup(backup, tmp_path / 'restored', digest)
    restored = LibraryApp(restored_root, semantic_ranker=ranker)
    assert status(restored, workspace).state == 'absent'
    with pytest.raises(ValueError, match='Build or resume'):
        search(restored, workspace)
    ranker.engine.calls.clear()
    assert build(restored, workspace).complete
    assert sum(map(len, ranker.engine.calls)) == 1
    hit, = search(restored, workspace)
    assert restored.copy(workspace, hit.ref, hit.revision, 'quote') == 'Railway preserved original.'


def test_copied_cache_cannot_bind_a_restored_database(corpus, tmp_path):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway restored separately.'])
    old = build(app, workspace)
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    restored_root = restore_backup(backup, tmp_path / 'restored', digest)
    shutil.copytree(app.root / 'semantic-cache', restored_root / 'semantic-cache')
    restored = LibraryApp(restored_root, semantic_ranker=ranker)
    assert status(restored, workspace).state == 'stale'
    with pytest.raises(ValueError):
        search(restored, workspace)
    new = build(restored, workspace)
    assert new.complete and new.generation != old.generation


@pytest.mark.parametrize('replacement', ['table', 'trigger'])
def test_unknown_derivative_schema_is_preserved_and_refused(corpus, replacement):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway unchanged.'])
    assert build(app, workspace).complete
    path = index_for(app, workspace).path
    with sqlite3.connect(path) as db:
        if replacement == 'table':
            db.execute('CREATE TABLE alien(value)')
        else:
            db.execute('CREATE TRIGGER alien AFTER DELETE ON vector BEGIN SELECT 1; END')
    before = path.read_bytes()
    with pytest.raises(ValueError, match='Unrecognized'):
        build(app, workspace)
    assert path.read_bytes() == before


def test_selected_result_character_budget_refuses_partial_publication(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway source one.', 'Railway source two.'])
    assert build(app, workspace).complete
    with pytest.raises(ValueError, match='result-text budget'):
        app.search_indexed(workspace, 'railway', limit=2,
            budget=replace(TEST_BUDGET, max_result_characters=20))
    assert app._selections == {}


def test_empty_authorized_scope_completes_explicitly_without_inference(corpus):
    app, ranker, workspace = corpus
    current = build(app, workspace)
    assert current.complete and current.scope_editions == current.indexed_sources == current.indexed_windows == 0
    assert ranker.engine.calls == []
    assert len(search(app, workspace)) == 0


def test_empty_raw_pages_are_covered_without_invented_vectors(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['\f'])
    observed = build(app, workspace)
    assert observed.complete and observed.indexed_sources == 2 and observed.indexed_windows == 0
    assert ranker.engine.calls == []
    assert len(search(app, workspace)) == 0


def test_old_unbound_vector_pruning_protects_every_native_subbatch(corpus):
    app, ranker, workspace = corpus
    # Actual cache transactions with controlled valid numeric vectors. Low
    # new keys make the old implementation deterministically evict its first
    # native sub-batch while inserting the second one.
    index = index_for(app, workspace, budget=replace(TEST_BUDGET, max_entries=32))
    descriptor = dict(scope=dict(collection=None, title=None, author=None, language=None, edition=None),
        binding='a' * 64, snapshot='b' * 64, scope_editions=0, expected_sources=0, missing_editions=0)
    index.prepare(descriptor)
    old = ['ff' + format(i, '062x') for i in range(32)]
    new = ['00' + format(i, '062x') for i in range(32)]
    vector = (1.0,) + (0.0,) * 383
    assert index.put_many({key: vector for key in old})
    assert index.get_many(new) == {}
    assert index.put_many({key: vector for key in new[:16]})
    assert index.put_many({key: vector for key in new[16:]})
    assert set(index.get_many(new)) == set(new)
    record = index.manifest()
    assert record['indexed_windows'] == 0 and record['position'] is None and not record['complete']


def test_overlarge_coverage_batch_is_refused_before_any_model_work(corpus):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway first.', 'Railway second.'])
    small = replace(TEST_BUDGET, max_entries=1)
    observed = app.index_semantic(workspace, budget=small, batch_windows=2)
    assert observed.state == 'blocked' and observed.indexed_windows == 0 and observed.next_position is None
    assert ranker.engine.calls == []
    assert build(app, workspace, batch_windows=2).complete
    assert sum(map(len, ranker.engine.calls)) == 2


@pytest.mark.parametrize('damage', ['checksum', 'shape', 'missing'])
def test_explicit_build_repairs_recognized_invalid_manifest_only(corpus, damage):
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway exact original.'])
    before = build(app, workspace)
    index = index_for(app, workspace)
    with sqlite3.connect(index.path) as db:
        if damage == 'checksum':
            db.execute("UPDATE manifest SET checksum=?", ('0' * 64,))
        elif damage == 'shape':
            payload = '{"unexpected":true}'
            db.execute('UPDATE manifest SET record=?,checksum=?',
                       (payload, sha256(payload.encode('ascii')).hexdigest()))
        else:
            db.execute('DELETE FROM manifest')
    if damage == 'missing':
        assert status(app, workspace).state == 'absent'
    else:
        with pytest.raises(ValueError):
            status(app, workspace)
    with pytest.raises(ValueError):
        search(app, workspace)
    assert app._selections == {}
    ranker.engine.calls.clear()
    repaired = build(app, workspace)
    assert repaired.complete and repaired.generation != before.generation
    assert repaired.indexed_sources == repaired.indexed_windows == 1
    assert ranker.engine.calls == []
    hit, = search(app, workspace)
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == 'Railway exact original.'


def test_explicit_smaller_entry_budget_trims_only_unbound_residency(corpus):
    app, ranker, workspace = corpus
    descriptor = dict(scope=dict(collection=None, title=None, author=None, language=None, edition=None),
        binding='a' * 64, snapshot='b' * 64, scope_editions=0, expected_sources=0, missing_editions=0)
    index = index_for(app, workspace)
    original = index.prepare(descriptor)
    assert index.put_many({format(number, '064x'): (1.0,) + (0.0,) * 383 for number in range(12)})
    smaller = index_for(app, workspace, budget=replace(TEST_BUDGET, max_entries=4))
    current = smaller.prepare(descriptor)
    with smaller.open() as db:
        assert db.execute('SELECT count(*) FROM vector').fetchone()[0] == 4
    assert current == original and not current['complete'] and current['indexed_windows'] == 0


def test_final_lease_exit_cancellation_cannot_publish_unreturned_action_handles(corpus):
    from contextlib import contextmanager
    from carr_library.operations.broker import ResourceBroker
    from carr_library.search import corpus as service
    app, ranker, workspace = corpus
    seed(app, workspace, ['Railway current exact source.'])
    assert build(app, workspace).complete
    hit, = search(app, workspace)
    previous = dict(app._selections)
    stop = [False]
    original = service._operation

    @contextmanager
    def stop_at_final_exit(*args, **kwargs):
        with original(*args, **kwargs) as admitted:
            yield admitted
            stop[0] = True

    with patch.object(service, '_operation', stop_at_final_exit):
        with pytest.raises(TimeoutError):
            search(app, workspace, cancelled=lambda: stop[0])
    assert stop[0] and app._selections == previous
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote
    with ResourceBroker.for_app(app.root).idle(timeout=0):
        assert app._selections == previous
