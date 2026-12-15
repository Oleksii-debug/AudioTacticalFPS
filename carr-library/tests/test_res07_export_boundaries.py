"""Saved-export admission and stage integrity, without ASR model inference."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library import transcription_exports as exports


def test_invalid_iterable_stops_at_first_bad_item():
    def values():
        yield 'txt'
        yield 'txt'
        pytest.fail('A rejected iterable must not be consumed further')
    with pytest.raises(ValueError, match='distinct saved'):
        exports.export_results(None, None, None, formats=values())


@pytest.mark.parametrize('bad', ['pdf', None, ['txt'], True])
def test_invalid_value_stops_without_reading_next(bad):
    def values():
        yield bad
        pytest.fail('Invalid format was consumed instead of rejected')
    with pytest.raises(ValueError, match='distinct saved'):
        exports.export_results(None, None, None, formats=values())


def test_cancel_before_format_iteration():
    def values():
        pytest.fail('Cancelled export consumed the selection')
        yield 'txt'
    with pytest.raises(InterruptedError):
        exports.export_results(None, None, None, formats=values(), cancelled=lambda: True)


def test_cancel_while_selecting():
    stopped = False
    def values():
        nonlocal stopped
        stopped = True
        yield 'txt'
        pytest.fail('Cancelled format iterable consumed further')
    with pytest.raises(InterruptedError):
        exports.export_results(None, None, None, formats=values(), cancelled=lambda: stopped)


@pytest.fixture
def saved(tmp_path, monkeypatch):
    root = tmp_path / 'Бібліотека'
    identity = 'a' * 32
    job = root / 'transcription-jobs' / identity
    (job / 'logs').mkdir(parents=True)
    results = job / 'results'
    results.mkdir()
    payloads = {
        'txt': 'Привіт. Hello.\n',
        'srt': '1\n00:00:00,000 --> 00:00:01,000\nПривіт.\n',
        'vtt': 'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHello.\n',
        'json': json.dumps({'text': 'Привіт. Hello.'}, ensure_ascii=False),
    }
    rows = []
    for fmt, text in payloads.items():
        path = f'Мовці/діалог.{fmt}'
        target = results / path
        target.parent.mkdir(exist_ok=True)
        raw = text.encode('utf-8')
        target.write_bytes(raw)
        rows.append(dict(path=path, format=fmt, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
    summary = dict(results_root=str(results), outputs=rows, protocol='fixture-protocol',
        run_id='b' * 32, completion_sha256='1' * 64, job_config_sha256='2' * 64,
        runtime_manifest_sha256='3' * 64, model_sha256='4' * 64)

    class Service:
        library_root = root
        calls = 0
        after = None
        def _job(self, value):
            assert value == identity
            return job
        def completed(self, value, *, cancelled):
            assert value == identity
            exports.check_cancelled(cancelled)
            self.calls += 1
            result = deepcopy(summary)
            if self.calls == 2 and self.after is not None:
                self.after(result)
            return result

    class Broker:
        @classmethod
        def for_app(cls, *args, **kwargs):
            return cls()
        @contextmanager
        def reserve(self, *args, **kwargs):
            yield SimpleNamespace(checkpoint=lambda: None)
    monkeypatch.setattr(exports, 'ResourceBroker', Broker)
    return Service(), identity, summary, tmp_path / 'Експорт'


def stage_for(target):
    stage, = target.parent.glob('.transcription-export-*')
    return stage


def assert_originals(summary):
    for row in summary['outputs']:
        path = Path(summary['results_root']) / row['path']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256']


@pytest.mark.parametrize('formats', [None, ('txt', 'srt', 'vtt', 'json'), ('vtt',)])
def test_copy_and_reopen_exact_formats(saved, formats):
    service, identity, summary, target = saved
    result = exports.export_results(service, identity, target, formats=formats)
    assert result['status'] == 'complete'
    receipt = json.loads((target / 'transcription-export.json').read_text(encoding='utf-8'))
    assert {row['format'] for row in receipt['outputs']} == set(formats or exports.FORMATS)
    for row in receipt['outputs']:
        output = target / 'files' / row['path']
        assert hashlib.sha256(output.read_bytes()).hexdigest() == row['sha256']
        assert output.read_text(encoding='utf-8')
        output.write_bytes(b'Independent edit')
    assert_originals(summary)


@pytest.mark.parametrize('fmt', ['txt', 'srt', 'vtt', 'json'])
def test_staged_bytes_changed_during_source_recheck(saved, fmt):
    service, identity, summary, target = saved
    row = next(row for row in summary['outputs'] if row['format'] == fmt)
    def corrupt(_):
        path = stage_for(target) / 'files' / row['path']
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    service.after = corrupt
    with pytest.raises(ValueError, match='staged transcript changed'):
        exports.export_results(service, identity, target)
    assert not target.exists() and not list(target.parent.glob('.transcription-export-*'))
    assert_originals(summary)


def test_staged_receipt_changed_during_source_recheck(saved):
    service, identity, summary, target = saved
    def corrupt(_):
        path = stage_for(target) / 'transcription-export.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['model_sha256'] = '9' * 64
        path.write_text(json.dumps(data), encoding='utf-8')
    service.after = corrupt
    with pytest.raises(ValueError, match='staged transcription receipt changed'):
        exports.export_results(service, identity, target)
    assert not target.exists()
    assert_originals(summary)


@pytest.mark.parametrize('key', ['protocol', 'runtime_manifest_sha256', 'model_sha256', 'results_root'])
def test_recheck_binds_all_provenance_fields(saved, key):
    service, identity, summary, target = saved
    def changed(result):
        result[key] += '-changed'
    service.after = changed
    with pytest.raises(ValueError, match='accepted transcription changed'):
        exports.export_results(service, identity, target)
    assert not target.exists()
    assert_originals(summary)


def assert_committed(summary, target):
    receipt = json.loads((target / 'transcription-export.json').read_text(encoding='utf-8'))
    assert receipt['completion_sha256'] == summary['completion_sha256']
    assert receipt['outputs'] == summary['outputs']
    for row in receipt['outputs']:
        assert hashlib.sha256((target / 'files' / row['path']).read_bytes()).hexdigest() == row['sha256']
    assert_originals(summary)
    assert not list(target.parent.glob('.transcription-export-*'))


def install_scanner(patch, target, *, primary=None, late_stop=None, close_failure=False):
    original = os.scandir
    closed = []
    opened = []

    class Scanner:
        def __init__(self, path):
            self.entries = original(path)
            opened.append(self)
        def __iter__(self):
            return self
        def __next__(self):
            if primary is not None:
                raise primary
            while True:
                entry = next(self.entries)
                if late_stop is None or entry.name != 'transcription-export.json':
                    return entry
        def close(self):
            self.entries.close()
            closed.append(self)
            if primary is not None:
                raise OSError('Synthetic scanner close failure')
            if late_stop is not None:
                late_stop.append(True)
            if close_failure:
                raise OSError('Synthetic scanner close failure after Stop')
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            self.close()

    def scan(path):
        if (isinstance(path, (str, Path)) and Path(path).parent == target.parent
                and Path(path).name.startswith('.transcription-export-') and not opened):
            return Scanner(path)
        return original(path)

    patch.setattr(exports.os, 'scandir', scan)
    return opened, closed


@pytest.mark.parametrize('error_type', [InterruptedError, TimeoutError, OSError, ValueError])
def test_scanner_primary_error_survives_close(saved, monkeypatch, error_type):
    service, identity, summary, target = saved
    primary = error_type('Primary inventory observation')
    with monkeypatch.context() as patch:
        opened, closed = install_scanner(patch, target, primary=primary)
        with pytest.raises(error_type) as caught:
            exports.export_results(service, identity, target)
        assert caught.value is primary
        assert any('inventory close also failed' in note for note in primary.__notes__)
    assert len(opened) == 1 and closed == opened
    assert not target.exists() and not list(target.parent.glob('.transcription-export-*'))
    assert_originals(summary)
    assert exports.export_results(service, identity, target)['status'] == 'complete'
    assert_committed(summary, target)


@pytest.mark.parametrize('close_failure', [False, True])
def test_stop_after_scanner_close_precedes_missing_entry(saved, monkeypatch, close_failure):
    service, identity, summary, target = saved
    stopped = []
    with monkeypatch.context() as patch:
        opened, closed = install_scanner(patch, target, late_stop=stopped, close_failure=close_failure)
        with pytest.raises(InterruptedError) as caught:
            exports.export_results(service, identity, target, cancelled=lambda: bool(stopped))
        if close_failure:
            assert any('inventory close also failed' in note for note in caught.value.__notes__)
    assert stopped == [True] and len(opened) == 1 and closed == opened
    assert not target.exists() and not list(target.parent.glob('.transcription-export-*'))
    assert_originals(summary)
    assert exports.export_results(service, identity, target)['status'] == 'complete'
    assert_committed(summary, target)
