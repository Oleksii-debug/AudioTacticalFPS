"""Real POSIX special-file substitution at the current retained reader boundary."""
import os
from pathlib import Path

import pytest

from carr_library.audio import jobs
from carr_library.citations import word_com as word


def test_fifo_substitution_is_refused_by_actual_nonblocking_opener(tmp_path, monkeypatch):
    selected = tmp_path / 'selected.docx'
    selected.write_bytes(b'local authored input')
    actual = jobs._open_payload_file
    attempted = []
    def replace_before_open(path):
        if Path(path) == selected and not attempted:
            attempted.append(True)
            selected.unlink()
            os.mkfifo(selected)
        return actual(path)
    monkeypatch.setattr(jobs, '_open_payload_file', replace_before_open)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        word._read(selected, lambda: False)
    assert attempted == [True] and selected.is_fifo()


def test_equal_bytes_replacement_during_held_read_cannot_become_source_authority(tmp_path, monkeypatch):
    from contextlib import contextmanager
    selected = tmp_path / 'selected.docx'
    payload = b'authored local bytes'
    selected.write_bytes(payload)
    actual = word.verified_reader
    class Changed:
        def __init__(self, reader):
            self.reader = reader
        def read(self, maximum):
            result = self.reader.read(maximum)
            replacement = selected.with_name('replacement.docx')
            replacement.write_bytes(payload)
            replacement.replace(selected)
            return result
    @contextmanager
    def observed(path):
        with actual(path) as reader:
            yield Changed(reader)
    monkeypatch.setattr(word, 'verified_reader', observed)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        word._read(selected, lambda: False)
