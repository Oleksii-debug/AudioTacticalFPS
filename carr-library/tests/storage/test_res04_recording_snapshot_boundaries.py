"""Recording snapshot cancellation and nested-inventory limits, without devices."""
import pytest
from carr_library.audio import recording_backup as m


@pytest.mark.parametrize('which', ['inventory', 'guard'])
def test_stop_after_absent_directory_check(tmp_path, monkeypatch, which):
    stopped = False
    actual = m.optional_present

    def absent(path):
        nonlocal stopped
        result = actual(path)
        if path == tmp_path / m.DIRECTORY:
            stopped = True
        return result

    monkeypatch.setattr(m, 'optional_present', absent)
    with pytest.raises(InterruptedError):
        if which == 'inventory':
            m.state_paths(tmp_path, cancelled=lambda: stopped)
        else:
            with m.snapshot_guard(tmp_path, cancelled=lambda: stopped):
                pytest.fail('A cancelled empty snapshot acquired its guard.')
    assert not (tmp_path / m.DIRECTORY).exists()


def test_initial_cancel_absent_directory(tmp_path):
    with pytest.raises(InterruptedError):
        m.state_paths(tmp_path, cancelled=lambda: True)


def test_cancel_before_lock_creation(tmp_path, monkeypatch):
    directory = tmp_path / m.DIRECTORY
    directory.mkdir(parents=True)
    stopped = False
    actual = m.optional_present

    def present(path):
        nonlocal stopped
        result = actual(path)
        if path.name == '.recording.lock':
            stopped = True
        return result

    monkeypatch.setattr(m, 'optional_present', present)
    with pytest.raises(InterruptedError):
        with m.snapshot_guard(tmp_path, cancelled=lambda: stopped):
            pytest.fail('A cancelled operation entered the recording guard.')
    assert not (directory / '.recording.lock').exists()


@pytest.mark.parametrize('limit', ['MAX_FILES', 'MAX_SNAPSHOT_BYTES'])
def test_nested_stage_stops_at_first_excess(tmp_path, monkeypatch, limit):
    directory = tmp_path / m.DIRECTORY / '.pending-recording-abcdefgh'
    directory.mkdir(parents=True)
    for i in range(8):
        (directory / f'segment-{i:03d}.wav').write_bytes(b'x')
    monkeypatch.setattr(m, limit, 2)
    reads = []
    actual = m.regular

    def regular(path, **kwargs):
        if path.suffix == '.wav':
            reads.append(path)
        return actual(path, **kwargs)

    monkeypatch.setattr(m, 'regular', regular)
    with pytest.raises(ValueError, match='snapshot count or byte allowance'):
        m.state_paths(tmp_path)
    assert len(reads) == 3
    assert len(list(directory.iterdir())) == 8
    assert all(path.read_bytes() == b'x' for path in directory.iterdir())


def test_valid_stage_and_lock_retry(tmp_path):
    from filelock import FileLock

    directory = tmp_path / m.DIRECTORY / '.pending-recording-abcdefgh'
    directory.mkdir(parents=True)
    audio = directory / 'capture.wav'
    audio.write_bytes(b'')
    assert m.state_paths(tmp_path) == (audio,)
    with FileLock(directory.parent / '.recording.lock', timeout=0):
        with pytest.raises(RuntimeError, match='active'):
            with m.snapshot_guard(tmp_path):
                pytest.fail('A second snapshot acquired an active guard.')
    with m.snapshot_guard(tmp_path):
        pass
    assert audio.read_bytes() == b''
