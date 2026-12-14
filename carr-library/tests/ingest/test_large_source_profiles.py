"""Finite-profile and actual source/parser contracts; no large-size qualification here."""
from contextlib import closing, contextmanager
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
import os
import sqlite3
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.ingest import source_profiles as profiles, streamed_text as text
from carr_library.catalog.intake import MAX_BYTES
from carr_library.extract.page_ocr import Config
from carr_library.ingest.file_pdf import _BoundedReader, MAX_READ_BYTES, inspect_pdf, open_pdf
from carr_library.ingest.file_pdf_ingest import FilePdfIngest
from carr_library.ingest import file_pdf_ingest as mod
from carr_library.storage.revisions import Storage
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from carr_library.ingest.source_profiles import (
    LargeTextProfile, PdfProfile, profile_from_value, profile_from_config, is_large)
from carr_library.ingest.streamed_text import TextProfile, inspect_text, FRAGMENT_CHARS
from carr_library.ingest.worker import load_request, prepare_request
from carr_library.reader.legacy_reading import MAX_POSITIONS, MAX_SOURCE_ORDINAL, validate_anchor


def pdf(path, text='Exact original PDF evidence', *, visible=True):
    """Ordinary painted text, written by the installed pypdf producer."""
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT ' + (b'' if visible else b'3 Tr ') +
                    b'/F1 16 Tf 40 700 Td (' + text.encode('ascii') + b') Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    with path.open('wb') as output:
        writer.write(output)
    writer.close()
    return path


@pytest.mark.parametrize('kind', [LargeTextProfile, PdfProfile], ids=['txt', 'pdf'])
@pytest.mark.parametrize('value', [0, -1, True, 4 * 1024**3 + 1, 1.5, '4096'], ids=[
    'zero', 'negative', 'boolean', 'over-four-gib', 'float', 'text'])
def test_profile_refuses_unbounded_or_coerced_allowance(kind, value):
    with pytest.raises(ValueError):
        kind(value)


@pytest.mark.parametrize('profile', [LargeTextProfile(129 * 1024**2), PdfProfile(2 * 1024**3)],
                         ids=['large-txt', 'file-pdf'])
def test_explicit_profile_roundtrip_is_exact_and_old_shape_unchanged(profile):
    assert profile_from_value(profile.to_dict()) == profile and is_large(profile)
    legacy = TextProfile()
    assert not is_large(legacy)
    assert legacy.maximum_bytes == 128 * 1024**2 and legacy.maximum_fragments == 8192
    assert profile_from_value(legacy.to_dict()) == legacy
    for change in ({**profile.to_dict(), 'approved': True},
                   {**profile.to_dict(), 'format': 'docx'}):
        with pytest.raises(ValueError):
            profile_from_value(change)
    if isinstance(profile, LargeTextProfile):
        assert profile_from_config(profile.configuration()) == profile
        assert profile.configuration()['maximum_fragments'] == 65536
    else:
        settings = profile.configuration(Config(), {}, pypdf='pinned-test', pdfium='pinned-test')
        assert profile_from_config(settings) == profile
        with pytest.raises(ValueError):
            profile_from_config({**settings, 'config': {**asdict(Config()), 'shell': 'unsafe'}})


def test_absolute_source_ordinal_is_separate_from_selected_position_count():
    text = 'Only selected late source'
    anchor = dict(workspace='w', edition='e', revision='a' * 64, asset_sha256='b' * 64,
        quotation_authority=False, positions=[dict(ordinal=65536, kind='logical_segment',
            index=65536, start=0, end=len(text), text_sha256=sha256(text.encode()).hexdigest(),
            text_verified_at_capture=True)])
    assert MAX_SOURCE_ORDINAL == 65536 and MAX_POSITIONS == 10000
    assert validate_anchor(anchor, text).positions[0].ordinal == 65536
    wrong = json.loads(json.dumps(anchor))
    wrong['positions'][0]['ordinal'] = 65537
    with pytest.raises(ValueError):
        validate_anchor(wrong, text)


def test_request_version_and_profile_cannot_be_crossed(tmp_path):
    from carr_library.ingest.worker import record_progress
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Profile identity')
    source = tmp_path / 'book.txt'
    source.write_text('Original', encoding='utf-8')
    metadata = dict(title='Bound', authors=[], language=None, edition=None, volume=None,
                    collections=[], work_id='work', edition_id='edition')
    request = prepare_request(app.root, workspace, source, metadata, Config(),
                              source_profile=LargeTextProfile(1024**2))
    assert load_request(app.root, request['request_id'])['version'] == 3
    record_progress(app.root, request['request_id'], version=2)
    with pytest.raises(ValueError):
        load_request(app.root, request['request_id'])


