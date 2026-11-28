"""Original TXT segment profiles through the current owned importer and backup."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from uuid import uuid4

import pytest

from carr_library.application import LibraryApp
from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
from carr_library.extract.page_ocr import Config
from carr_library.ingest.pipeline import canonical
from carr_library.ingest.source_profiles import (
    OriginalTextProfile, LargeTextProfile, PdfProfile, profile_from_value,
    profile_from_config, inspect_source,
)
from carr_library.ingest.streamed_text import TextProfile, fragments, inspect_text, FRAGMENT_CHARS
from carr_library.ingest.streamed_ingest import StreamedTextIngest
from carr_library.ingest.worker import load_request, prepare_request, record_progress
from carr_library.library_backup import restore_backup, verify_backup

MIB = 1024**2


def close_app(app):
    close = getattr(app, 'close_search', None)
    if close is not None:
        assert close(), 'The actual search owner must close before fixture cleanup.'


@pytest.mark.parametrize('kwargs', [
    {'maximum_bytes': True}, {'maximum_bytes': 0}, {'maximum_bytes': 4*1024**3 + 1},
    {'maximum_segment_bytes': True}, {'maximum_segment_bytes': 0},
    {'maximum_segment_bytes': 8*MIB + 1},
    {'maximum_segments': True}, {'maximum_segments': 0}, {'maximum_segments': 65537},
])
def test_original_profile_refuses_unbounded_or_untyped_authority(kwargs):
    with pytest.raises(ValueError):
        OriginalTextProfile(**kwargs)


def test_exact_new_profile_codec_does_not_reinterpret_existing_adapters():
    selected = OriginalTextProfile(10*MIB, 3*MIB, 1001)
    assert profile_from_value(selected.to_dict()) == selected
    assert profile_from_config(canonical(selected.configuration())) == selected
    for old in (TextProfile(), LargeTextProfile(), PdfProfile()):
        assert profile_from_value(old.to_dict()) == old
    for old in (TextProfile(), LargeTextProfile()):
        assert profile_from_config(old.configuration()) == old
    assert profile_from_config({'adapter': 'strict-utf8-v1', 'kind': 'logical_segment'}) is None
    for key in ('maximum_bytes', 'maximum_segment_bytes', 'maximum_segments'):
        malformed = dict(selected.configuration())
        malformed.pop(key)
        with pytest.raises(ValueError):
            profile_from_config(malformed)
    with pytest.raises(ValueError):
        profile_from_value(dict(selected.to_dict(), fragment_chars=FRAGMENT_CHARS))
    with pytest.raises(ValueError):
        profile_from_config(dict(selected.configuration(), fragment_chars=FRAGMENT_CHARS))


def test_real_original_fields_keep_bom_unicode_empty_fields_and_exact_offsets(tmp_path):
    fields = ('Початок\r\n' + 'x'*(FRAGMENT_CHARS + 37), '', 'Слова 🎧', '')
    raw = b'\xef\xbb\xbf' + '\f'.join(fields).encode('utf-8')
    source = tmp_path / 'Оригінал.txt'
    source.write_bytes(raw)
    selected = OriginalTextProfile(len(raw), len(fields[0].encode('utf-8')), len(fields))
    plan = inspect_text(source, selected)
    actual = tuple(fragments(source, selected, expected_digest=plan.digest,
                             expected_size=plan.size, expected_identity=plan.identity))
    assert tuple(item.text for item in actual) == fields
    assert tuple((item.field, item.offset) for item in actual) == ((1, 0), (2, 0), (3, 0), (4, 0))
    assert plan.digest == sha256(raw).hexdigest() and plan.size == len(raw)
    assert tuple(item.sha256 for item in plan.fragments) == tuple(
        sha256(text.encode('utf-8')).hexdigest() for text in fields)
    # The established chunked profile keeps its different, published meaning.
    chunked = inspect_text(source, LargeTextProfile(len(raw)))
    assert len(chunked.fragments) == 5 and len(plan.fragments) == 4


@pytest.mark.parametrize('raw,profile,message', [
    (b'one\ftwo', OriginalTextProfile(100, 100, 1), 'segment limit'),
    ('🎧🎧'.encode('utf-8'), OriginalTextProfile(100, 7, 2), 'byte limit'),
    (b' \r\n\f\t', OriginalTextProfile(100, 100, 2), 'non-whitespace'),
    (b'valid\f' + b'x'*70000 + b'\xff', OriginalTextProfile(100000, 100000, 2), None),
    (b'valid\f' + b'x'*70000 + b'\x00', OriginalTextProfile(100000, 100000, 2), 'control'),
], ids=['segment-count', 'segment-bytes', 'blank', 'late-invalid-utf8', 'late-control'])
def test_actual_complete_source_refuses_late_or_overbudget_content(tmp_path, raw, profile, message):
    source = tmp_path / 'Original.txt'
    source.write_bytes(raw)
    with pytest.raises((ValueError, UnicodeError), match=message):
        inspect_source(source, profile)
    assert source.read_bytes() == raw


def test_yielded_cancellation_keeps_the_same_native_reader_and_no_complete_plan(tmp_path):
    source = tmp_path / 'Original.txt'
    raw = b'first\fsecond\fthird'
    source.write_bytes(raw)
    selected = OriginalTextProfile(len(raw), 100, 3)
    stopped = []
    reader = fragments(source, selected, cancelled=lambda: bool(stopped))
    assert next(reader).text == 'first'
    stopped.append(True)
    with pytest.raises(InterruptedError, match='cancelled'):
        next(reader)
    reader.close()
    # An actual exclusive rewrite succeeds after the held reader is closed.
    source.write_bytes(raw)
    assert inspect_source(source, selected).digest == sha256(raw).hexdigest()


def test_original_profile_uses_real_worker_receipt_full_segment_and_passive_backup(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    restored = None
    workspace = app.create_workspace('Exact original segments')
    source = tmp_path / 'Оригінал.txt'
    fields = ('Beginning\r\n' + 'a'*(3*MIB), '', 'Originalneedle точна цитата 🎧')
    raw = b'\xef\xbb\xbf' + '\f'.join(fields).encode('utf-8')
    source.write_bytes(raw)
    selected = OriginalTextProfile(len(raw), 4*MIB, 3)
    try:
        result = app.import_file(workspace, source, source_profile=selected, timeout=90)
        assert result['state'] == 'complete' and result['isolated'] and result['verified'], result
        assert result['completed'] == result['total'] == 3
        request = load_request(app.root, result['request_id'])
        assert request['version'] == 3 and request['source_profile'] == selected.to_dict()
        with app.read(workspace) as db:
            assert tuple(row[0] for row in db.execute(
                'SELECT raw FROM page WHERE revision=? ORDER BY ordinal', (result['id'],))) == fields
            assert db.execute('SELECT config FROM revision WHERE id=?', (result['id'],)).fetchone()[0] == canonical(selected.configuration())
            receipt = db.execute('SELECT request_id,attempt FROM import_publication WHERE revision=?',
                                 (result['id'],)).fetchone()
            assert tuple(receipt) == (result['request_id'], request['attempt'])
        page = app.search_page(workspace, fields[-1], limit=5, page_budget=5)
        assert len(page.results) == 1 and page.results[0].verified
        hit = page.results[0]
        assert app.copy(workspace, hit.ref, result['id'], 'quote') == fields[-1]
        archive = tmp_path / 'backup'
        checksum = app.backup(archive, capacity_profile=LARGE_SOURCE_PROFILE)
        verify_backup(archive, checksum)
        manifest = json.loads((archive / 'manifest.json').read_bytes())
        assert manifest['version'] == 6 and manifest['capacity_profile'] == LARGE_SOURCE_PROFILE
        assert source.read_bytes() == raw
        source.unlink()
        target = restore_backup(archive, tmp_path / 'restored', checksum)
        restored = LibraryApp(target)
        rebound = load_request(restored.root, result['request_id'])
        assert rebound['source_profile'] == selected.to_dict()
        assert not any(name in rebound for name in ('attempt', 'publication_candidate', 'publication_watermark'))
        with restored.read(workspace) as db:
            assert tuple(row[0] for row in db.execute(
                'SELECT raw FROM page WHERE revision=? ORDER BY ordinal', (result['id'],))) == fields
        assert (restored.assets_dir / (result['asset'] + '.txt')).read_bytes() == raw
        repeated = restored.resume_import(workspace, result['request_id'], timeout=90)
        assert repeated['state'] == 'complete' and repeated['id'] == result['id']
        hit = restored.search_page(workspace, fields[-1], limit=5, page_budget=5).results[0]
        assert restored.copy(workspace, hit.ref, result['id'], 'quote') == fields[-1]
    finally:
        if restored is not None:
            close_app(restored)
        close_app(app)


def test_partial_original_profile_restores_passively_then_resumes_same_ids(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    restored = None
    workspace = app.create_workspace('Partial exact source')
    source = tmp_path / 'Original.txt'
    raw = b'First exact\fSecond exact\fLast exact'
    source.write_bytes(raw)
    selected = OriginalTextProfile(len(raw), 100, 3)
    metadata = dict(title='Retained original', authors=[], language=None, edition=None,
                    volume=None, collections=[], work_id=uuid4().hex, edition_id=uuid4().hex)
    request = prepare_request(app.root, workspace, source, metadata, Config(),
        expected_manifest=inspect_source(source, selected).manifest(), source_profile=selected)
    try:
        run = StreamedTextIngest.run
        with monkeypatch.context() as patch:
            patch.setattr(StreamedTextIngest, 'run',
                lambda self, *args, **kwargs: run(self, *args, **dict(kwargs, max_steps=1)))
            partial = app._import_file(workspace, source, **metadata, _request_id=request['request_id'],
                _source_profile=selected, _expected_manifest=request['expected_manifest'])
        assert partial['state'] == 'pending' and partial['completed'] == 1
        record_progress(app.root, request['request_id'], state='cancelled', result=partial)
        archive = tmp_path / 'backup'
        checksum = app.backup(archive, capacity_profile=LARGE_SOURCE_PROFILE)
        source.unlink()
        from carr_library.ingest import worker
        with monkeypatch.context() as patch:
            patch.setattr(worker, '_invoke', lambda *a, **k: pytest.fail('Passive restore launched a worker.'))
            verify_backup(archive, checksum)
            target = restore_backup(archive, tmp_path / 'restored', checksum)
        restored = LibraryApp(target)
        rebound = load_request(restored.root, request['request_id'])
        assert rebound['request_id'] == request['request_id'] and rebound['job'] == partial['id']
        assert rebound['source_profile'] == selected.to_dict()
        assert not any(name in rebound for name in ('attempt', 'publication_candidate', 'publication_watermark'))
        assert restored.browse(workspace) == ()
        with closing(sqlite3.connect(restored.root / 'imports.sqlite')) as db:
            assert db.execute('SELECT count(*) FROM checkpoint WHERE job=?', (partial['id'],)).fetchone()[0] == 1
        result = restored.resume_import(workspace, request['request_id'], timeout=90)
        assert result['state'] == 'complete' and result['id'] == partial['id']
        assert result['completed'] == 3
    finally:
        if restored is not None:
            close_app(restored)
        close_app(app)
