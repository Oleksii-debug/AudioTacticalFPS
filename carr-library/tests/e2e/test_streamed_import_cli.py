"""Real isolated CLI invocations use the currently imported product only."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
from carr_library.application import LibraryApp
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
sys.argv = ['carr_library', 'import-text', *sys.argv[2:]]
runpy.run_module('carr_library', run_name='__main__')
'''


def invoke(root, *arguments, status=0):
    product, extractor = Path(carr_library.__file__).resolve(), Path(hasher.__file__).resolve()
    contract = dict(product=str(product), hasher=str(extractor),
                    roots=list(dict.fromkeys((str(product.parent.parent), str(extractor.parents[3])))))
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', CHILD, json.dumps(contract),
        '--data-dir', str(root), *map(str, arguments)], capture_output=True, text=True, encoding='utf-8',
        timeout=45, env=environment, cwd=root.parent)
    assert result.returncode == status, (result.stdout, result.stderr)
    assert 'Traceback' not in result.stderr
    return result


def test_cli_import_and_reopened_resume_keep_profile_and_original(tmp_path):
    app = LibraryApp(tmp_path / 'library Україна')
    workspace = app.create_workspace('CLI source')
    source = tmp_path / 'Свідчення.txt'
    source.write_bytes('railway exact source\r\n\fДругий фрагмент'.encode())
    run = invoke(app.root, '--workspace', workspace, '--file', source,
                 '--max-mib', 70, '--title', 'Original CLI source')
    result = json.loads(run.stdout)
    assert json.loads(run.stderr.splitlines()[0]) == dict(state='prepared', request_id=result['request_id'])
    assert result['state'] == 'complete' and result['isolated'] and result['verified']
    request = load_request(app.root, result['request_id'])
    assert request['source_profile']['maximum_bytes'] == 70 * 1024**2
    source.unlink()
    resumed = invoke(app.root, '--workspace', workspace, '--resume-request', result['request_id'])
    repeated = json.loads(resumed.stdout)
    assert json.loads(resumed.stderr.splitlines()[0]) == dict(state='prepared', request_id=result['request_id'])
    assert repeated['id'] == result['id'] and repeated['state'] == 'complete'
    assert app.search(workspace, 'railway exact source')[0].verified


@pytest.mark.parametrize('arguments', [
    ('--file', 'large.txt', '--max-mib', '129'),
    ('--file', 'large.txt', '--max-mib', '0'),
    ('--file', 'large.pdf'),
    ('--file', 'large.txt', '--timeout', 'nan'),
    ('--resume-request', 'a' * 32, '--max-mib', '96'),
    ('--resume-request', '../arbitrary-path'),
], ids=['over-bound', 'zero', 'pdf', 'non-finite', 'rebind-resume', 'unsafe-id'])
def test_invalid_cli_choices_do_not_create_a_library_or_read_a_source(tmp_path, arguments):
    root = tmp_path / 'must stay absent'
    invoke(root, '--workspace', 'selected', *arguments, status=2)
    assert not root.exists()


def test_streamed_cli_refuses_a_saved_request_from_another_library(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    first, other = app.create_workspace('First'), app.create_workspace('Other')
    source = tmp_path / 'book.txt'
    source.write_text('Exact source', encoding='utf-8')
    result = json.loads(invoke(app.root, '--workspace', first, '--file', source).stdout)
    before = (app.root / 'import-requests' / (result['request_id'] + '.json')).read_bytes()
    rejected = invoke(app.root, '--workspace', other, '--resume-request', result['request_id'], status=2)
    assert json.loads(rejected.stdout)['state'] == 'failed'
    assert (app.root / 'import-requests' / (result['request_id'] + '.json')).read_bytes() == before


def test_existing_database_name_alone_does_not_authorize_creation(tmp_path):
    root = tmp_path / 'not a library Україна'
    root.mkdir()
    database = root / 'library.sqlite'
    database.write_bytes(b'')
    source = tmp_path / 'selected.txt'
    source.write_text('Source must not be imported', encoding='utf-8')
    result = invoke(root, '--workspace', 'missing', '--file', source, status=2)
    assert json.loads(result.stdout)['state'] == 'failed'
    assert not result.stderr
    assert database.read_bytes() == b''
    assert set(root.iterdir()) == {database}


def test_prepared_receipt_precedes_worker_failure_and_remains_resumable(tmp_path, monkeypatch, capsys):
    from carr_library import streamed_import_cli
    from carr_library.ingest import worker

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source')
    source = tmp_path / 'Свідчення.txt'
    source.write_text('Exact source', encoding='utf-8')
    original_run = worker.run_request
    seen = []

    def interrupted(root, selected_workspace, selected_source, metadata, config, **kwargs):
        receipt = json.loads(capsys.readouterr().err)
        assert receipt == dict(state='prepared', request_id=kwargs['request_id'])
        request = load_request(root, receipt['request_id'])
        assert request['version'] == 2 and request['workspace'] == selected_workspace == workspace
        assert request['source_profile']['maximum_bytes'] == 1 * 1024**2
        seen.append(receipt['request_id'])
        raise TimeoutError('synthetic worker timeout')

    monkeypatch.setattr(worker, 'run_request', interrupted)
    common = ['--data-dir', str(app.root), '--workspace', workspace]
    assert streamed_import_cli.main([*common, '--file', str(source), '--max-mib', '1']) == 2
    assert json.loads(capsys.readouterr().out)['state'] == 'failed'
    assert len(seen) == 1
    monkeypatch.setattr(worker, 'run_request', original_run)
    assert streamed_import_cli.main([*common, '--resume-request', seen[0]]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.err.splitlines()[0]) == dict(state='prepared', request_id=seen[0])
    assert json.loads(captured.out)['request_id'] == seen[0]
    assert app.search(workspace, 'Exact source')[0].verified
