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
