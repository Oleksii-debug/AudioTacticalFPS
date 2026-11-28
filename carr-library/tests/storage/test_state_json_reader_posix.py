"""Native POSIX file substitution and descriptor settlement at JSON admission."""
import os
import threading

import pytest

from carr_library.audio import jobs


def test_real_fifo_substitution_cannot_block_or_reach_json_decode(tmp_path, monkeypatch):
    assert os.name == "posix", "Select this native capability only on POSIX."
    path = tmp_path / "state.json"
    path.write_bytes(b'{"before":1}')
    real_open = jobs._open_json_file
    streams, failures = [], []

    def substitute(selected):
        assert selected == path
        path.unlink()
        os.mkfifo(path)
        stream = real_open(selected)
        streams.append(stream)
        return stream

    def decode_forbidden(*args, **kwargs):
        pytest.fail("A substituted FIFO reached the JSON decoder.")

    monkeypatch.setattr(jobs, "_open_json_file", substitute)
    monkeypatch.setattr(jobs.json, "loads", decode_forbidden)

    def read():
        try:
            jobs.read_json(path)
        except BaseException as error:
            failures.append(error)

    owner = threading.Thread(target=read, daemon=True)
    owner.start()
    owner.join(3)
    completed = not owner.is_alive()
    if not completed:
        # A failing negative implementation must not leave its reader retained.
        descriptor = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        os.close(descriptor)
        owner.join(3)
    assert completed, "A replaced FIFO blocked the current JSON reader."
    assert not owner.is_alive()
    assert len(failures) == 1 and isinstance(failures[0], ValueError)
    assert "regular" in str(failures[0])
    assert len(streams) == 1 and streams[0].closed
    assert path.is_fifo()


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_opened_descriptor_is_closed_if_stream_ownership_transfer_fails(
        tmp_path, monkeypatch, failure):
    assert os.name == "posix", "Select this native capability only on POSIX."
    path = tmp_path / "state.json"
    original = b'{"unchanged":1}'
    path.write_bytes(original)
    observed = []
    thrown = failure("authored fdopen interruption")

    def interrupted(descriptor, mode):
        assert mode == "rb"
        assert not os.get_inheritable(descriptor)
        assert os.fstat(descriptor).st_ino == path.stat().st_ino
        observed.append(descriptor)
        raise thrown

    monkeypatch.setattr(jobs.os, "fdopen", interrupted)
    with pytest.raises(failure) as result:
        jobs._open_json_file(path)
    assert result.value is thrown and len(observed) == 1
    with pytest.raises(OSError):
        os.fstat(observed[0])
    assert path.read_bytes() == original
