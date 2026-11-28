"""POSIX substitution must fail before any blocking dictionary read."""
import os
import threading

import pytest

from carr_library.reader import pronunciation_formats as formats


def test_dictionary_fifo_substitution_never_waits_for_a_writer(tmp_path, monkeypatch):
    assert os.name == 'posix'
    path = tmp_path / 'rules.dic'
    path.write_bytes(b'cat=kitten\n')
    opened, errors = [], []
    real_open = formats._open_json_file
    def substituted(selected):
        path.unlink()
        os.mkfifo(path)
        stream = real_open(selected)
        opened.append(stream)
        return stream
    monkeypatch.setattr(formats, '_open_json_file', substituted)
    def read():
        try:
            formats.read_dictionary(path)
        except BaseException as error:
            errors.append(error)
    worker = threading.Thread(target=read, daemon=True)
    worker.start()
    worker.join(3)
    completed = not worker.is_alive()
    if not completed:
        descriptor = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        os.close(descriptor)
        worker.join(3)
    assert completed and not worker.is_alive()
    assert len(errors) == 1 and isinstance(errors[0], ValueError)
    assert len(opened) == 1 and opened[0].closed and path.is_fifo()


def test_late_ancestor_link_cannot_hide_behind_unchanged_leaf_and_parent(tmp_path):
    assert os.name == 'posix'
    directory = tmp_path / 'source'
    nested = directory / 'nested'
    nested.mkdir(parents=True)
    path = nested / 'words.dic'
    path.write_bytes(b'cat=kitten\n')
    observed = []
    formats.read_dictionary(path, cancelled=lambda: observed.append(True) and False)
    count = len(observed)
    calls = []
    moved = tmp_path / 'moved'
    def replace_ancestor():
        calls.append(True)
        if len(calls) == count:
            directory.rename(moved)
            directory.symlink_to(moved, target_is_directory=True)
        return False
    with pytest.raises(ValueError, match='links'):
        formats.read_dictionary(path, cancelled=replace_ancestor)
    assert (moved / 'nested' / 'words.dic').read_bytes() == b'cat=kitten\n'
