"""Exercise real file bytes while metadata observations are indistinguishable."""
import os
import pytest
from carr_library.research import bibliography_file as bf


@pytest.mark.parametrize('size', [0, 1, 65536, 65537, 131073])
def test_unchanged_metadata_bytes(tmp_path, size):
    p = tmp_path / 'record.ris'
    expected = b'x' * size
    p.write_bytes(expected)
    assert bf.read_local_metadata_file(p, max_bytes=size, label='RIS', size_message='limit') == expected


@pytest.mark.parametrize('mutation', ['same-size', 'grow', 'truncate'])
def test_mutated_bytes_with_indistinguishable_metadata(tmp_path, monkeypatch, mutation):
    p = tmp_path / 'record.ris'
    expected = b'x' * 65537
    p.write_bytes(expected)
    # Model a filesystem on which all timestamp/size observations are stale.
    state = bf._state(p.stat())
    monkeypatch.setattr(bf, '_state', lambda info: state)
    monkeypatch.setattr(bf, 'stream_change_time', lambda stream: 1)
    real_open = os.fdopen

    class MutatingRead:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def read(self, size):
            data = self.stream.read(size)
            if mutation == 'same-size':
                p.write_bytes(expected[:-1] + b'y')
            elif mutation == 'grow':
                p.write_bytes(expected + b'y')
            else:
                p.write_bytes(expected[:-1])
            return data

    monkeypatch.setattr(os, 'fdopen', lambda *args, **kwargs: MutatingRead(real_open(*args, **kwargs)))
    with pytest.raises(ValueError, match='changed while reading'):
        bf.read_local_metadata_file(p, max_bytes=len(expected), label='RIS', size_message='limit')


def test_verification_reads_are_bounded(tmp_path, monkeypatch):
    p = tmp_path / 'record.ris'
    expected = b'x' * 131073
    p.write_bytes(expected)
    sizes = []
    real_read = os.read

    def read(fd, size):
        sizes.append(size)
        return real_read(fd, size)

    monkeypatch.setattr(os, 'read', read)
    assert bf.read_local_metadata_file(p, max_bytes=len(expected), label='RIS', size_message='limit') == expected
    assert sizes == [65536, 65536, 1, 1]
