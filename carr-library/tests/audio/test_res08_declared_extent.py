import struct
import wave

import pytest
from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioError


def header(kind, extent):
    if kind == 'riff':
        return b'RIFF' + struct.pack('<I', extent) + b'WAVE'
    if kind == 'rifx':
        return b'RIFX' + struct.pack('>I', extent) + b'WAVE'
    if kind in ('rf64', 'bw64'):
        return kind.upper().encode() + b'\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, extent, 4, 2, 0)
    return b'FORM' + struct.pack('>I', extent) + (b'AIFF' if kind == 'aiff' else b'AIFC')


@pytest.mark.parametrize('kind', ['riff', 'rifx', 'rf64', 'bw64', 'aiff', 'aifc'])
@pytest.mark.parametrize('truncated', [False, True])
def test_known_extent_is_checked_without_consuming_reader(tmp_path, kind, truncated):
    container = 'aiff' if kind.startswith('aif') else 'wav'
    path = tmp_path / 'record.media'
    path.write_bytes(header(kind, 80 if truncated else 40).ljust(48, b'\0'))
    before = path.read_bytes()
    with path.open('rb') as stream:
        stream.seek(7)
        if truncated:
            with pytest.raises(AudioError, match='declared media container is truncated'):
                worker.check_declared_extent(stream, container)
        else:
            worker.check_declared_extent(stream, container)
        assert stream.tell() == 7
    assert path.read_bytes() == before


@pytest.mark.parametrize('kind', ['riff', 'rifx', 'rf64', 'bw64', 'aiff', 'aifc'])
@pytest.mark.parametrize('unknown', [0, -1])
def test_unknown_streaming_extent_does_not_invent_a_size(tmp_path, kind, unknown):
    container = 'aiff' if kind.startswith('aif') else 'wav'
    value = 0 if unknown == 0 else (2**64 - 1 if kind in ('rf64', 'bw64') else 2**32 - 1)
    path = tmp_path / 'stream.media'
    path.write_bytes(header(kind, value).ljust(48, b'\0'))
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, container)
        assert stream.tell() == 0


def test_real_pcm_wave_aligned_truncation(tmp_path):
    path = tmp_path / 'Запис.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((2, 2, 48000, 0, 'NONE', ''))
        out.writeframes(b'\x11\x22\x33\x44' * 48000)
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, 'wav')
    complete = path.read_bytes()
    path.write_bytes(complete[:-4 * 12000])
    with path.open('rb') as stream:
        with pytest.raises(AudioError, match='declared media container is truncated'):
            worker.check_declared_extent(stream, 'wav')
    assert path.read_bytes() == complete[:-4 * 12000]


def test_other_container_not_interpreted_as_riff(tmp_path):
    path = tmp_path / 'other.media'
    path.write_bytes(header('riff', 100000))
    with path.open('rb') as stream:
        worker.check_declared_extent(stream, 'flac')
        assert stream.tell() == 0


def flac_header(rate, frames):
    return b'fLaC\x80\x00\x00\x22' + b'\0' * 10 + ((rate << 44) | frames).to_bytes(8, 'big') + b'\0' * 16


@pytest.mark.parametrize('rate,frames', [(8000, 1), (44100, 48001), (192000, 2**35 + 17), (48000, 0)])
def test_flac_streaminfo_frame_extent(tmp_path, rate, frames):
    path = tmp_path / 'record.flac'
    path.write_bytes(flac_header(rate, frames))
    with path.open('rb') as stream:
        stream.seek(5)
        assert worker.check_declared_extent(stream, 'flac') == ((rate, frames) if frames else None)
        assert stream.tell() == 5


@pytest.mark.parametrize('payload', [b'fLaC', b'fLaC\x81\0\0\x22' + b'\0' * 34, flac_header(0, 10)])
def test_invalid_native_flac_streaminfo(tmp_path, payload):
    path = tmp_path / 'bad.flac'
    path.write_bytes(payload)
    with path.open('rb') as stream:
        with pytest.raises(AudioError, match='Local audio worker failed'):
            worker.check_declared_extent(stream, 'flac')


@pytest.mark.parametrize('observed,passes', [(None, False), (0, False), (1.000021, True), (1.0, False), (1.000042, False)])
def test_flac_extent_rejects_missing_or_wrong_final_progress(monkeypatch, observed, passes):
    from types import SimpleNamespace
    monkeypatch.setattr(worker, 'input_options', lambda fmt: ['-f', fmt])
    def run(command, *, cancelled, budget, progress):
        assert command[-3:] == ['-f', 'null', '-']
        assert command[command.index('-map')+1] == '0:3'
        if observed is not None:
            progress(observed)
    monkeypatch.setattr(worker, '_run', run)
    kwargs = dict(cancelled=lambda: False, budget=SimpleNamespace(threads=1))
    if passes:
        worker.verify_flac_extent(['ffmpeg'], 'in.flac', 3, (48000, 48001), **kwargs)
    else:
        with pytest.raises(AudioError, match='declared frame count'):
            worker.verify_flac_extent(['ffmpeg'], 'in.flac', 3, (48000, 48001), **kwargs)


def test_flac_extent_honors_cancel_after_decode(monkeypatch):
    from types import SimpleNamespace
    stop = [False]
    monkeypatch.setattr(worker, 'input_options', lambda fmt: ['-f', fmt])
    def run(command, *, cancelled, budget, progress):
        progress(1)
        stop[0] = True
    monkeypatch.setattr(worker, '_run', run)
    with pytest.raises(InterruptedError):
        worker.verify_flac_extent(['ffmpeg'], 'in.flac', 0, (48000, 48000),
                                  cancelled=lambda: stop[0], budget=SimpleNamespace(threads=1))


def test_flac_precancel_and_unknown_extent_do_not_launch(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(worker, '_run', lambda *a, **k: pytest.fail('unexpected launch'))
    budget = SimpleNamespace(threads=1)
    worker.verify_flac_extent(['ffmpeg'], 'in.flac', 0, None, cancelled=lambda: False, budget=budget)
    with pytest.raises(InterruptedError):
        worker.verify_flac_extent(['ffmpeg'], 'in.flac', 0, (48000, 48000),
                                  cancelled=lambda: True, budget=budget)
