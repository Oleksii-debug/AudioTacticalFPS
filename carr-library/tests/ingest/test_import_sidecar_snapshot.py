"""Bound import and independent review snapshots at the actual read boundary."""
import json
import os
from pathlib import Path
import sys

import pytest

from carr_library.ingest import worker


@pytest.fixture(params=['request', 'review'])
def sidecar(tmp_path, request):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    rid = 'a' * 32
    if request.param == 'request':
        path = worker._path(root, rid)
        record = dict(version=1, request_id=rid, data_dir=str(root.resolve()),
                      state='pending', detail={'text': 'Український оригінал'})
        load, limit = worker.load_request, worker.MAX_REQUEST
    else:
        path = worker._review_path(root, rid)
        record = {'1': {'reviewer': 'Олена', 'physical': 1}}
        load, limit = worker.load_reviews, worker.MAX_REVIEWS
    path.write_text(json.dumps(record, ensure_ascii=False), encoding='utf-8')
    return root, rid, path, record, load, limit


def test_exact_unicode_record_roundtrip(sidecar):
    root, rid, path, record, load, _ = sidecar
    original = path.read_bytes()
    assert load(root, rid) == record
    assert path.read_bytes() == original


@pytest.mark.parametrize('bad', ['duplicate-root', 'duplicate-nested', 'nan', 'infinity', 'negative-infinity', 'overflow-exponent', 'surrogate-value', 'surrogate-key', 'deep'])
def test_ambiguous_sidecar_rejected_without_rewriting(sidecar, bad):
    root, rid, path, record, load, _ = sidecar
    raw = json.dumps(record, ensure_ascii=False)
    if bad == 'duplicate-root':
        key = next(iter(record))
        entry = json.dumps({key: record[key]}, ensure_ascii=False)[1:-1]
        raw = raw[:-1] + ',' + entry + '}'
    elif bad == 'duplicate-nested':
        raw = raw[:-1] + ',"extra":{"key":1,"key":2}}'
    elif bad == 'deep':
        depth = 80
        raw = raw[:-1] + ',"extra":' + '[' * depth + '0' + ']' * depth + '}'
    elif bad == 'surrogate-value':
        raw = raw[:-1] + r',"extra":"\ud800"}'
    elif bad == 'surrogate-key':
        raw = raw[:-1] + r',"\udfff":1}'
    else:
        token = {'nan': 'NaN', 'infinity': 'Infinity', 'negative-infinity': '-Infinity',
                 'overflow-exponent': '1e999'}[bad]
        raw = raw[:-1] + ',"extra":' + token + '}'
    path.write_text(raw, encoding='utf-8')
    original = path.read_bytes()
    with pytest.raises(ValueError):
        load(root, rid)
    assert path.read_bytes() == original


def test_preexisting_oversize_rejected(sidecar):
    root, rid, path, _, load, limit = sidecar
    with path.open('ab') as stream:
        stream.write(b' ' * limit)
    with pytest.raises(ValueError):
        load(root, rid)


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX Path.open interception; Windows uses native handles')
def test_growth_after_initial_stat_rejected(sidecar, monkeypatch):
    root, rid, path, _, load, limit = sidecar
    original_open = Path.open
    mutated = []

    def grow(self, mode='r', *args, **kwargs):
        if self == path and mode.startswith('r') and not mutated:
            with original_open(self, 'ab') as stream:
                stream.write(b' ' * limit)
            mutated.append(True)
        return original_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', grow)
    with pytest.raises(ValueError):
        load(root, rid)
    assert mutated and path.stat().st_size > limit


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX Path.open interception; Windows uses native handles')
def test_atomic_replacement_is_a_complete_snapshot(sidecar, monkeypatch):
    root, rid, path, record, load, _ = sidecar
    original_open = Path.open
    replacement = path.with_suffix('.tmp')
    updated = dict(record, note='Нова контрольна точка')
    replacement.write_text(json.dumps(updated, ensure_ascii=False), encoding='utf-8')
    swapped = []

    def replace(self, mode='r', *args, **kwargs):
        if self == path and mode.startswith('r') and not swapped:
            os.replace(replacement, path)
            swapped.append(True)
        return original_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', replace)
    assert load(root, rid) == updated
    assert swapped


def test_hardlink_rejected_without_touching_target(sidecar):
    root, rid, path, _, load, _ = sidecar
    alias = path.with_suffix('.alias')
    try:
        os.link(path, alias)
    except OSError as exc:
        pytest.skip(str(exc))
    raw = alias.read_bytes()
    with pytest.raises(ValueError):
        load(root, rid)
    assert alias.read_bytes() == raw


def test_missing_requests_and_optional_reviews(tmp_path):
    rid = 'b' * 32
    with pytest.raises(FileNotFoundError):
        worker.load_request(tmp_path, rid)
    assert worker.load_reviews(tmp_path, rid) == {}
    assert worker.load_reviews(tmp_path, None) == {}
