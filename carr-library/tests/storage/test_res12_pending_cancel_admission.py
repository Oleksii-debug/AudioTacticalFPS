"""Current manifest versions and cooperative pending-validation boundaries."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

import pytest
from carr_library import pending_backup as pending


def _manifest(tmp_path, version):
    checksum = 'a' * 64
    name = 'import-requests/' + 'b' * 32 + '.json'
    asset = dict(filename=checksum + '.txt', size_bytes=1, sha256=checksum, mime='text/plain')
    result = dict(version=version, data_dir=str(tmp_path), files=[
        dict(filename=name, size_bytes=1, sha256='c' * 64),
        dict(filename='originals/' + asset['filename'], size_bytes=1, sha256=checksum),
    ], assets=[asset], sources=[dict(filename=name, row_id=None,
                                     source=str(tmp_path / 'text.txt'), asset_sha256=checksum)])
    if version >= 2:
        result['scan_pages'] = [dict(batch_id='d' * 32, page=1, has_continuation=False,
            next_batch=None, unscanned_sources='external_not_included', restore_traversal='inactive')]
    if version >= 3:
        result['source_profiles'] = [dict(sha256=checksum,
            profile=dict(schema='carr-streamed-text-profile/1', maximum_bytes=1024))]
    if version == 4:
        result['capacity_profile'] = 'large-source-v1'
    return result


@pytest.mark.parametrize('version', (1, 2, 3, 4))
def test_manifest_retains_each_version(tmp_path, version):
    pending.validate_pending(_manifest(tmp_path, version))


# Reuses #200's membership regression on the four current manifest versions.
@pytest.mark.parametrize('version', (1, 2, 3, 4))
@pytest.mark.parametrize('section,field', (('assets', 'mime'), ('sources', 'filename'),
                                           ('sources', 'asset_sha256')))
@pytest.mark.parametrize('bad', ([], {}, [0], {'bad': 1}, None, 123))
def test_membership_fields_fail_closed(tmp_path, version, section, field, bad):
    metadata = _manifest(tmp_path, version)
    pending.validate_pending(metadata)
    metadata[section][0][field] = bad
    with pytest.raises(ValueError, match='Invalid pending'):
        pending.validate_pending(metadata)


def _stop_at(n):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= n
    return cancelled


@pytest.mark.parametrize('cancel_at', (1, 2, 3))
def test_records_cancel_preserves_original(tmp_path, cancel_at):
    name = 'import-requests/reviews/' + 'b' * 32 + '.json'
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    raw = b'{}\n'
    path.write_bytes(raw)
    with pytest.raises(InterruptedError, match='cancelled'):
        pending._records(tmp_path, str(tmp_path), None, [name], cancelled=_stop_at(cancel_at))
    assert path.read_bytes() == raw
    assert pending._records(tmp_path, str(tmp_path), None, [name])[2] == {'b' * 32: {}}


@pytest.mark.parametrize('cancel_at', range(1, 8))
def test_relation_validation_cancel_even_for_unprepared_rows(cancel_at):
    batches = {'b' * 32: dict(version=1, rows=[dict(request_id='c' * 32, state='pending')])}
    pending._relations({}, batches, {}, {}, None)
    with pytest.raises(InterruptedError, match='cancelled'):
        pending._relations({}, batches, {}, {}, None, cancelled=_stop_at(cancel_at))


@pytest.mark.parametrize('cancel_at', range(1, 5))
def test_reference_iteration_cancel_even_when_no_source_yielded(cancel_at):
    batches = {'b' * 32: dict(rows=[dict(manifest=None)])}
    assert list(pending._references({}, batches)) == []
    with pytest.raises(InterruptedError, match='cancelled'):
        list(pending._references({}, batches, cancelled=_stop_at(cancel_at)))


@pytest.mark.parametrize('cancel_at', (1, 2, 3))
def test_profile_inventory_cancel(tmp_path, cancel_at):
    metadata = _manifest(tmp_path, 3)
    assert pending._manifest_profiles(metadata)
    with pytest.raises(InterruptedError, match='cancelled'):
        pending._manifest_profiles(metadata, cancelled=_stop_at(cancel_at))


def _checkpoint_fixture(tmp_path):
    path = tmp_path / 'original.txt'
    raw = 'Перша сторінка.\fSecond page.'.encode('utf-8')
    path.write_bytes(raw)
    asset = dict(sha256=sha256(raw).hexdigest(), mime='text/plain', size_bytes=len(raw))
    jobs = {'job': dict(id='job', asset=asset['sha256'], count=2,
                       config=json.dumps({'kind': 'logical_segment'}))}
    db_path = tmp_path / 'checkpoint.sqlite'
    with closing(sqlite3.connect(db_path)) as db:
        db.execute('CREATE TABLE checkpoint(job TEXT, ordinal INTEGER, payload TEXT)')
        for ordinal, segment in enumerate(raw.decode().split('\f'), 1):
            value = dict(raw_text=segment, provenance=dict(asset_sha256=asset['sha256'], method='strict_utf8'),
                         status='candidate', blocks=[], warnings=[])
            db.execute('INSERT INTO checkpoint VALUES (?, ?, ?)', ('job', ordinal, json.dumps(value)))
        db.commit()
    return path, raw, asset, jobs, db_path


@pytest.mark.parametrize('cancel_at', range(1, 7))
def test_checkpoint_cancel_preserves_exact_source_and_committed_rows(tmp_path, cancel_at):
    path, raw, asset, jobs, db_path = _checkpoint_fixture(tmp_path)
    before = db_path.read_bytes()
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        pending._source_checkpoints(asset, path, jobs, db, lambda: False)
        with pytest.raises(InterruptedError, match='cancelled'):
            pending._source_checkpoints(asset, path, jobs, db, _stop_at(cancel_at))
        assert db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 2
    assert path.read_bytes() == raw and db_path.read_bytes() == before


@pytest.mark.parametrize('field,bad', (('raw_text', 'altered'), ('provenance', {}),
    ('status', 'verified'), ('blocks', ['unexpected']), ('warnings', ['unexpected'])))
def test_checkpoint_still_rejects_tampered_receipt(tmp_path, field, bad):
    path, raw, asset, jobs, db_path = _checkpoint_fixture(tmp_path)
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        value = json.loads(db.execute('SELECT payload FROM checkpoint WHERE ordinal=2').fetchone()[0])
        value[field] = bad
        db.execute('UPDATE checkpoint SET payload=? WHERE ordinal=2', (json.dumps(value),))
        db.commit()
        with pytest.raises(ValueError, match='exact original bytes'):
            pending._source_checkpoints(asset, path, jobs, db, lambda: False)
    assert path.read_bytes() == raw
