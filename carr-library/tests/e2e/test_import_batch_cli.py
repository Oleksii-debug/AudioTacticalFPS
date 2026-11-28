"""Actual isolated import-batch CLI calls bind the selected product and worker."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
from carr_library.application import LibraryApp
from carr_library.ingest.source_profiles import OriginalTextProfile
from carr_library.ingest.worker import load_request


CHILD = r'''
import json, runpy, sys
from pathlib import Path
contract = json.loads(sys.argv[1])
sys.path[:0] = contract['roots']
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
assert Path(carr_library.__file__).resolve() == Path(contract['product'])
assert Path(hasher.__file__).resolve() == Path(contract['hasher'])
if contract.get('close_refusal_workspace') is not None:
    from carr_library import application
    actual_open = application.open_existing_library
    def observed_cli_open(*args, **kwargs):
        owner = actual_open(*args, **kwargs)
        application.open_existing_library = actual_open
        actual_close = owner.close_search
        def refuse_after_genuine_close():
            with owner.read(contract['close_refusal_workspace']) as db:
                assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2
            assert actual_close() is True
            print('ACTUAL_CLI_CLEANUP_DELEGATED_AFTER_TWO_PUBLICATIONS', file=sys.stderr, flush=True)
            return False
        owner.close_search = refuse_after_genuine_close
        return owner
    application.open_existing_library = observed_cli_open
sys.argv = ['carr_library', 'import-batch', *sys.argv[2:]]
runpy.run_module('carr_library', run_name='__main__')
'''


def invoke(root, *arguments, status=0, close_refusal_workspace=None):
    product, extractor = Path(carr_library.__file__).resolve(), Path(hasher.__file__).resolve()
    contract = dict(product=str(product), hasher=str(extractor),
        roots=list(dict.fromkeys((str(product.parent.parent), str(extractor.parents[3])))))
    if close_refusal_workspace is not None:
        contract['close_refusal_workspace'] = close_refusal_workspace
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-X', 'utf8', '-c', CHILD, json.dumps(contract),
         '--data-dir', str(root), *map(str, arguments)],
        capture_output=True, text=True, encoding='utf-8', timeout=60,
        env=environment, cwd=root.parent)
    assert result.returncode == status, (result.stdout, result.stderr)
    assert 'Traceback' not in result.stderr
    return result


@pytest.fixture
def planned(tmp_path):
    app = LibraryApp(tmp_path / 'library Україна')
    workspace = app.create_workspace('Saved CLI group')
    sources = tmp_path / 'originals'
    sources.mkdir()
    original = {
        'one.txt': 'Railway CLI original.\r\n\f\fЗбережений другий розділ.'.encode('utf-8'),
        'two.txt': 'Slovenský pôvodný text.\fExact final source.'.encode('utf-8'),
    }
    for name, raw in original.items():
        (sources / name).write_bytes(raw)
    try:
        yield app, workspace, sources, original
    finally:
        assert app.close_search() is True


def batch(app, workspace, sources, *, atomic=True):
    if atomic:
        return app.plan_import_batch_page(workspace, [sources], file_budget=10,
            source_profile=OriginalTextProfile(1024**2, 256*1024, 8))
    return app.plan_import_batch(workspace, [sources])


def saved_bytes(app, value):
    return (app.root / 'import-batches' / (value['batch_id'] + '.json')).read_bytes()


def no_request_bytes(app):
    directory = app.root / 'import-requests'
    return not directory.exists() or not any(directory.iterdir())


def test_actual_atomic_cli_preserves_source_profile_requests_and_reopened_result(planned):
    app, workspace, sources, original = planned
    saved = batch(app, workspace, sources)
    result = json.loads(invoke(app.root, '--workspace', workspace, '--batch',
        saved['batch_id'], '--atomic-txt-group').stdout)
    assert result['state'] == 'complete' and result['counts']['complete'] == 2
    assert result['source_profile'] == saved['source_profile']
    assert 'atomic_group' not in result
    assert [row['request_id'] for row in result['rows']] == [
        row['request_id'] for row in saved['rows']]
    assert all(row['result']['isolated'] and row['result']['state'] == 'complete'
               for row in result['rows'])
    for row in result['rows']:
        request = load_request(app.root, row['request_id'])
        assert request['source_profile'] == saved['source_profile']
        assert request['publication_candidate']['attempt'] == request['attempt']
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2
    hit, = app.search(workspace, 'Railway CLI original')
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == 'Railway CLI original'
    for name, raw in original.items():
        assert (sources / name).read_bytes() == raw
        (sources / name).unlink()
    reopened = json.loads(invoke(app.root, '--workspace', workspace, '--batch',
        saved['batch_id'], '--atomic-txt-group').stdout)
    assert reopened['state'] == 'complete'
    assert [row['result']['id'] for row in reopened['rows']] == [
        row['result']['id'] for row in result['rows']]
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2


def test_unchecked_cli_keeps_actual_ordinary_saved_batch_semantics(planned):
    app, workspace, sources, original = planned
    saved = batch(app, workspace, sources, atomic=False)
    assert saved['version'] == 1
    result = json.loads(invoke(app.root, '--workspace', workspace, '--batch', saved['batch_id']).stdout)
    assert result['state'] == 'complete' and result['counts']['complete'] == 2
    assert result['version'] == 1 and 'source_profile' not in result
    assert all((sources / name).read_bytes() == raw for name, raw in original.items())


def test_explicit_group_refuses_ordinary_plan_without_converting_or_starting_it(planned):
    app, workspace, sources, _ = planned
    saved = batch(app, workspace, sources, atomic=False)
    before = saved_bytes(app, saved)
    result = json.loads(invoke(app.root, '--workspace', workspace, '--batch',
        saved['batch_id'], '--atomic-txt-group', status=2).stdout)
    assert result['state'] == 'failed' and 'original-text batch' in result['message']
    assert saved_bytes(app, saved) == before and no_request_bytes(app)
    assert app.browse(workspace) == ()


def test_changed_original_fails_group_then_explicit_real_retry_keeps_same_requests(planned):
    app, workspace, sources, original = planned
    saved = batch(app, workspace, sources)
    (sources / 'two.txt').write_bytes(b'Changed after the saved plan.')
    failed = json.loads(invoke(app.root, '--workspace', workspace, '--batch',
        saved['batch_id'], '--atomic-txt-group', status=2).stdout)
    assert failed['counts']['complete'] == 0
    assert app.browse(workspace) == ()
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 0
    (sources / 'two.txt').write_bytes(original['two.txt'])
    retried = json.loads(invoke(app.root, '--workspace', workspace, '--batch',
        saved['batch_id'], '--atomic-txt-group', '--retry-failed').stdout)
    assert retried['counts']['complete'] == 2
    assert [row['request_id'] for row in retried['rows']] == [
        row['request_id'] for row in saved['rows']]
    assert retried['source_profile'] == saved['source_profile']


def test_cli_refuses_saved_batch_in_another_current_workspace(planned):
    app, workspace, sources, _ = planned
    other = app.create_workspace('Other current library')
    saved = batch(app, workspace, sources)
    before = saved_bytes(app, saved)
    result = json.loads(invoke(app.root, '--workspace', other, '--batch',
        saved['batch_id'], '--atomic-txt-group', status=2).stdout)
    assert result['state'] == 'failed' and 'another library' in result['message']
    assert saved_bytes(app, saved) == before and no_request_bytes(app)


@pytest.mark.parametrize('arguments', [
    ('--workspace', 'selected', '--batch', '../outside'),
    ('--workspace', ' ', '--batch', 'a'*32),
    ('--workspace', 'selected', '--batch', 'a'*32, '--timeout', 'nan'),
    ('--workspace', 'selected', '--batch', 'a'*32, '--timeout', 'inf'),
    ('--workspace', 'selected', '--batch', 'a'*32, '--timeout', '0'),
    ('--workspace', 'selected', '--batch', 'a'*32, '--timeout', '7201'),
    ('--workspace', 'selected', '--batch', 'a'*32, '--atomic-txt-group', '--timeout', '601'),
    ('--workspace', 'selected', '--batch', 'a'*32, '--atomic'),
], ids=['unsafe-id', 'empty-scope', 'nan', 'infinity', 'zero', 'over-bound',
        'group-over-bound', 'abbreviated-mode'])
def test_invalid_cli_selection_creates_no_library_or_source_work(tmp_path, arguments):
    root = tmp_path / 'must remain absent'
    invoke(root, *arguments, status=2)
    assert not root.exists()


def test_cli_refuses_success_until_actual_library_owner_closes(planned):
    app, workspace, sources, original = planned
    saved = batch(app, workspace, sources)
    result = invoke(app.root, '--workspace', workspace, '--batch',
        saved['batch_id'], '--atomic-txt-group', status=2,
        close_refusal_workspace=workspace)
    assert json.loads(result.stdout) == {
        'state': 'failed', 'message': 'The current library search owner did not close.'}
    assert 'ACTUAL_CLI_CLEANUP_DELEGATED_AFTER_TWO_PUBLICATIONS' in result.stderr
    current = app.import_batch(workspace, saved['batch_id'])
    assert current['state'] == 'complete' and current['counts']['complete'] == 2
    assert [row['request_id'] for row in current['rows']] == [
        row['request_id'] for row in saved['rows']]
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 2
    hit, = app.search(workspace, 'Railway CLI original')
    assert app.copy(workspace, hit.ref, hit.revision, 'quote') == 'Railway CLI original'
    assert all((sources / name).read_bytes() == raw for name, raw in original.items())
