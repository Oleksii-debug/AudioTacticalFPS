"""Reject corrupt saved evidence before any historical source is opened."""
import csv
import ctypes
import hashlib
from dataclasses import replace
import io
import json
from pathlib import Path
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


@pytest.mark.parametrize('kind', [OSError, RuntimeError, TimeoutError, KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('phase', ['fsync', 'publish'])
def test_stage_unlink_preserves_primary(tmp_path, monkeypatch, kind, phase):
    target = tmp_path / 'evidence.ris'
    private = tmp_path / 'private'
    private.mkdir()
    target.write_bytes(b'original')
    primary = kind('primary export failure')
    real_unlink = Path.unlink
    attempts = []

    def fail(*args, **kwargs):
        raise primary

    def unlink(path, *args, **kwargs):
        if path.name.startswith('.research-export-'):
            attempts.append(path)
            raise OSError('staging unlink failed')
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(export.os, 'fsync' if phase == 'fsync' else 'replace', fail)
        patch.setattr(Path, 'unlink', unlink)
        with pytest.raises(kind) as exc:
            export._write_payload(target, b'new', private_root=private, cancelled=lambda: False)
    assert exc.value is primary
    assert any('staging file cleanup also failed' in n for n in primary.__notes__)
    assert len(attempts) == 1 and attempts[0].exists()
    assert target.read_bytes() == b'original'
    attempts[0].unlink()
    export._write_payload(target, b'retry', private_root=private, cancelled=lambda: False)
    assert target.read_bytes() == b'retry'


@pytest.mark.parametrize('phase', ['write', 'flush', 'fsync', 'close'])
def test_stage_close_preserves_primary(tmp_path, monkeypatch, phase):
    target = tmp_path / 'evidence.ris'
    private = tmp_path / 'private'
    private.mkdir()
    target.write_bytes(b'original')
    primary = RuntimeError('primary stage failure')
    secondary = OSError('secondary close failure')
    factory = export.NamedTemporaryFile
    closed = []

    class Output:
        def __init__(self, *args, **kwargs):
            self.output = factory(*args, **kwargs)
            self.name = self.output.name

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def write(self, data):
            if phase == 'write':
                raise primary
            return self.output.write(data)

        def flush(self):
            if phase == 'flush':
                raise primary
            return self.output.flush()

        def fileno(self):
            return self.output.fileno()

        def close(self):
            closed.append(self.name)
            self.output.close()
            raise primary if phase == 'close' else secondary

    def fail_fsync(fd):
        raise primary

    with monkeypatch.context() as patch:
        patch.setattr(export, 'NamedTemporaryFile', Output)
        if phase == 'fsync':
            patch.setattr(export.os, 'fsync', fail_fsync)
        with pytest.raises(RuntimeError) as exc:
            export._write_payload(target, b'new', private_root=private, cancelled=lambda: False)
    assert exc.value is primary
    if phase != 'close':
        assert any('staging file close also failed' in n for n in primary.__notes__)
    assert len(closed) == 1
    assert not list(tmp_path.glob('.research-export-*'))
    assert target.read_bytes() == b'original'


def test_stage_cancel_with_unlink_failure(tmp_path, monkeypatch):
    target = tmp_path / 'evidence.ris'
    private = tmp_path / 'private'
    private.mkdir()
    real_unlink = Path.unlink

    def unlink(path, *args, **kwargs):
        if path.name.startswith('.research-export-'):
            raise OSError('unlink failed')
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'unlink', unlink)
        with pytest.raises(TimeoutError, match='Export cancelled') as exc:
            export._write_payload(target, b'new', private_root=private,
                                  cancelled=lambda: any(tmp_path.glob('.research-export-*')))
    assert any('staging file cleanup also failed' in n for n in exc.value.__notes__)
    assert not target.exists()
    assert len(list(tmp_path.glob('.research-export-*'))) == 1


@pytest.mark.parametrize('existing', [False, True])
def test_stage_success_exact_unicode_and_no_temporary(tmp_path, existing):
    target = tmp_path / 'evidence.ris'
    private = tmp_path / 'private'
    private.mkdir()
    original = private / 'source.txt'
    original.write_bytes(b'private source')
    if existing:
        target.write_bytes(b'old')
    payload = 'Джерело – source – prameň\r\n'.encode()
    result = export._write_payload(target, payload, private_root=private, cancelled=lambda: False)
    assert result.path == target and result.cleanup_warning is None
    assert target.read_bytes() == payload and original.read_bytes() == b'private source'
    assert not list(tmp_path.glob('.research-export-*'))


@pytest.mark.parametrize('operation', ['capture', 'text', 'binary'])
@pytest.mark.parametrize('suffix', ['/.', '\\.'])
@pytest.mark.parametrize('existing', [False, True])
def test_terminal_dot_never_selects_preceding_export_file(tmp_path, monkeypatch,
                                                         operation, suffix, existing):
    private = tmp_path / 'private'
    private.mkdir()
    original = private / 'source.txt'
    original.write_bytes(b'private source')
    destination = tmp_path / 'Дослідження.ris'
    if existing:
        destination.write_bytes(b'old export')
    # Keep the raw spelling: constructing Path here would discard '/.'.
    raw = str(destination) + suffix

    def unexpected_io(*args, **kwargs):
        pytest.fail('A terminal dot reached export destination inspection.')

    with monkeypatch.context() as patch:
        patch.setattr(export, '_destination', unexpected_io)
        with pytest.raises(ValueError, match='not an empty path or folder'):
            if operation == 'capture':
                export.capture_export_destination(raw, private_root=private)
            elif operation == 'text':
                export.write_export(raw, 'new evidence', private_root=private)
            else:
                export.write_binary_export(raw, b'new document', private_root=private)
    assert original.read_bytes() == b'private source'
    assert destination.exists() is existing
    if existing:
        assert destination.read_bytes() == b'old export'
    assert not list(tmp_path.glob('.research-export-*'))


@pytest.mark.parametrize('binary', [False, True])
@pytest.mark.parametrize('existing', [False, True])
def test_terminal_dot_cannot_reuse_valid_destination_approval(tmp_path, binary, existing):
    private = tmp_path / 'private'
    private.mkdir()
    destination = tmp_path / 'Докази.docx'
    if existing:
        destination.write_bytes(b'old export')
    approval = export.capture_export_destination(destination, private_root=private)
    writer = export.write_binary_export if binary else export.write_export
    payload = b'new document' if binary else 'Ґрунт\r\nprameň'
    with pytest.raises(ValueError, match='not an empty path or folder'):
        writer(str(destination) + '/.', payload, private_root=private, approval=approval)
    assert destination.exists() is existing
    if existing:
        assert destination.read_bytes() == b'old export'
    assert not list(tmp_path.glob('.research-export-*'))

    # The same approval is still usable with its original, valid filename.
    receipt = writer(destination, payload, private_root=private, approval=approval)
    assert receipt.path == destination and receipt.cleanup_warning is None
    assert destination.read_bytes() == (payload if binary else payload.encode('utf-8'))
    assert not list(tmp_path.glob('.research-export-*'))


@pytest.mark.parametrize('format', ['docx', 'html'])
@pytest.mark.parametrize('title', [None, '', ' \t\n', 'x' * 513])
@pytest.mark.parametrize('entry', ['saved', 'direct'])
def test_invalid_document_title_precedes_iteration_and_historical_read(format, title, entry):
    good, _, calls, load, _ = fixture()
    consumed = []

    def rows():
        consumed.append(True)
        yield good

    with pytest.raises(ValueError, match='document title must contain 1 to 512 characters'):
        if entry == 'saved':
            export_saved('library', 'topic', rows(), load, format=format, title=title)
        else:
            export_topic('library', 'topic', rows(), format=format, title=title)
    assert consumed == calls == []


@pytest.mark.parametrize('format', ['docx', 'html'])
@pytest.mark.parametrize('title', ['Дослідження čítanie', 'x' * 512])
def test_valid_document_title_still_renders_and_reads_exact_source(format, title):
    from zipfile import ZipFile
    from xml.etree import ElementTree

    def visible(result):
        if format == 'html':
            return result
        with ZipFile(io.BytesIO(result)) as archive:
            root = ElementTree.fromstring(archive.read('word/document.xml'))
        return ''.join(node.text or '' for node in root.iter(
            '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))

    good, _, calls, load, pages = fixture()
    original = pages.copy()
    rendered = visible(export_saved('library', 'topic', (good,), load,
                                    format=format, title=title))
    assert title in rendered and 'Ґрунт' in rendered
    assert calls == [(a.identity, a.locator) for a in good.anchors]
    assert pages == original
    assert title in visible(export_topic('library', 'topic', (), format=format, title=title))


def test_non_document_export_keeps_ignoring_descriptive_title():
    good, _, calls, load, _ = fixture()
    expected = export_saved('library', 'topic', (good,), load, format='text')
    calls.clear()
    assert export_saved('library', 'topic', (good,), load, format='text', title=None) == expected
    assert calls == [(a.identity, a.locator) for a in good.anchors]
    assert export_topic('library', 'topic', (), format='text', title=None) == export_topic(
        'library', 'topic', (), format='text')
