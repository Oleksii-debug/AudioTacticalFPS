"""Validate staged license notices without building or installing a product."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location('res14_bundle', ROOT / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


@pytest.fixture
def notice_fixture(tmp_path):
    source = tmp_path / 'notices'
    source.mkdir()
    staged = tmp_path / 'stage'
    staged.mkdir()
    body = 'Fixture license: дозвіл'.encode()
    record = {'component': 'fixture', 'file': 'fixture-LICENSE.txt',
              'sha256': hashlib.sha256(body).hexdigest(),
              'commit': 'a' * 40, 'source': 'https://example.invalid/LICENSE'}
    (source / record['file']).write_bytes(body)
    return source, staged, record, body


def run(source, staged, records, selected=('fixture',)):
    (source / 'SOURCES.json').write_text(json.dumps(records), encoding='utf-8')
    builder.copy_wheel_notices(source, selected, staged)


def test_exact_notice_and_selection(notice_fixture):
    source, staged, record, body = notice_fixture
    excluded = dict(record, component='other', file='other-LICENSE.txt')
    run(source, staged, [record, excluded])
    target = staged / 'notices' / 'wheels'
    assert (target / record['file']).read_bytes() == body
    assert json.loads((target / 'SOURCES.json').read_text()) == [record]
    assert set(p.name for p in target.iterdir()) == {record['file'], 'SOURCES.json'}


def test_notice_hash_mismatch(notice_fixture):
    source, staged, record, _ = notice_fixture
    (source / record['file']).write_bytes(b'changed license')
    with pytest.raises(ValueError, match='checksum'):
        run(source, staged, [record])
    assert not (staged / 'notices' / 'wheels' / 'SOURCES.json').exists()


def test_tampering_during_copy(notice_fixture, monkeypatch):
    source, staged, record, _ = notice_fixture
    copy = builder.shutil.copyfile
    def corrupt(src, dst):
        result = copy(src, dst)
        Path(dst).write_bytes(b'changed during staging')
        return result
    monkeypatch.setattr(builder.shutil, 'copyfile', corrupt)
    with pytest.raises(ValueError, match='checksum'):
        run(source, staged, [record])


@pytest.mark.parametrize('bad_name', ['../escape-LICENSE.txt', 'x\\escape-LICENSE.txt',
                                     'C:escape-LICENSE.txt', 'SOURCES.json'])
def test_nonlocal_notice_path_rejected(notice_fixture, bad_name):
    source, staged, record, body = notice_fixture
    if bad_name == '../escape-LICENSE.txt':
        (source.parent / 'escape-LICENSE.txt').write_bytes(body)
    elif '\\' not in bad_name and ':' not in bad_name and bad_name != 'SOURCES.json':
        (source / bad_name).write_bytes(body)
    with pytest.raises(ValueError, match='identity'):
        run(source, staged, [dict(record, file=bad_name)])
    assert not (staged / 'notices').exists()


def test_case_alias_rejected(notice_fixture):
    source, staged, record, body = notice_fixture
    second = dict(record, file='FIXTURE-LICENSE.txt')
    (source / second['file']).write_bytes(body)
    with pytest.raises(ValueError, match='duplicate'):
        run(source, staged, [record, second])


@pytest.mark.parametrize('digest', ['', 'g' * 64, None])
def test_invalid_digest_rejected(notice_fixture, digest):
    source, staged, record, _ = notice_fixture
    with pytest.raises(ValueError, match='identity'):
        run(source, staged, [dict(record, sha256=digest)])


def test_oversized_inventory_rejected(notice_fixture):
    source, staged, record, _ = notice_fixture
    with pytest.raises(ValueError, match='byte bound'):
        run(source, staged, [dict(record, source='x' * (1024 * 1024))])
