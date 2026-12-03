"""Reject corrupt saved evidence before any historical source is opened."""
import csv
import ctypes
import hashlib
from dataclasses import replace
import io
import json
from types import SimpleNamespace

import pytest
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.research import export_file as export
from carr_library.research.anchored_export import SavedEvidence, export_saved
from carr_library.research.evidence_export import export_topic


def fixture():
    identity = Identity('library', 'edition-a', 'a' * 64, 'revision-1')
    metadata = Metadata('Автор', 'Дослідження')
    first, second = 'Ґрунт\r\n', 'cita\u0301cia'
    loc1 = Locator('physical_page', 1, 'iv', True)
    loc2 = Locator('physical_page', 2, '99', False)
    a = make_anchor(identity, loc1, first, 0, len(first), metadata, text_verified=True)
    b = make_anchor(identity, loc2, second, 0, len(second), metadata, text_verified=True)
    good = SavedEvidence('topic', 'good', a, 'note', (a, b))
    other = replace(good, evidence_id='other')
    pages = {(identity, loc1): first, (identity, loc2): second}
    calls = []

    def load(identity, locator):
        calls.append((identity, locator))
        return identity, locator, pages[identity, locator], True
    return good, other, calls, load, pages


@pytest.mark.parametrize('bad', [
    'id-nul', 'id-surrogate', 'note-surrogate', 'identity', 'locator',
    'offset-bool', 'offset-float', 'raw-length', 'mixed-revision', 'gap',
    'mixed-metadata', 'digest', 'digest-type', 'quote-type', 'quote-length',
    'quote-surrogate',
])
def test_late_corruption_does_not_open_any_source(bad):
    good, other, calls, load, pages = fixture()
    a, b = other.anchors
    if bad == 'id-nul':
        other = replace(other, evidence_id='bad\x00id')
    elif bad == 'id-surrogate':
        other = replace(other, evidence_id='bad\ud800')
    elif bad == 'note-surrogate':
        other = replace(other, note='\ud800')
    else:
        changes = {
            'identity': {'identity': SimpleNamespace(workspace='library')},
            'locator': {'locator': None},
            'offset-bool': {'end': True},
            'offset-float': {'end': float(b.end)},
            'raw-length': {'raw_length': -1},
            'mixed-revision': {'identity': replace(b.identity, revision='revision-2')},
            'gap': {'locator': replace(b.locator, index=3)},
            'mixed-metadata': {'metadata': replace(b.metadata, edition='2')},
            'digest': {'raw_sha256': 'x' * 64},
            'digest-type': {'raw_sha256': 42},
            'quote-type': {'quote': 42},
            'quote-length': {'quote': 'x'},
            'quote-surrogate': {'quote': '\ud800' * len(b.quote)},
        }[bad]
        other = replace(other, span=(a, replace(b, **changes)))
    with pytest.raises(ValueError):
        export_saved('library', 'topic', (good, other), load)
    assert calls == []
    assert len(pages) == 2


@pytest.mark.parametrize('scope', ['bad\x00id', 'bad\ud800'])
def test_bad_topic_rejected_before_source_io(scope):
    good, _, calls, load, _ = fixture()
    with pytest.raises(ValueError, match='scope'):
        export_saved('library', scope, (replace(good, topic_id=scope),), load)
    assert calls == []


@pytest.mark.parametrize('format', ['unknown', None, []])
def test_unsupported_format_rejected_before_iteration_or_source_io(format):
    good, _, calls, load, _ = fixture()
    consumed = []

    def rows():
        consumed.append(True)
        yield good

    with pytest.raises(ValueError, match='unsupported export format'):
        export_saved('library', 'topic', rows(), load, format=format)
    assert consumed == calls == []
    with pytest.raises(ValueError, match='unsupported export format'):
        export_topic('library', 'topic', rows(), format=format)
    assert consumed == []


def test_loader_must_be_callable_even_for_empty_dossier():
    with pytest.raises(ValueError, match='loader'):
        export_saved('library', 'topic', (), None)


@pytest.mark.parametrize('format', ['text', 'markdown', 'csv', 'bibtex'])
def test_valid_two_slice_export_preserves_original_and_unknown_labels(format):
    good, _, calls, load, pages = fixture()
    before = pages.copy()
    result = export_saved('library', 'topic', (good,), load, format=format)
    assert calls == [(a.identity, a.locator) for a in good.anchors]
    assert pages == before
    assert 'printed page unknown' in result and 'printed page 99' not in result
    if format == 'csv':
        records = list(csv.DictReader(io.StringIO(result)))
        assert [json.loads(row['quotation_json']) for row in records] == [a.quote for a in good.anchors]
        assert [json.loads(row['revision_id_json']) for row in records] == ['revision-1'] * 2
    elif format == 'bibtex':
        assert 'Ґрунт' not in result and 'cita' not in result
    else:
        assert json.dumps(good.anchors[0].quote, ensure_ascii=False) in result
        assert json.dumps(good.anchors[1].quote, ensure_ascii=False) in result