@pytest.mark.parametrize('amount', [-1, MAX_READ_BYTES + 1, True, 58.0, '58'],
                         ids=['read-all', 'oversized', 'boolean', 'float', 'text'])
def test_pdf_parser_cannot_request_one_unbounded_read(amount):
    class Source:
        def read(self, _):
            pytest.fail('the parser request must be rejected before source allocation')
    with pytest.raises(ValueError):
        _BoundedReader(Source(), lambda: False).read(amount)


def test_pdf_reader_cancellation_and_zero_length_contract():
    source = BytesIO(b'first\nsecond')
    wrapper = _BoundedReader(source, lambda: False)
    assert wrapper.read(0) == wrapper.readline(0) == b'' and source.tell() == 0
    assert wrapper.readline(1) == b'f' and source.tell() == 1
    assert wrapper.readline(2) == b'ir' and source.tell() == 3
    assert wrapper.readline() == b'st\n'
    wrapper.seek(0)
    assert wrapper.read(5) == b'first'
    with pytest.raises(InterruptedError):
        _BoundedReader(source, lambda: True).read(1)


def test_current_pdf_parsers_use_independent_held_cursors_and_original_hash(tmp_path):
    path = pdf(tmp_path / 'Український шлях.pdf')
    profile = PdfProfile(1024**2)
    plan = inspect_pdf(path, profile)
    with open_pdf(path, profile, expected_digest=plan.digest, expected_identity=plan.identity) as (reader, doc, held):
        assert held.digest == sha256(path.read_bytes()).hexdigest()
        assert 'Exact original PDF evidence' in reader.pages[0].extract_text()
        with closing(doc[0]) as page:
            with closing(page.get_textpage()) as text:
                assert 'Exact original PDF evidence' in text.get_text_range()
        assert len(reader.pages) == len(doc) == 1
    path.rename(tmp_path / 'released.pdf')


def test_pdf_complete_hash_rejects_same_size_changed_source(tmp_path):
    path = pdf(tmp_path / 'source.pdf')
    profile = PdfProfile(1024**2)
    plan = inspect_pdf(path, profile)
    stamp = path.stat()
    data = path.read_bytes().replace(b'Exact original', b'Other original')
    assert len(data) == plan.size
    path.write_bytes(data)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(ValueError, match='checksum|identity'):
        with open_pdf(path, profile, expected_digest=plan.digest):
            pytest.fail('changed bytes must not reach a parser consumer')


