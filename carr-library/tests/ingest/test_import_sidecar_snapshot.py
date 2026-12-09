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


@pytest.mark.parametrize('phase', ['before-open', 'after-open'])
def test_growth_after_initial_stat_rejected(sidecar, monkeypatch, phase):
    from carr_library.audio import jobs
    root, rid, path, _, load, limit = sidecar
    original_open = jobs._open_json_file
    mutated = []

    def grow(candidate):
        if candidate != path or mutated:
            return original_open(candidate)
        def mutate():
            with path.open('ab') as stream:
                stream.write(b' ' * limit)
            mutated.append(True)
        if phase == 'before-open':
            mutate()
            return original_open(candidate)
        stream = original_open(candidate)
        try:
            mutate()
        except BaseException:
            stream.close()
            raise
        return stream

    monkeypatch.setattr(jobs, '_open_json_file', grow)
    with pytest.raises(ValueError, match='Invalid import'):
        load(root, rid)
    assert mutated and path.stat().st_size > limit


@pytest.mark.parametrize('phase', ['before-open', 'after-open'])
def test_atomic_replacement_is_a_complete_snapshot(sidecar, monkeypatch, phase):
    from carr_library.audio import jobs
    root, rid, path, record, load, _ = sidecar
    original_open = jobs._open_json_file
    replacement = path.with_suffix('.tmp')
    updated = dict(record, note='Нова контрольна точка')
    replacement.write_text(json.dumps(updated, ensure_ascii=False), encoding='utf-8')
    swapped = []
    denied = []

    def replace(candidate):
        if candidate != path or swapped or denied:
            return original_open(candidate)
        def mutate():
            os.replace(replacement, path)
            swapped.append(True)
        if phase == 'before-open':
            mutate()
            return original_open(candidate)
        stream = original_open(candidate)
        try:
            mutate()
        except PermissionError as exc:
            # The pinned native Windows handle can deny delete sharing. This
            # is also a complete snapshot: the original name remains bound
            # until the reader closes. Do not mask other platforms/errors.
            if sys.platform != 'win32' or getattr(exc, 'winerror', None) not in (5, 32, 33):
                stream.close()
                raise
            denied.append(exc.winerror)
        except BaseException:
            stream.close()
            raise
        return stream

    monkeypatch.setattr(jobs, '_open_json_file', replace)
    assert load(root, rid) == (updated if phase == 'before-open' else record)
    if denied:
        assert phase == 'after-open' and not swapped
        assert replacement.is_file() and json.loads(path.read_bytes()) == record
        os.replace(replacement, path)  # succeeds only after reader release
        swapped.append(True)
    assert swapped and load(root, rid) == updated
    assert not replacement.exists()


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
