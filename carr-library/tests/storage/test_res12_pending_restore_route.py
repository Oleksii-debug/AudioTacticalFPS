"""Private-stage restore route using real files and a controlled validator seam."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

import pytest
from carr_library import pending_backup as pending


@pytest.fixture
def graph(tmp_path, monkeypatch):
    source = tmp_path / 'backup'
    stage = tmp_path / 'stage'
    new_root = tmp_path / 'restored'
    old_root = tmp_path / 'absent-original-root'
    source.mkdir()
    stage.mkdir()
    req_id, batch_id, review_id = 'a' * 32, 'b' * 32, 'c' * 32
    raw = 'Український текст'.encode()
    digest = sha256(raw).hexdigest()
    asset = dict(filename=digest + '.txt', size_bytes=len(raw), sha256=digest, mime='text/plain')
    paths = [str(old_root / name) for name in ('one.txt', 'two.txt', 'rejected.txt')]
    request = dict(data_dir=str(old_root), source=paths[0], state='running',
                   asset_sha256=digest, job='d' * 64, attempt='e' * 32,
                   publication_candidate={'attempt': 'e' * 32}, publication_watermark=7)
    batch = dict(version=2, data_dir=str(old_root), scan={'resumable': True, 'root': str(old_root)}, rows=[
        dict(row_id='1', source=paths[0], manifest={'sha256': digest}, duplicate_of=None),
        dict(row_id='2', source=paths[1], manifest={'sha256': digest}, duplicate_of=paths[0]),
        dict(row_id='3', source=paths[2], manifest=None, duplicate_of=None)])
    req_name = 'import-requests/' + req_id + '.json'
    batch_name = 'import-batches/' + batch_id + '.json'
    review_name = 'import-requests/reviews/' + review_id + '.json'
    review = b'{"evidence":"review retained"}\n'
    payloads = {req_name: json.dumps(request).encode(), batch_name: json.dumps(batch).encode(),
                review_name: review, 'originals/' + asset['filename']: raw}
    for name, value in payloads.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    with closing(sqlite3.connect(source / 'imports.sqlite')) as db:
        db.execute('CREATE TABLE checkpoint(job TEXT, digest TEXT)')
        db.execute('INSERT INTO checkpoint VALUES (?, ?)', (request['job'], digest))
        db.commit()
    payloads['imports.sqlite'] = (source / 'imports.sqlite').read_bytes()
    metadata = {'files': [dict(filename=name, size_bytes=len(value), sha256=sha256(value).hexdigest())
                          for name, value in payloads.items()], 'assets': [asset]}
    bindings = {(req_name, None): {'asset_sha256': digest},
                (batch_name, '1'): {'asset_sha256': digest},
                (batch_name, '2'): {'asset_sha256': digest}}
    hooks = {'request': lambda value: value, 'row': lambda value: value}

    def validated(verified, catalog_path, metadata, *, journal_path, cancelled):
        # The production validator is not exercised by this route fixture.
        # It returns already admitted records. Copy/inventory/hash/SQLite are real.
        assert journal_path.read_bytes() == payloads['imports.sqlite']
        restored_request = hooks['request'](json.loads((verified / req_name).read_bytes()))
        restored_batch = json.loads((verified / batch_name).read_bytes())
        restored_batch['rows'] = [hooks['row'](row) for row in restored_batch['rows']]
        return {req_id: restored_request}, {batch_id: restored_batch}, {digest: asset}, bindings

    monkeypatch.setattr(pending, 'validate_pending', lambda metadata, *, cancelled: None)
    monkeypatch.setattr(pending, '_validated_contents', validated)
    return dict(source=source, stage=stage, new_root=new_root, old_root=old_root,
                metadata=metadata, asset=asset, req_name=req_name, batch_name=batch_name,
                review_name=review_name, payloads=payloads, hooks=hooks, paths=paths,
                request=request, raw=raw, review=review)


def _restore(graph, cancelled=lambda: False):
    return pending.restore_pending(graph['source'], graph['stage'], graph['new_root'],
                                   graph['metadata'], cancelled=cancelled)


@pytest.mark.parametrize('already_retained', [False, True])
def test_route_preserves_graph_and_disarms_old_authority(graph, already_retained):
    stage, new_root, asset = graph['stage'], graph['new_root'], graph['asset']
    target = stage / 'originals' / asset['filename']
    if already_retained:
        target.parent.mkdir()
        target.write_bytes(graph['raw'])
    result = _restore(graph)
    assert result['assets'] == ([] if already_retained else [asset])
    assert set(result['paths']) == {'imports.sqlite', 'import-requests', 'import-batches'}
    assert target.read_bytes() == graph['raw']
    request = json.loads((stage / graph['req_name']).read_bytes())
    batch = json.loads((stage / graph['batch_name']).read_bytes())
    new_source = str(new_root / 'originals' / asset['filename'])
    assert request['source'] == new_source and request['data_dir'] == str(new_root)
    assert request['job'] == graph['request']['job'] and request['state'] == 'running'
    assert not {'attempt', 'publication_candidate', 'publication_watermark'} & request.keys()
    assert batch['data_dir'] == str(new_root) and batch['scan']['resumable'] is False
    assert batch['scan']['root'] == str(graph['old_root'])
    assert [row['source'] for row in batch['rows']] == [new_source, new_source, graph['paths'][2]]
    assert batch['rows'][1]['duplicate_of'] == new_source
    assert (stage / graph['review_name']).read_bytes() == graph['review']
    with closing(sqlite3.connect(stage / 'imports.sqlite')) as db:
        assert db.execute('SELECT job,digest FROM checkpoint').fetchall() == [(request['job'], asset['sha256'])]
    assert not (stage / '.pending-import-restore').exists()
    assert not new_root.exists() and not graph['old_root'].exists()
    assert all((graph['source'] / name).read_bytes() == value for name, value in graph['payloads'].items())


def test_route_catalog_conflict_is_not_overwritten(graph):
    target = graph['stage'] / 'originals' / graph['asset']['filename']
    target.parent.mkdir()
    target.write_bytes(b'conflicting catalog bytes')
    with pytest.raises(ValueError, match='conflicts'):
        _restore(graph)
    assert target.read_bytes() == b'conflicting catalog bytes'
    assert not graph['new_root'].exists()


@pytest.mark.parametrize('key', ['manifest', 'duplicate_of'])
def test_route_cancel_during_batch_rebinding_does_not_write_batch(graph, key):
    stopped = []

    class StopRow(dict):
        def __getitem__(self, name):
            value = super().__getitem__(name)
            if name == key:
                stopped.append(True)
            return value

    graph['hooks']['row'] = StopRow
    with pytest.raises(InterruptedError):
        _restore(graph, lambda: bool(stopped))
    assert not (graph['stage'] / graph['batch_name']).exists()
    assert not graph['new_root'].exists()


def test_route_cancel_during_request_rebinding_does_not_write_request(graph):
    stopped = []

    class StopRequest(dict):
        def pop(self, key, *args):
            value = super().pop(key, *args)
            if key == 'publication_watermark':
                stopped.append(True)
            return value

    graph['hooks']['request'] = StopRequest
    with pytest.raises(InterruptedError):
        _restore(graph, lambda: bool(stopped))
    assert not (graph['stage'] / graph['req_name']).exists()
    assert not graph['new_root'].exists()


def test_route_cancel_after_inventory_creates_no_staging_component(graph, monkeypatch):
    stopped = []
    real = pending._component_inventory

    def inventory(*args, **kwargs):
        result = real(*args, **kwargs)
        stopped.append(True)
        return result

    monkeypatch.setattr(pending, '_component_inventory', inventory)
    with pytest.raises(InterruptedError):
        _restore(graph, lambda: bool(stopped))
    assert not (graph['stage'] / '.pending-import-restore').exists()


def test_route_cancel_during_final_sync_does_not_report_success(graph, monkeypatch):
    stopped = []
    real = pending.sync_directory

    def sync(path):
        real(path)
        stopped.append(True)

    monkeypatch.setattr(pending, 'sync_directory', sync)
    with pytest.raises(InterruptedError):
        _restore(graph, lambda: bool(stopped))
    assert not graph['new_root'].exists()


@pytest.mark.parametrize('embedded', [False, True])
@pytest.mark.parametrize('failure', ['read', 'foreign', 'stop', 'close-only'])
def test_pending_component_inventory_preserves_primary_error(tmp_path, monkeypatch, embedded, failure):
    """Both archive and embedded restore scanners preserve the original error."""
    import errno
    from pathlib import Path

    source = tmp_path / 'pending'
    directory = source / 'import-requests'
    directory.mkdir(parents=True)
    name = 'foreign.txt' if failure == 'foreign' else 'a' * 32 + '.json'
    path = directory / name
    raw = b'unchanged source'
    path.write_bytes(raw)
    entered = False
    closed = []
    real_scan = pending.os.scandir

    class FaultyScan:
        def __init__(self):
            self.inner = real_scan(directory)

        def __iter__(self):
            return self

        def __next__(self):
            nonlocal entered
            if failure == 'read':
                raise OSError(errno.ENOSPC, 'synthetic iteration failure')
            entry = next(self.inner)
            entered = True
            return entry

        def close(self):
            closed.append(True)
            self.inner.close()
            raise OSError(errno.EIO, 'synthetic close failure')

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def scan(value):
        return FaultyScan() if Path(value) == directory else real_scan(value)

    expected = {'read': OSError, 'foreign': ValueError,
                'stop': InterruptedError, 'close-only': OSError}[failure]
    with monkeypatch.context() as patch:
        patch.setattr(pending.os, 'scandir', scan)
        with pytest.raises(expected) as caught:
            pending._component_inventory(
                source, cancelled=lambda: failure == 'stop' and entered,
                restored_paths=['import-requests'] if embedded else None)
    if failure in ('read', 'close-only'):
        assert caught.value.errno == (errno.ENOSPC if failure == 'read' else errno.EIO)
    elif failure == 'foreign':
        assert 'Unexpected file in pending import backup' in str(caught.value)
    else:
        assert 'Pending import backup cancelled' in str(caught.value)
    if failure != 'close-only':
        assert any('Pending component inventory close also failed' in note
                   for note in caught.value.__notes__)
    assert closed == [True]
    assert path.read_bytes() == raw
    assert list(directory.iterdir()) == [path]