def test_actual_owned_large_txt_profile_keeps_exact_crlf_and_frozen_identity(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Large text profile')
    source = tmp_path / 'Джерело.txt'
    original = ('Onlyprofileproof exact source\r\n' + '\\' * FRAGMENT_CHARS + '\fTail source').encode()
    source.write_bytes(original)
    result = app.import_file(workspace, source, source_profile=LargeTextProfile(1024**2), timeout=90)
    assert result['state'] == 'complete' and result['isolated'] and result['verified'], result
    request = load_request(app.root, result['request_id'])
    assert request['version'] == 3 and request['source_profile'] == LargeTextProfile(1024**2).to_dict()
    with app.read(workspace) as db:
        assert db.execute('SELECT attempt FROM import_publication WHERE request_id=?',
                          (result['request_id'],)).fetchone()[0] == request['attempt']
    hit = app.search(workspace, 'Onlyprofileproof exact source')[0]
    assert hit.verified and app.copy(workspace, hit.ref, hit.revision, 'quote') == 'Onlyprofileproof exact source'
    assert source.read_bytes() == original
    source.unlink()
    assert LibraryApp(app.root).resume_import(workspace, result['request_id'])['state'] == 'complete'


def test_actual_owned_file_pdf_preserves_review_authority(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('PDF profile')
    source = pdf(tmp_path / 'source.pdf')
    original = source.read_bytes()
    result = app.import_file(workspace, source, source_profile=PdfProfile(1024**2), timeout=90)
    assert result['state'] == 'complete' and result['isolated'] and not result['verified'], result
    hit = app.search(workspace, 'Exact original PDF evidence')[0]
    assert not hit.verified
    with pytest.raises(ValueError):
        app.copy(workspace, hit.ref, hit.revision, 'quote')
    app.review_pdf_page(workspace, hit.ref, hit.revision, 'Explicit test reviewer', confirmed=True)
    reviewed = app.search(workspace, 'Exact original PDF evidence')[0]
    assert reviewed.verified
    assert app.copy(workspace, reviewed.ref, reviewed.revision, 'quote') == 'Exact original PDF evidence'
    assert source.read_bytes() == original


def test_original_inspection_cancellation_does_not_enter_native_parser(tmp_path, monkeypatch):
    import pypdf
    path = pdf(tmp_path / 'source.pdf')
    monkeypatch.setattr(pypdf, 'PdfReader', lambda *_: pytest.fail('must cancel before native parser admission'))
    with pytest.raises(InterruptedError):
        with open_pdf(path, PdfProfile(1024**2), cancelled=lambda: True):
            pytest.fail('cancelled input was admitted')


def test_cancelled_large_pdf_review_does_not_launch_renderer_or_save_approval(tmp_path, monkeypatch):
    from carr_library.ingest import worker
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Pending PDF review')
    source = pdf(tmp_path / 'source.pdf', visible=False)
    result = app.import_file(workspace, source, source_profile=PdfProfile(1024**2), timeout=90)
    assert result['state'] == 'quarantined', result
    request_path = app.root / 'import-requests' / (result['request_id'] + '.json')
    before = request_path.read_bytes()
    monkeypatch.setattr(worker, '_invoke', lambda *args, **kwargs:
                        pytest.fail('cancelled review must not launch a renderer'))
    with pytest.raises(InterruptedError):
        app.pending_review(workspace, result['request_id'], cancelled=lambda: True)
    with pytest.raises(InterruptedError):
        app.confirm_import_review(workspace, result['request_id'], 'Reviewer',
            confirmed=True, expected_checksum='a' * 64, cancelled=lambda: True)
    assert request_path.read_bytes() == before
    assert not (app.root / 'import-requests' / 'reviews' / (result['request_id'] + '.json')).exists()


def test_actual_pypdf_integer_stream_length_preserves_bounded_read_contract():
    from pypdf.generic import NumberObject
    source = BytesIO(b'first\nsecond')
    reader = _BoundedReader(source, lambda: False)
    assert reader.read(NumberObject(5)) == b'first'
    assert reader.readline(NumberObject(1)) == b'\n'
    assert reader.read(NumberObject(0)) == b''
    assert source.tell() == 6
    for amount in (NumberObject(-1), NumberObject(MAX_READ_BYTES + 1)):
        with pytest.raises(ValueError):
            reader.read(amount)
        assert source.tell() == 6


# Original handoff extraction identity regressions; preserve existing integration suite.
def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


@pytest.mark.parametrize('reader', [profiles.profile_from_config, text.profile_from_config])
@pytest.mark.parametrize('profile', [text.TextProfile(), profiles.LargeTextProfile()])
@pytest.mark.parametrize('prefix', [
    '"maximum_bytes":1,',
    '"maximum_bytes":true,',
    '"maximum_bytes":null,',
    '"maximum\\u005fbytes":1,',
    '"adapter":"unknown",',
])
def test_text_identity_rejects_duplicate_members(reader, profile, prefix):
    raw = _json(profile.configuration())
    ambiguous = '{' + prefix + raw[1:]
    with pytest.raises(ValueError, match='Duplicate member'):
        reader(ambiguous)


@pytest.mark.parametrize('reader', [profiles.profile_from_config, text.profile_from_config])
@pytest.mark.parametrize('profile', [text.TextProfile(), profiles.LargeTextProfile()])
def test_valid_text_identity_keeps_legacy_and_current_profiles(reader, profile):
    assert reader(_json(profile.configuration())) == profile
    assert reader(json.dumps(profile.configuration(), indent=2)) == profile
    assert reader(profile.configuration()) == profile
    assert reader('{"adapter":"historical"}') is None


@pytest.mark.parametrize('field', ['source_profile', 'runtime_identity', 'config'])
def test_nested_pdf_identity_rejects_duplicate_members(monkeypatch, field):
    # The OCR settings validator has its own suite. Isolate JSON identity here.
    from carr_library.ingest import publication_identity
    monkeypatch.setattr(publication_identity, 'validate_configuration', lambda value: None)
    profile = profiles.PdfProfile()
    value = dict(adapter=profiles.PDF_ADAPTER, kind='physical_page',
                 source_profile=profile.to_dict(), config={'dpi': 300},
                 runtime_identity={'engine': 'ukr+eng'}, pypdf='5.9.0', pdfium='5.8.0')
    assert profiles.profile_from_config(_json(value)) == profile
    key, expected = next(iter(value[field].items()))
    original = _json(value[field])
    ambiguous = '{' + _json(key) + ':' + _json(expected) + ',' + original[1:]
    raw = _json(value).replace(_json(field) + ':' + original,
                               _json(field) + ':' + ambiguous, 1)
    with pytest.raises(ValueError, match='Duplicate member'):
        profiles.profile_from_config(raw)


def _catalog(db):
    # Only the actual columns queried by catalog_profile are needed here.
    db.executescript('CREATE TABLE revision(id TEXT PRIMARY KEY, asset TEXT, config TEXT);'
                     'CREATE TABLE sealed(revision TEXT PRIMARY KEY REFERENCES revision(id));')


def test_ambiguous_sealed_identity_cannot_authorize_large_original(tmp_path):
    path = tmp_path / 'Бібліотека-ľšč.sqlite'
    profile = profiles.LargeTextProfile()
    raw = '{"maximum_bytes":1,' + _json(profile.configuration())[1:]
    with closing(sqlite3.connect(path)) as db:
        _catalog(db)
        db.execute('INSERT INTO revision VALUES(?,?,?)', ('r1', 'asset', raw))
        db.execute('INSERT INTO sealed VALUES(?)', ('r1',))
        db.commit()
    # Reopen the real SQLite database to exercise persisted identities.
    with closing(sqlite3.connect(path)) as db:
        with pytest.raises(ValueError, match='Duplicate member'):
            profiles.catalog_profile(db, 'asset', 'text/plain', MAX_BYTES + 1)
        assert db.execute('SELECT config FROM revision').fetchone()[0] == raw
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_sealed_profile_still_required_and_correctly_scoped(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'інша.sqlite')) as db:
        _catalog(db)
        first = text.TextProfile()
        largest = profiles.LargeTextProfile()
        db.executemany('INSERT INTO revision VALUES(?,?,?)', [
            ('r1', 'asset', _json(first.configuration())),
            ('r2', 'asset', _json(largest.configuration())),
            ('r3', 'other', _json(largest.configuration())),
        ])
        db.executemany('INSERT INTO sealed VALUES(?)', [('r1',), ('r3',)])
        assert profiles.catalog_profile(db, 'asset', 'text/plain', MAX_BYTES + 1) == first
        with pytest.raises(ValueError, match='no exact sealed'):
            profiles.catalog_profile(db, 'asset', 'text/plain', first.maximum_bytes + 1)
        db.execute('INSERT INTO sealed VALUES(?)', ('r2',))
        assert profiles.catalog_profile(db, 'asset', 'text/plain', first.maximum_bytes + 1) == largest


# Original handoff final reader boundary regressions, following profile identity admission.
@pytest.fixture(params=[text.TextProfile, LargeTextProfile], ids=['v1', 'v2'])
def stream_profile(request):
    return request.param()


@pytest.mark.parametrize('boundary', ['before-stat', 'after-stat', 'after-close'])
def test_stop_at_admission_and_final_reader_boundaries(tmp_path, monkeypatch, stream_profile, boundary):
    path = tmp_path / 'Ґанок-ľšč.txt'
    raw = 'Ґанок\fľšč\r\n'.encode()
    path.write_bytes(raw)
    stopped = boundary == 'before-stat'
    stat_calls, open_calls = [], []
    regular, reader = text._regular, text.verified_reader

    def observed_stat(*args, **kwargs):
        nonlocal stopped
        stat_calls.append(True)
        result = regular(*args, **kwargs)
        if boundary == 'after-stat':
            stopped = True
        return result

    @contextmanager
    def observed_reader(*args, **kwargs):
        nonlocal stopped
        open_calls.append(True)
        with reader(*args, **kwargs) as stream:
            yield stream
        if boundary == 'after-close':
            stopped = True

    monkeypatch.setattr(text, '_regular', observed_stat)
    monkeypatch.setattr(text, 'verified_reader', observed_reader)
    summary = {}
    with pytest.raises(InterruptedError):
        list(text.fragments(path, stream_profile, cancelled=lambda: stopped, _summary=summary))
    assert summary == {}
    assert len(stat_calls) == (boundary != 'before-stat')
    assert len(open_calls) == (boundary == 'after-close')
    assert path.read_bytes() == raw
    # A fresh attempt must preserve the same original, locators and exact hashes.
    monkeypatch.setattr(text, '_regular', regular)
    monkeypatch.setattr(text, 'verified_reader', reader)
    snapshot = text.inspect_text(path, stream_profile)
    assert snapshot.digest == sha256(raw).hexdigest()
    assert [(f.field, f.offset, f.sha256) for f in snapshot.fragments] == [
        (1, 0, sha256('Ґанок'.encode()).hexdigest()),
        (2, 0, sha256('ľšč\r\n'.encode()).hexdigest()),
    ]


@pytest.mark.parametrize('mode', ['stable', 'growth', 'shrink'])
def test_admitted_size_bounds_reads_and_rejects_short_tail(tmp_path, monkeypatch, stream_profile, mode):
    path = tmp_path / 'оригінал.txt'
    raw = 'Ґанок'.encode()
    path.write_bytes(raw)
    payload = {'stable': raw, 'growth': raw + b'x' * (2 * text.BLOCK_BYTES),
               'shrink': 'Ґ'.encode()}[mode]
    requests = []
    delivered = []
    reader = text.verified_reader

    @contextmanager
    def observed_reader(*args, **kwargs):
        with reader(*args, **kwargs) as real:
            class Probe:
                def __init__(self):
                    self.virtual = BytesIO(payload)

                def read(self, size):
                    requests.append(size)
                    return self.virtual.read(size)

                def tell(self):
                    return self.virtual.tell()

                def fileno(self):
                    return real.fileno()

            yield Probe()

    monkeypatch.setattr(text, 'verified_reader', observed_reader)
    summary = {}
    def consume():
        for fragment in text.fragments(path, stream_profile, _summary=summary):
            delivered.append(fragment.text)

    if mode == 'stable':
        consume()
        assert delivered == ['Ґанок']
        assert summary['digest'] == sha256(raw).hexdigest()
    else:
        with pytest.raises(ValueError, match='changed while it was read'):
            consume()
        assert summary == {}
        assert len(delivered) == 0
    assert max(requests) <= len(raw) + 1
    assert path.read_bytes() == raw


@pytest.mark.parametrize('n', [text.BLOCK_BYTES - 1, text.BLOCK_BYTES, text.BLOCK_BYTES + 1])
def test_exact_byte_boundary_and_unicode_offsets(tmp_path, stream_profile, n):
    path = tmp_path / 'ревізія.txt'
    first = 'a' * n + 'Ґ🙂'
    raw = b'\xef\xbb\xbf' + (first + '\f\fľšč\r\n').encode()
    path.write_bytes(raw)
    items = list(text.fragments(path, stream_profile, expected_size=len(raw),
                                expected_digest=sha256(raw).hexdigest()))
    assert ''.join(f.text for f in items if f.field == 1) == first
    assert [(f.field, f.offset, f.text) for f in items[-2:]] == [(2, 0, ''), (3, 0, 'ľšč\r\n')]
    assert all(f.offset == i * text.FRAGMENT_CHARS for i, f in enumerate(items[:-2]))
    assert path.read_bytes() == raw


# Retained file-backed PDF attempt lifetime: original handoff regression cases.
@pytest.fixture
def pdf_attempt_harness(tmp_path):
    obj = object.__new__(FilePdfIngest)
    idle = lambda: False
    obj._cancelled = idle
    obj.profile = SimpleNamespace(maximum_checkpoint_bytes=1024)
    db = sqlite3.connect(tmp_path / 'PDF-Ґанок.sqlite')
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE job(id TEXT PRIMARY KEY, workspace, edition, asset, config, count, expected_active, state, error)')
    db.execute('CREATE TABLE checkpoint(job, ordinal, payload, digest)')
    obj.db = db
    def job(workspace, key):
        return db.execute('SELECT * FROM job WHERE workspace=? AND id=?', (workspace,key)).fetchone()
    def set_state(key, state, error=None):
        db.execute('UPDATE job SET state=?, error=? WHERE id=?', (state,error,key))
    def failure(key, state, error, primary, **kwargs):
        with db:
            set_state(key, state, error)
    @contextmanager
    def opened(*args, **kwargs):
        yield None, [None, None], SimpleNamespace(digest='asset')
    obj._job = job
    obj._set = set_state
    obj._record_failure = failure
    obj.inspect = lambda workspace, key: dict(job(workspace,key))
    obj._active = lambda *_: None
    obj._path = lambda *_: 'unused.pdf'
    obj._settings = lambda _: 'settings'
    obj._open = opened
    obj._published = lambda _: False
    obj._rows = lambda key: db.execute('SELECT * FROM checkpoint WHERE job=? ORDER BY ordinal', (key,))
    obj._record = lambda saved, row, ordinal: {'raw_text':'Ґанок'}
    obj._eligible = lambda _: True
    obj.transaction = lambda: db
    try:
        yield obj, idle, opened
    finally:
        db.close()


@pytest.mark.parametrize('point', ['close', 'transaction_entry', 'after_insert'])
def test_start_stop_does_not_admit_job(pdf_attempt_harness, point):
    obj, _, opened = pdf_attempt_harness
    stop = False
    def cancel(): return stop
    if point == 'close':
        @contextmanager
        def stopped(*a, **kw):
            nonlocal stop
            with opened(*a, **kw) as result:
                yield result
            stop = True
        obj._open = stopped
    elif point == 'transaction_entry':
        @contextmanager
        def stopped():
            nonlocal stop
            with obj.db:
                stop = True
                yield
        obj.transaction = stopped
    else:
        get_job = obj._job
        def stopped(*a):
            nonlocal stop
            result = get_job(*a)
            stop = True
            return result
        obj._job = stopped
    with pytest.raises(InterruptedError):
        obj.start('library','edition','root','file.pdf', cancelled=cancel)
    assert obj.db.execute('SELECT count(*) FROM job').fetchone()[0] == 0


def test_start_without_stop_admits_one_job(pdf_attempt_harness):
    obj, _, _ = pdf_attempt_harness
    key = obj.start('library','edition','root','file.pdf')
    assert key == obj.start('library','edition','root','file.pdf')
    assert obj.db.execute('SELECT count(*) FROM job').fetchone()[0] == 1


def _seed_pdf_attempt(obj):
    key = obj.start('library','edition','root','file.pdf')
    payload = json.dumps({'raw_text': 'Ґанок'}, ensure_ascii=False)
    with obj.db:
        obj.db.execute('INSERT INTO checkpoint VALUES(?,?,?,?)',
                       (key, 1, payload, sha256(payload.encode('utf-8')).hexdigest()))
    return key


def test_same_instance_retry_after_cancel_keeps_checkpoint(pdf_attempt_harness, tmp_path):
    obj, idle, _ = pdf_attempt_harness
    key = _seed_pdf_attempt(obj)
    stop = lambda: True
    assert obj.run('library',key,'root','file.pdf',cancelled=stop)['state'] == 'cancelled'
    obj.retry('library', key)
    assert obj._cancelled is idle
    assert obj.inspect('library',key)['state'] == 'pending'
    assert obj.db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 1
    saved = obj.db.execute('SELECT ordinal,payload,digest FROM checkpoint').fetchone()
    # A separately reopened file-backed connection sees the exact durable result.
    with closing(sqlite3.connect(tmp_path / 'PDF-Ґанок.sqlite')) as reopened:
        assert reopened.execute('SELECT state FROM job WHERE id=?', (key,)).fetchone() == ('pending',)
        assert reopened.execute('SELECT ordinal,payload,digest FROM checkpoint').fetchall() == [tuple(saved)]
        assert saved['digest'] == sha256(saved['payload'].encode('utf-8')).hexdigest()


@pytest.mark.parametrize('mode', ['failure', 'already_terminal', 'recovered'])
def test_attempt_releases_callback_on_all_exit_paths(pdf_attempt_harness, mode):
    obj, idle, _ = pdf_attempt_harness
    key = _seed_pdf_attempt(obj)
    callback = lambda: False
    if mode == 'failure':
        def fail(*a): raise ValueError('synthetic source failure')
        obj._settings = fail
        with pytest.raises(ValueError, match='synthetic source failure'):
            obj.run('library',key,'root','file.pdf',cancelled=callback)
        assert obj.inspect('library',key)['state'] == 'failed'
    else:
        if mode == 'already_terminal':
            with obj.db:
                obj._set(key,'cancelled')
            expected = 'cancelled'
        else:
            obj._published = lambda _: True
            obj._active = lambda *_: key
            expected = 'complete'
        assert obj.run('library',key,'root','file.pdf',cancelled=callback)['state'] == expected
    assert obj._cancelled is idle


# Actual parser, journal, and revision-storage regression; inject Stop only.

def make_pdf(path):
    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),NameObject('/Subtype'): NameObject('/Type1'),NameObject('/BaseFont'): NameObject('/Helvetica')})
    fontref = writer._add_object(font)
    for value in ('First retained page.', 'Second resumed page.'):
        page = writer.add_blank_page(width=600,height=800)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):fontref})})
        stream=DecodedStreamObject();stream.set_data(b'BT /F1 16 Tf 40 700 Td ('+value.encode('ascii')+b') Tj ET')
        page[NameObject('/Contents')]=writer._add_object(stream)
    with path.open('wb') as out: writer.write(out)
    writer.close()
    return path

