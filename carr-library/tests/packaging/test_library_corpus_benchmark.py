"""Exercise the capacity harness with real SQLite, retained files and owned workers."""
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from carr_library.application import LibraryApp


def harness():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'benchmark_library_corpus.py'
    spec = importlib.util.spec_from_file_location('carr_capacity_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def corpus(tmp_path, books=61, segments=3):
    module = harness()
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Actual capacity sample')
    collection = app.create_collection(workspace, 'Exact corpus')
    evidence = module.seed_corpus(app, workspace, collection, books, segments, module.Deadline(120))
    return module, app, workspace, collection, evidence


def test_fixture_creates_distinct_retained_books_and_exact_source_segments(tmp_path):
    module, app, workspace, collection, evidence = corpus(tmp_path, books=40, segments=5)
    assert evidence['books'] == evidence['distinct_originals'] == 40
    assert evidence['source_segments'] == 200 and evidence['source_bytes'] > 0
    with app.read(workspace) as db:
        rows = db.execute('SELECT id,asset FROM catalog_edition WHERE workspace=? ORDER BY id',
                          (workspace,)).fetchall()
    for index, row in enumerate(rows):
        assert row['id'] == module.book_ids(index)[1]
        retained = app.assets.resolve(row['asset'])
        assert retained.read_bytes() == module.book_text(index, 5).encode('utf-8')
    assert module.measure_catalog(app, workspace, 40, module.Deadline(60))['books'] == 40


def test_real_corpus_search_reopens_cursor_reaches_tail_and_keeps_exact_source_views(tmp_path):
    module, app, workspace, collection, evidence = corpus(tmp_path)
    reopened, search = module.measure_search(app, workspace, collection, 61,
        page_size=7, deadline=module.Deadline(120))
    assert reopened is not app and reopened.root == app.root
    assert search['exact_hits'] == 61 and search['result_pages'] >= 9
    assert search['reopen_with_saved_cursor']['observations'] == 1
    views = module.measure_sources(reopened, workspace, 61, 3, 3, module.Deadline(60))
    assert views['sampled_books'] == 3
    cancellation = module.measure_cancellation(reopened, workspace, collection, module.Deadline(60))
    assert cancellation['status'] == 'PASS' and cancellation['exact_cursor_retry']


def test_isolated_installed_small_corpus_executes_owned_worker_recovery_and_records_limits(tmp_path):
    module = harness()
    output = tmp_path / 'measurement'
    command = [sys.executable, '-I', '-B', str(Path(module.__file__)),
        '--installed', '--complete-backup', '--output-dir', str(output), '--books', '16',
        '--segments-per-book', '3', '--samples', '3', '--page-size', '5',
        '--timeout', '180', '--source-commit', '0' * 40]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=210)
    assert result.returncode == 0, result.stdout[-5000:] + result.stderr[-5000:]
    report = json.loads((output / 'library-corpus.json').read_text(encoding='utf-8'))
    assert report['status'] == 'PASS'
    assert report['fixture']['books'] == 16 and report['fixture']['source_segments'] == 48
    assert report['search']['exact_hits'] == 16 and report['worker_recovery']['same_job']
    assert report['worker_recovery']['external_original_removed']
    assert report['startup']['latency']['observations'] == 3
    backup = report['complete_library_backup']
    assert backup['status'] == 'PASS' and backup['original_fixture_library_removed']
    assert backup['all_manifest_files_verified'] and backup['catalog']['editions'] > 16
    assert backup['fresh_restored_startup']['latency']['observations'] == 3
    assert not (output / 'library').exists() and (output / 'restored-library').is_dir()
    assert report['claims']['semantic_inference'] == 'NOT_RUN'
    assert report['parent_process_peak_rss_bytes'] > 0
    assert report['phase_sampled_peak_private_file_bytes'] > 0
    before = (output / 'library-corpus.json').read_bytes()
    again = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert again.returncode != 0 and (output / 'library-corpus.json').read_bytes() == before


def test_measurement_percentiles_keep_observation_count_and_actual_tail():
    result = harness().distribution(list(range(1, 101)))
    assert result['observations'] == 100 and result['p50_seconds'] == 50
    assert result['p95_seconds'] == 95 and result['maximum_seconds'] == 100
    for invalid in ([], [float('nan')], [-1], [True]):
        with pytest.raises(ValueError):
            harness().distribution(invalid)


