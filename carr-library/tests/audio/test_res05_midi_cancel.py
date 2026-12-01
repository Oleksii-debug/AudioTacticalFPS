"""RES-05: observe cancellation before and during MIDI scratch generation."""
import pytest
from carr_library.audio import music as m


def write(path, cancelled=lambda: False, **kwargs):
    settings = dict(frames=8000, sample_rate=8000, mood='calm',
                    tempo=90, seed=12, cancelled=cancelled)
    settings.update(kwargs)
    m._write_midi(path, **settings)


def test_cancel_before_open(tmp_path):
    path = tmp_path / 'score.mid'
    with pytest.raises(InterruptedError):
        write(path, lambda: True)
    assert not path.exists()


def test_cancel_during_composition(tmp_path, monkeypatch):
    flag = False
    original = m._notes_for_bars

    def compose(*args, **kwargs):
        nonlocal flag
        result = original(*args, **kwargs)
        flag = True
        return result

    monkeypatch.setattr(m, '_notes_for_bars', compose)
    with pytest.raises(InterruptedError):
        write(tmp_path / 'score.mid', lambda: flag)


def test_cancel_during_fsync(tmp_path, monkeypatch):
    flag = False
    original = m.os.fsync

    def sync(fd):
        nonlocal flag
        original(fd)
        flag = True

    monkeypatch.setattr(m.os, 'fsync', sync)
    with pytest.raises(InterruptedError):
        write(tmp_path / 'score.mid', lambda: flag)


def test_existing_file_not_overwritten(tmp_path):
    path = tmp_path / 'score.mid'
    path.write_bytes(b'original')
    with pytest.raises(FileExistsError):
        write(path)
    assert path.read_bytes() == b'original'


@pytest.mark.parametrize('meter', ['3/4', '4/4', '6/8'])
@pytest.mark.parametrize('tempo', [30, 91.25, 240])
def test_midi_roundtrip(tmp_path, meter, tempo):
    mido = pytest.importorskip('mido')
    direction = m.MusicDirection(meter=meter, instrumentation='strings',
                                 key='Bb', mode='minor')
    first = tmp_path / 'Музика.mid'
    second = tmp_path / 'Повтор.mid'
    args = dict(frames=8000 * 31 + 123, sample_rate=8000,
                tempo=tempo, direction=direction)
    write(first, **args)
    write(second, **args)
    assert first.read_bytes() == second.read_bytes()
    midi = mido.MidiFile(first)
    assert midi.type == 0 and midi.ticks_per_beat == 480
    assert abs(midi.length - args['frames'] / 8000) <= 60 / tempo / 480 + 0.001
    assert [event.program for event in midi.tracks[0]
            if event.type == 'program_change'] == [48, 48]
    assert all(event.time >= 0 for event in midi.tracks[0])