@pytest.mark.parametrize('point',['parser-close','transaction-entry','after-insert'])
def test_cancelled_start_never_admits_real_pdf(tmp_path,monkeypatch,point):
    src=make_pdf(tmp_path/'source.pdf'); original=sha256(src.read_bytes()).hexdigest()
    storage=Storage(tmp_path/'catalog.sqlite'); importer=mod.FilePdfIngest(tmp_path/'journal.sqlite',storage,profile=PdfProfile(1024**2))
    stop=False
    def cancelled(): return stop
    if point=='parser-close':
        opened=importer._open
        @contextmanager
        def at_close(*args,**kw):
            nonlocal stop
            with opened(*args,**kw) as source: yield source
            stop=True
        monkeypatch.setattr(importer,'_open',at_close)
    elif point=='transaction-entry':
        transaction=importer.transaction
        @contextmanager
        def at_entry():
            nonlocal stop
            with transaction():
                stop=True
                yield
        monkeypatch.setattr(importer,'transaction',at_entry)
    else:
        get_job=importer._job
        def after_insert(*args):
            nonlocal stop
            result=get_job(*args);stop=True;return result
        monkeypatch.setattr(importer,'_job',after_insert)
    try:
        with pytest.raises(InterruptedError): importer.start('library','edition',tmp_path,src.name,cancelled=cancelled)
        assert importer.db.execute('SELECT count(*) FROM job').fetchone()[0]==0
        assert not importer.db.in_transaction
    finally:
        importer.close();storage.close()
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as reopened:
        assert reopened.execute('SELECT count(*) FROM job').fetchone()==(0,)
    assert sha256(src.read_bytes()).hexdigest()==original