def test_complete_corpus_backup_reopens_every_catalog_and_exact_retained_tail(tmp_path):
    module, app, workspace, collection, _ = corpus(tmp_path, books=31, segments=4)
    other = app.create_workspace('Other restored library')
    app.add_text(other, 'Other actual source', 'Independent retained text.')
    result = module.measure_complete_backup(app, workspace, 31, 4, 3, tmp_path, module.Deadline(180))
    assert result['status'] == 'PASS' and result['catalog']['editions'] == 32
    assert result['all_manifest_files_verified'] and not app.root.exists()
    assert result['source_open']['sampled_books'] == 3


@pytest.mark.parametrize('books, segments, admitted', (
    (50_000, 20, True), (50_000, 40, True), (50_000, 41, False),
    (50_001, 40, False), (True, 40, False), (50_000, False, False),
    (1, 1001, False), (0, 40, False)))
def test_declared_capacity_boundary_preserves_real_writer_and_original_early_cancellation(
        tmp_path, books, segments, admitted):
    from carr_library.ingest.writer_guard import exclusive_writer

    module = harness()
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Finite profile admission')
    collection = app.create_collection(workspace, 'No partially constructed corpus')
    original = InterruptedError('Original cancellation before the first retained book')

    class StopBeforeFirstBatch:
        calls = 0

        def check(self):
            self.calls += 1
            raise original

    deadline = StopBeforeFirstBatch()
    assets_before = {path.relative_to(app.root).as_posix(): path.read_bytes()
                     for path in app.assets.root.rglob('*') if path.is_file()}
    if admitted:
        with pytest.raises(InterruptedError) as caught:
            module.seed_corpus(app, workspace, collection, books, segments, deadline)
        assert caught.value is original and deadline.calls == 1
    else:
        with pytest.raises(ValueError, match='Choose'):
            module.seed_corpus(app, workspace, collection, books, segments, deadline)
        assert deadline.calls == 0
    with exclusive_writer(app.root, timeout=1), app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM catalog_edition WHERE workspace=?',
                          (workspace,)).fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM active_page WHERE workspace=?',
                          (workspace,)).fetchone()[0] == 0
    assert {path.relative_to(app.root).as_posix(): path.read_bytes()
            for path in app.assets.root.rglob('*') if path.is_file()} == assets_before


def test_actual_forty_segment_corpus_reaches_every_hit_and_restores_complete_library(tmp_path):
    module, app, workspace, collection, evidence = corpus(tmp_path, books=51, segments=40)
    app.create_workspace('Independent empty library')
    assert evidence['books'] == evidence['distinct_originals'] == 51
    assert evidence['source_segments'] == 2040
    reopened, search = module.measure_search(app, workspace, collection, 51,
        page_size=25, deadline=module.Deadline(120))
    assert reopened is not app and reopened.root == app.root
    assert search['exact_hits'] == 51 and search['result_pages'] >= 3
    assert search['latency']['observations'] == search['result_pages']
    assert search['reopen_with_saved_cursor']['observations'] == 1
    source = module.measure_sources(reopened, workspace, 51, 40, 3, module.Deadline(60))
    assert source['sampled_books'] == 3
    restored = module.measure_complete_backup(reopened, workspace, 51, 40, 3,
                                              tmp_path, module.Deadline(180))
    assert restored['status'] == 'PASS' and restored['catalog']['editions'] == 51
    assert restored['all_manifest_files_verified'] and restored['original_fixture_library_removed']
    assert restored['source_open']['sampled_books'] == 3
    assert restored['fresh_restored_startup']['latency']['observations'] == 3
    assert not app.root.exists() and (tmp_path / 'restored-library').is_dir()


def test_cli_over_limit_refuses_before_creating_a_measurement_directory(tmp_path):
    module = harness()
    output = tmp_path / 'never-created'
    command = [sys.executable, '-I', '-B', str(Path(module.__file__)), '--installed',
        '--output-dir', str(output), '--books', '50000', '--segments-per-book', '41',
        '--samples', '3', '--timeout', '180', '--source-commit', '0' * 40]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert result.returncode != 0 and 'bounded corpus' in result.stderr
    assert not output.exists()
