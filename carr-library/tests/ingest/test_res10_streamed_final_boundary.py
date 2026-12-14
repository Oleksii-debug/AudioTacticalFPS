from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO

import pytest

from carr_library.ingest import streamed_text as text
from carr_library.ingest.source_profiles import LargeTextProfile


@pytest.fixture(params=[text.TextProfile, LargeTextProfile], ids=['v1', 'v2'])
def profile(request):
    return request.param()


@pytest.mark.parametrize('boundary', ['before-stat', 'after-stat', 'after-close'])
def test_stop_at_admission_and_final_reader_boundaries(tmp_path, monkeypatch, profile, boundary):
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
        list(text.fragments(path, profile, cancelled=lambda: stopped, _summary=summary))
    assert summary == {}
    assert len(stat_calls) == (boundary != 'before-stat')
    assert len(open_calls) == (boundary == 'after-close')
    assert path.read_bytes() == raw
    # A fresh attempt must preserve the same original, locators and exact hashes.
    monkeypatch.setattr(text, '_regular', regular)
    monkeypatch.setattr(text, 'verified_reader', reader)
    snapshot = text.inspect_text(path, profile)
    assert snapshot.digest == sha256(raw).hexdigest()
    assert [(f.field, f.offset, f.sha256) for f in snapshot.fragments] == [
        (1, 0, sha256('Ґанок'.encode()).hexdigest()),
        (2, 0, sha256('ľšč\r\n'.encode()).hexdigest()),
    ]


@pytest.mark.parametrize('mode', ['stable', 'growth', 'shrink'])
def test_admitted_size_bounds_reads_and_rejects_short_tail(tmp_path, monkeypatch, profile, mode):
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
        for fragment in text.fragments(path, profile, _summary=summary):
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
def test_exact_byte_boundary_and_unicode_offsets(tmp_path, profile, n):
    path = tmp_path / 'ревізія.txt'
    first = 'a' * n + 'Ґ🙂'
    raw = b'\xef\xbb\xbf' + (first + '\f\fľšč\r\n').encode()
    path.write_bytes(raw)
    items = list(text.fragments(path, profile, expected_size=len(raw),
                                expected_digest=sha256(raw).hexdigest()))
    assert ''.join(f.text for f in items if f.field == 1) == first
    assert [(f.field, f.offset, f.text) for f in items[-2:]] == [(2, 0, ''), (3, 0, 'ľšč\r\n')]
    assert all(f.offset == i * text.FRAGMENT_CHARS for i, f in enumerate(items[:-2]))
    assert path.read_bytes() == raw



@pytest.mark.parametrize('mode', ['valid', 'short', 'growth', 'nul', 'invalid-utf8',
                                  'eof', 'oserror', 'timeout', 'interrupted'])
def test_stop_after_streamed_read_precedes_format_or_extent_classification(
        tmp_path, monkeypatch, profile, mode):
    path = tmp_path / 'Ґанок-ľšč.txt'
    raw = 'Ґанок'.encode()
    path.write_bytes(raw)
    stopped = False
    reads = []
    signals = []
    reader = text.verified_reader

    @contextmanager
    def observed_reader(*args, **kwargs):
        with reader(*args, **kwargs) as real:
            class Probe:
                def read(self, size):
                    nonlocal stopped
                    reads.append(size)
                    data = real.read(size)
                    if mode == 'eof' and len(reads) == 1:
                        return data
                    stopped = True
                    error = {'oserror': OSError, 'timeout': TimeoutError,
                             'interrupted': InterruptedError}.get(mode)
                    if error is not None:
                        signal = error('controlled reader signal')
                        signals.append(signal)
                        raise signal
                    return {'short': b'', 'growth': data + b'x',
                            'nul': b'x\x00', 'invalid-utf8': b'\xff'}.get(mode, data)

                def tell(self):
                    return real.tell()

                def fileno(self):
                    return real.fileno()

            yield Probe()

    monkeypatch.setattr(text, 'verified_reader', observed_reader)
    summary = {}
    delivered = []
    expected = TimeoutError if mode == 'timeout' else InterruptedError
    with pytest.raises(expected) as observed:
        for fragment in text.fragments(path, profile, cancelled=lambda: stopped,
                                       _summary=summary):
            delivered.append(fragment)
    if mode in ('timeout', 'interrupted'):
        assert observed.value is signals[0]
    assert len(reads) == (2 if mode == 'eof' else 1)
    assert delivered == [] and summary == {}
    assert path.read_bytes() == raw
    monkeypatch.setattr(text, 'verified_reader', reader)
    retry = text.inspect_text(path, profile)
    assert retry.digest == sha256(raw).hexdigest()
    assert [f.sha256 for f in retry.fragments] == [sha256(raw).hexdigest()]