def test_real_checkpoint_retry_and_resume(tmp_path,monkeypatch):
    src=make_pdf(tmp_path/'source.pdf'); original=sha256(src.read_bytes()).hexdigest()
    storage=Storage(tmp_path/'catalog.sqlite'); importer=mod.FilePdfIngest(tmp_path/'journal.sqlite',storage,profile=PdfProfile(1024**2))
    calls=[]; extract=mod._extract_page_document
    def observed(reader,doc,ordinal,*args,**kw):
        calls.append(ordinal);return extract(reader,doc,ordinal,*args,**kw)
    monkeypatch.setattr(mod,'_extract_page_document',observed)
    try:
        key=importer.start('library','edition',tmp_path,src.name)
        assert importer.start('library','edition',tmp_path,src.name)==key
        first=importer.run('library',key,tmp_path,src.name,max_steps=1)
        assert first['state']=='pending' and first['completed']==1,first
        checkpoint=tuple(importer.db.execute('SELECT ordinal,payload,digest FROM checkpoint').fetchone())
        assert checkpoint[2]==sha256(checkpoint[1].encode()).hexdigest()
        assert json.loads(checkpoint[1])['raw_text']=='First retained page.'
        stopped=importer.run('library',key,tmp_path,src.name,cancelled=lambda:True)
        assert stopped['state']=='cancelled' and stopped['completed']==1,stopped
        importer.retry('library',key)
        with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as reopened:
            assert reopened.execute('SELECT state FROM job WHERE id=?',(key,)).fetchone()==('pending',)
            assert reopened.execute('SELECT ordinal,payload,digest FROM checkpoint').fetchall()==[checkpoint]
        final=importer.run('library',key,tmp_path,src.name)
        assert final['state']=='complete' and final['completed']==2,final
        assert tuple(importer.db.execute('SELECT ordinal,payload,digest FROM checkpoint WHERE ordinal=1').fetchone())==checkpoint
        assert calls==[1,2],calls
        storage.check()
        assert tuple(storage.db.execute('SELECT revision FROM active WHERE workspace=? AND edition=?',('library','edition')).fetchone())==(key,)
    finally:
        importer.close(); storage.close()
    with closing(sqlite3.connect(tmp_path/'catalog.sqlite')) as reopened:
        assert reopened.execute('SELECT raw FROM page ORDER BY ordinal').fetchall()==[('First retained page.',),('Second resumed page.',)]
        assert reopened.execute('SELECT revision FROM sealed').fetchall()==[(key,)]
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as reopened:
        assert reopened.execute('SELECT state FROM job WHERE id=?',(key,)).fetchone()==('complete',)
        assert reopened.execute('SELECT ordinal,payload,digest FROM checkpoint ORDER BY ordinal').fetchall()[0]==checkpoint
    assert sha256(src.read_bytes()).hexdigest()==original


