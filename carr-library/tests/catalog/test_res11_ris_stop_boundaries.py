"""Stop must settle before another read or RIS parse step; retry uses the original."""
from hashlib import sha256
from threading import Event

import pytest

from carr_library.catalog import ris_preview as preview
from carr_library.catalog.ris_apply import read_ris_file
from carr_library.research import bibliography_file as files


def _batch(count=2000):
    return ('TY  - BOOK\nTI  - Українська історія Žiliny\nAU  - Автор\nER  -\n' * count).encode()


def _retry(path, payload, count):
    rows = read_ris_file(path)
    assert len(rows) == count
    assert all(row.titles == ('Українська історія Žiliny',) for row in rows)
    assert rows[-1].record_number == count
    assert rows[-1].batch_sha256 == sha256(payload).hexdigest()
    assert path.read_bytes() == payload


@pytest.mark.parametrize('phase', ['first', 'second'])
def test_stop_at_actual_file_read(tmp_path, monkeypatch, phase):
    payload = _batch()
    path = tmp_path / 'Бібліографія Žilina.ris'
    path.write_bytes(payload)
    stopped = Event()
    first, second = [], []
    descriptors = []
    fdopen, read = files.os.fdopen, files.os.read

    closed = []

    def observe_open(*args, **kwargs):
        actual = fdopen(*args, **kwargs)
        descriptors.append(actual.fileno())

        class Reader:
            def fileno(self):
                return actual.fileno()

            def read(self, size):
                first.append(size)
                block = actual.read(size)
                if phase == 'first':
                    stopped.set()
                return block

            def close(self):
                closed.append(actual.fileno())
                actual.close()

        return Reader()

    def observe_read(descriptor, size):
        second.append(size)
        block = read(descriptor, size)
        if phase == 'second':
            stopped.set()
        return block

    with monkeypatch.context() as patch:
        patch.setattr(files.os, 'fdopen', observe_open)
        patch.setattr(files.os, 'read', observe_read)
        with pytest.raises(TimeoutError, match='cancelled'):
            read_ris_file(path, cancelled=stopped.is_set)
    assert len(descriptors) == 1
    assert closed == descriptors
    with pytest.raises(OSError):
        files.os.fstat(descriptors[0])
    if phase == 'first':
        assert first == [65536]
        assert second == []
    else:
        assert second == [65536]
    _retry(path, payload, 2000)


@pytest.mark.parametrize('phase', ['framing', 'vendor', 'projection'])
def test_stop_at_ris_parse_boundary(tmp_path, monkeypatch, phase):
    payload = _batch(3)
    path = tmp_path / 'Джерела.ris'
    path.write_bytes(payload)
    stopped = Event()
    observed = []
    with monkeypatch.context() as patch:
        if phase == 'framing':
            original = preview._TAG

            class Pattern:
                def fullmatch(self, line):
                    observed.append(line)
                    result = original.fullmatch(line)
                    stopped.set()
                    return result

            patch.setattr(preview, '_TAG', Pattern())
        elif phase == 'vendor':
            original = preview.RisParser.parse_line

            def parse_line(self, line):
                observed.append(line)
                result = original(self, line)
                stopped.set()
                return result

            patch.setattr(preview.RisParser, 'parse_line', parse_line)
        else:
            original = preview._values

            def values(record, *keys):
                observed.append(record)
                result = original(record, *keys)
                stopped.set()
                return result

            patch.setattr(preview, '_values', values)
        with pytest.raises(TimeoutError, match='cancelled'):
            read_ris_file(path, cancelled=stopped.is_set)
    if phase == 'projection':
        assert len(observed) == 6 and all(item is observed[0] for item in observed)
    else:
        assert observed == ['TY  - BOOK']
    _retry(path, payload, 3)


def test_stop_during_malformed_framing_keeps_normal_refusal(tmp_path, monkeypatch):
    path = tmp_path / 'Джерела.ris'
    payload = b'TY  - BOOK\nnot a RIS field\nER  -\n'
    path.write_bytes(payload)
    stopped = Event()
    original = preview._TAG

    class Pattern:
        def fullmatch(self, line):
            result = original.fullmatch(line)
            if result is None:
                stopped.set()
            return result

    with monkeypatch.context() as patch:
        patch.setattr(preview, '_TAG', Pattern())
        with pytest.raises(TimeoutError, match='cancelled'):
            read_ris_file(path, cancelled=stopped.is_set)
    with pytest.raises(ValueError, match='malformed'):
        read_ris_file(path)
    assert path.read_bytes() == payload