@pytest.mark.parametrize('boundary', ['pragma', 'missing-row', 'existing-row',
                                     'resolve-error', 'resolve-value',
                                     'ordinary-missing', 'ordinary-error', 'ordinary-success'])
def test_streamed_attestation_stop_is_not_negative_source_evidence(
        tmp_path, monkeypatch, profile, boundary):
    from contextlib import closing
    from carr_library.citations import streamed_text_attestation as module
    from carr_library.citations.anchors import Identity, Locator
    from carr_library.ingest.streamed_ingest import StreamedTextIngest
    from carr_library.storage.revisions import Storage

    path = tmp_path / 'джерело-ľšč.txt'
    raw = 'Ґанок'.encode()
    path.write_bytes(raw)
    digest = sha256(raw).hexdigest()
    stopped = False
    queries, resolutions, scans = [], [], []
    real_inspect = module.inspect_text

    def observed_inspect(*args, **kwargs):
        scans.append(True)
        return real_inspect(*args, **kwargs)

    monkeypatch.setattr(module, 'inspect_text', observed_inspect)
    with closing(Storage(tmp_path / 'каталог.sqlite')) as storage:
        with closing(StreamedTextIngest(tmp_path / 'imports.sqlite', storage,
                                        profile=profile)) as ingest:
            job = ingest.start('scope', 'edition', tmp_path, path.name)
            assert ingest.run('scope', job, tmp_path, path.name)['state'] == 'complete'
        db = storage.db
        db.execute('BEGIN')
        try:
            class ObservedDB:
                @property
                def in_transaction(self):
                    return db.in_transaction

                def execute(self, sql, params=()):
                    queries.append(sql)
                    cursor = db.execute(sql, params)

                    class ObservedCursor:
                        def fetchone(self):
                            nonlocal stopped
                            with closing(cursor):
                                row = cursor.fetchone()
                            if ((boundary == 'pragma' and sql.startswith('PRAGMA'))
                                    or (boundary in ('missing-row', 'existing-row')
                                        and sql.startswith('SELECT'))):
                                stopped = True
                            return row

                    return ObservedCursor()

            def resolve(_):
                nonlocal stopped
                resolutions.append(True)
                if boundary in ('resolve-error', 'resolve-value'):
                    stopped = True
                if boundary in ('resolve-error', 'ordinary-error'):
                    raise OSError('controlled source resolution failure')
                return path

            identity = Identity('scope', 'edition', digest,
                                'missing' if boundary in ('missing-row', 'ordinary-missing') else job)
            locator = Locator('logical_segment', 1)
            attest = module.streamed_text_attestor(ObservedDB(), 'scope', resolve,
                                                   cancelled=lambda: stopped)
            if boundary.startswith('ordinary-'):
                assert attest(identity, locator, digest) is (boundary == 'ordinary-success')
            else:
                with pytest.raises(InterruptedError):
                    attest(identity, locator, digest)
                assert not scans
                if boundary in ('pragma', 'missing-row', 'existing-row'):
                    assert not resolutions
                if boundary == 'pragma':
                    assert len(queries) == 1
            # A fresh ordinary action must still attest the exact retained source.
            retry = module.streamed_text_attestor(db, 'scope', lambda _: path)
            assert retry(Identity('scope', 'edition', digest, job), locator, digest)
        finally:
            db.rollback()
        with closing(db.execute('PRAGMA integrity_check')) as cursor:
            assert [tuple(row) for row in cursor] == [('ok',)]
    assert path.read_bytes() == raw