def test_well_formed_but_stale_digest_still_requires_authoritative_read():
    good, _, calls, load, pages = fixture()
    a, b = good.anchors
    pages[b.identity, b.locator] += ' changed'
    with pytest.raises(ValueError, match='digest'):
        export_saved('library', 'topic', (good,), load)
    assert calls == [(a.identity, a.locator), (b.identity, b.locator)]


@pytest.mark.parametrize('kind', [RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
def test_fingerprint_primary_survives_close_failure(tmp_path, monkeypatch, kind):
    path = tmp_path / 'evidence.ris'
    data = 'Джерело – source – prameň'.encode()
    path.write_bytes(data)
    primary = kind('original failure')
    real_close = export.os.close
    closed = []
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise primary

    def close(fd):
        closed.append(fd)
        real_close(fd)
        raise OSError('secondary close failure')

    with monkeypatch.context() as patch:
        patch.setattr(export.os, 'close', close)
        with pytest.raises(kind) as exc:
            export._content_fingerprint(path, path.stat(), check)
    assert exc.value is primary
    assert any('cleanup also failed' in n for n in primary.__notes__)
    assert len(closed) == 1
    assert path.read_bytes() == data
    assert export._content_fingerprint(path, path.stat(), lambda: None) == hashlib.sha256(data).digest()


def test_fingerprint_standalone_close_failure_is_visible(tmp_path, monkeypatch):
    path = tmp_path / 'evidence.ris'
    path.write_bytes(b'unchanged')
    real_close = export.os.close
    failure = OSError('close alone')
    closed = []

    def close(fd):
        closed.append(fd)
        real_close(fd)
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(export.os, 'close', close)
        with pytest.raises(OSError) as exc:
            export._content_fingerprint(path, path.stat(), lambda: None)
    assert exc.value is failure
    assert len(closed) == 1
    assert path.read_bytes() == b'unchanged'


@pytest.mark.parametrize('kind', [RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('close_mode', ['false', 'raise'])
def test_windows_primary_survives_close_failure(monkeypatch, kind, close_mode):
    primary = kind('native query failed')
    closed = []

    def query(*args):
        raise primary

    def close(handle):
        closed.append(handle)
        if close_mode == 'raise':
            raise OSError('secondary failure')
        return 0

    monkeypatch.setattr(export, '_windows_file_api', lambda: (lambda *a: 42, query, close))
    monkeypatch.setattr(export, '_windows_api_error', lambda op: OSError(op))
    with pytest.raises(kind) as exc:
        export._windows_change_time('synthetic.ris')
    assert exc.value is primary
    assert any('cleanup also failed' in n for n in primary.__notes__)
    assert closed == [42]


@pytest.mark.parametrize('flags,change,expected', [(0x400, 1, 'regular file'), (0x10, 1, 'regular file'), (0, 0, 'usable Windows change time')])
def test_windows_metadata_rejection_survives_close_failure(monkeypatch, flags, change, expected):
    closed = []

    def query(handle, info_class, ptr, size):
        info = ctypes.cast(ptr, ctypes.POINTER(export._WindowsFileBasicInfo)).contents
        info.FileAttributes = flags
        info.ChangeTime = change
        return 1

    def close(handle):
        closed.append(handle)
        return 0

    monkeypatch.setattr(export, '_windows_file_api', lambda: (lambda *a: 42, query, close))
    monkeypatch.setattr(export, '_windows_api_error', lambda op: OSError(op))
    with pytest.raises(ValueError, match=expected) as exc:
        export._windows_change_time('synthetic.ris')
    assert any('cleanup also failed' in n for n in exc.value.__notes__)
    assert closed == [42]


@pytest.mark.parametrize('close_result', [0, 1])
def test_windows_success_path_closes_once_and_reports_failure(monkeypatch, close_result):
    closed = []

    def query(handle, info_class, ptr, size):
        info = ctypes.cast(ptr, ctypes.POINTER(export._WindowsFileBasicInfo)).contents
        info.ChangeTime = 123
        return 1

    def close(handle):
        closed.append(handle)
        return close_result

    monkeypatch.setattr(export, '_windows_file_api', lambda: (lambda *a: 42, query, close))
    monkeypatch.setattr(export, '_windows_api_error', lambda op: OSError(op))
    if close_result:
        assert export._windows_change_time('synthetic.ris') == 123
    else:
        with pytest.raises(OSError, match='CloseHandle'):
            export._windows_change_time('synthetic.ris')
    assert closed == [42]