# Actual retained checkpoint JSON validation and exact retry after restoring fixture bytes.

@pytest.mark.parametrize('kind', ['nan', 'positive-infinity', 'negative-infinity', 'noncanonical', 'invalid-json', 'nested'])
def test_real_pdf_checkpoint_json_retry(tmp_path, monkeypatch, kind):
    src = make_pdf(tmp_path / 'source.pdf')
    original = sha256(src.read_bytes()).hexdigest()
    storage = Storage(tmp_path / 'catalog.sqlite')
    importer = mod.FilePdfIngest(tmp_path / 'journal.sqlite', storage, profile=PdfProfile(1024**2))
    extract = mod._extract_page_document
    calls = []
    def observed(reader, doc, ordinal, *args, **kwargs):
        calls.append(ordinal)
        return extract(reader, doc, ordinal, *args, **kwargs)
    monkeypatch.setattr(mod, '_extract_page_document', observed)
    try:
        key = importer.start('library', 'edition', tmp_path, src.name)
        first = importer.run('library', key, tmp_path, src.name, max_steps=1)
        assert first['state'] == 'pending' and first['completed'] == 1
        checkpoint = tuple(importer.db.execute('SELECT ordinal,payload,digest FROM checkpoint').fetchone())
        valid = json.loads(checkpoint[1])
        assert valid['raw_text'] == 'First retained page.'
        assert checkpoint[2] == sha256(checkpoint[1].encode('utf-8')).hexdigest()
        assert importer.run('library', key, tmp_path, src.name, cancelled=lambda: True)['state'] == 'cancelled'
        if kind in ('nan', 'positive-infinity', 'negative-infinity'):
            valid['provenance']['fixture_measurement'] = {'nan': float('nan'), 'positive-infinity': float('inf'), 'negative-infinity': -float('inf')}[kind]
            malformed = mod.canonical(valid)
        elif kind == 'noncanonical':
            malformed = json.dumps(valid, ensure_ascii=False, indent=2)
        elif kind == 'invalid-json':
            malformed = '{'
        else:
            malformed = '[' * 1200 + 'null' + ']' * 1200
        damaged = (malformed, sha256(malformed.encode('utf-8')).hexdigest())
        with importer.transaction():
            importer.db.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1', (*damaged, key))
        # A fresh transaction must reject the damaged row without changing it.
        with pytest.raises(mod.IngestError, match=('invalid file-backed PDF checkpoint' if kind == 'nested' else
                                                      'invalid file-backed PDF checkpoint JSON')):
            importer.retry('library', key)
        assert not importer.db.in_transaction
        assert importer.inspect('library', key)['state'] == 'cancelled'
        assert tuple(importer.db.execute('SELECT payload,digest FROM checkpoint').fetchone()) == damaged
        assert calls == [1]
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
        # Explicitly restore the saved original test record, not reconstruct it.
        with importer.transaction():
            importer.db.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1', (*checkpoint[1:], key))
        importer.retry('library', key)
        result = importer.run('library', key, tmp_path, src.name)
        assert result['state'] == 'complete' and result['completed'] == 2, result
        assert calls == [1, 2]
        storage.check()
    finally:
        importer.close()
        storage.close()
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as reopened:
        assert reopened.execute('SELECT state FROM job WHERE id=?', (key,)).fetchone() == ('complete',)
        assert reopened.execute('SELECT ordinal,payload,digest FROM checkpoint ORDER BY ordinal').fetchall()[0] == checkpoint
    with closing(sqlite3.connect(tmp_path / 'catalog.sqlite')) as reopened:
        assert reopened.execute('SELECT raw FROM page ORDER BY ordinal').fetchall() == [('First retained page.',), ('Second resumed page.',)]
        assert reopened.execute('SELECT revision FROM sealed').fetchall() == [(key,)]
    assert sha256(src.read_bytes()).hexdigest() == original
