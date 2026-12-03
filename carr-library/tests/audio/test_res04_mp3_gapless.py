"""Real encode/decode regression for FFmpeg's split low-rate encoder delay.

On older FFmpeg the controlled fault changes only the delay tag to the exact
native 9.1 failure shape. Audio packets, padding and the original WAV remain
real encoder output. Native runs also execute the existing unchanged 46-frame
boundary matrix against their actual encoder without injecting this fault.
"""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from carr_library.audio import ffmpeg as audio, media_worker, mp3_gapless, production
from carr_library.audio.media_types import ConversionPreset
from tests.audio.test_media_conversion import environment, prepared
from tests.audio.test_publication import _export, rendered
from tests.audio.test_res04_dsp_cache_convergence import SpeechFixture
from tests.audio.test_res04_mp3_boundary import decode, pcm


@pytest.fixture
def binary():
    value = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    assert value and Path(value).is_file(), 'This regression requires the selected real FFmpeg.'
    return Path(value).absolute()


def layout(raw):
    """Locate fixed fields in these generated FFmpeg fixtures only."""
    start = 0
    if raw.startswith(b'ID3'):
        start = 10 + sum(value << shift for value, shift in zip(raw[6:10], (21, 14, 7, 0)))
    header = int.from_bytes(raw[start:start + 4], 'big')
    version, mono = (header >> 19) & 3, (header >> 6) & 3 == 3
    xing = start + 4 + ((17 if mono else 32) if version == 3 else (9 if mono else 17))
    assert raw[xing:xing + 4] in (b'Xing', b'Info')
    rate = (44100, 48000, 32000)[(header >> 10) & 3] // (1 if version == 3 else 2 if version == 2 else 4)
    table = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
             if version == 3 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
    size = (144000 if version == 3 else 72000) * table[(header >> 12) & 15] // rate + ((header >> 9) & 1)
    return start, size, xing, xing + 141, xing + 154


def tag_crc(raw):
    start, size, _, _, crc = layout(raw)
    data = bytearray(raw[start:start + min(190, size)]).ljust(190, b'\0')
    for index in range(crc - start, min(crc - start + 2, 190)):
        data[index] = 0
    table = []
    for byte in range(256):
        value = byte
        for _ in range(8):
            value = (value >> 1) ^ (0xA001 if value & 1 else 0)
        table.append(value)
    result = 0
    for value in data:
        result = (result >> 8) ^ table[(result ^ value) & 255]
    return result


def set_delay(path, delay):
    raw = bytearray(path.read_bytes())
    _, _, _, packed, crc = layout(raw)
    # Verify the independently generated encoder CRC before changing its tag.
    assert int.from_bytes(raw[crc:crc + 2], 'big') == tag_crc(raw)
    padding = int.from_bytes(raw[packed:packed + 3], 'big') & 4095
    raw[packed:packed + 3] = ((delay << 12) | padding).to_bytes(3, 'big')
    raw[crc:crc + 2] = tag_crc(raw).to_bytes(2, 'big')
    path.write_bytes(raw)
    return bytes(raw)


def encoded(tmp_path, binary, *, rate=22050, channels=1, bitrate=192, frames=529):
    source, target = tmp_path / 'original.wav', tmp_path / 'encoded.mp3'
    pcm(source, rate, channels, frames)
    subprocess.run([str(binary), '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-f', 'wav', '-i', str(source), '-map', '0:a:0', '-c:a', 'libmp3lame',
        '-b:a', f'{bitrate}k', '-f', 'mp3', '-n', str(target)],
        check=True, capture_output=True, timeout=30)
    return source, target


def inject_split_delay(monkeypatch, module, name):
    actual = getattr(module, name)
    observations = []

    def encode_then_split(*args, **kwargs):
        result = actual(*args, **kwargs)
        arguments = args[1] if name == 'run_ffmpeg' else args[0]
        if 'libmp3lame' in arguments:
            path = Path(arguments[-1])
            observations.append((path, set_delay(path, 47)))
        return result

    monkeypatch.setattr(module, name, encode_then_split)
    return observations


@pytest.mark.parametrize('rate', [8000, 22050, 24000])
@pytest.mark.parametrize('channels', [1, 2])
def test_real_transcode_corrects_split_delay_before_publication(tmp_path, binary, monkeypatch, rate, channels):
    source = tmp_path / 'source.wav'
    pcm(source, rate, channels, 529)
    original = source.read_bytes()
    attempts = inject_split_delay(monkeypatch, audio, 'run_ffmpeg')
    output = tmp_path / 'listening.mp3'
    audio.transcode(source, output, ffmpeg=binary, format='mp3')
    assert len(attempts) == 1
    damaged = tmp_path / 'controlled-damaged.mp3'
    damaged.write_bytes(attempts[0][1])
    assert len(decode(binary, damaged, 'mp3')) // (channels * 2) - 529 == 529
    assert 0 <= len(decode(binary, output, 'mp3')) // (channels * 2) - 529 <= 46
    before, after = damaged.read_bytes(), output.read_bytes()
    _, _, _, packed, crc = layout(before)
    permitted = set(range(packed, packed + 3)) | set(range(crc, crc + 2))
    assert len(before) == len(after)
    assert {index for index, (a, b) in enumerate(zip(before, after)) if a != b} <= permitted
    assert int.from_bytes(after[crc:crc + 2], 'big') == tag_crc(after)
    assert source.read_bytes() == original


@pytest.mark.parametrize('rate,bitrate', [(22050, 32), (24000, 32)])
@pytest.mark.parametrize('channels', [1, 2])
def test_short_first_frame_uses_encoder_zero_padding_for_crc(tmp_path, binary, rate, bitrate, channels):
    source, target = encoded(tmp_path, binary, rate=rate, channels=channels, bitrate=bitrate)
    original = source.read_bytes()
    set_delay(target, 47)
    assert mp3_gapless.correct_ffmpeg_mp3_delay(target, expected_rate=rate,
        expected_channels=channels, expected_frames=529)
    assert 0 <= len(decode(binary, target, 'mp3')) // (channels * 2) - 529 <= 46
    raw = target.read_bytes()
    _, _, _, _, crc = layout(raw)
    assert int.from_bytes(raw[crc:crc + 2], 'big') == tag_crc(raw)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target)
    assert target.read_bytes() == raw
    assert source.read_bytes() == original


@pytest.mark.parametrize('rate', [8000, 22050, 44100, 48000])
def test_correct_delay_and_mpeg1_are_byte_identical_no_ops(tmp_path, binary, monkeypatch, rate):
    _, target = encoded(tmp_path, binary, rate=rate)
    original = set_delay(target, 576)
    stamp = target.stat().st_mtime_ns
    actual_open = os.open
    def no_writer(path, flags, *args, **kwargs):
        assert not flags & (os.O_WRONLY | os.O_RDWR)
        return actual_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(mp3_gapless.os, 'open', no_writer)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target)
    assert target.read_bytes() == original and target.stat().st_mtime_ns == stamp


@pytest.mark.parametrize('damage', ['id3-extent', 'id3-size', 'protected', 'frame-extent',
    'flags', 'encoder', 'declared-bytes', 'frame-count', 'crc', 'rate', 'channels', 'frames'])
def test_malformed_or_unbound_gapless_header_is_refused_without_writing(tmp_path, binary, damage):
    _, target = encoded(tmp_path, binary)
    raw = bytearray(set_delay(target, 47))
    start, size, xing, packed, crc = layout(raw)
    kwargs = dict(expected_rate=22050, expected_channels=1, expected_frames=529)
    if damage == 'id3-extent':
        raw[6:10] = b'\x7f' * 4
    elif damage == 'id3-size':
        raw[6] |= 128
    elif damage == 'protected':
        raw[start + 1] &= 0xfe
    elif damage == 'frame-extent':
        del raw[start + size - 1:]
    elif damage == 'flags':
        raw[xing + 7] = 7
    elif damage == 'encoder':
        raw[xing + 120:xing + 124] = b'else'
    elif damage == 'declared-bytes':
        raw[xing + 12:xing + 16] = (len(raw) + 1).to_bytes(4, 'big')
    elif damage == 'frame-count':
        raw[xing + 8:xing + 12] = b'\0' * 4
    elif damage == 'crc':
        raw[crc] ^= 1
    else:
        kwargs['expected_' + damage] += 500 if damage != 'channels' else 1
    target.write_bytes(raw)
    with pytest.raises(ValueError, match='gapless header'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target, **kwargs)
    assert target.read_bytes() == raw


def test_hardlink_output_is_refused_without_touching_either_name(tmp_path, binary):
    _, target = encoded(tmp_path, binary)
    original = set_delay(target, 47)
    alias = tmp_path / 'alias.mp3'
    os.link(target, alias)
    with pytest.raises(ValueError, match='hard-link'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target)
    assert target.read_bytes() == alias.read_bytes() == original


def test_replacement_at_writable_open_does_not_modify_substituted_file(tmp_path, binary, monkeypatch):
    _, target = encoded(tmp_path, binary)
    original = set_delay(target, 47)
    victim = tmp_path / 'unrelated.mp3'
    victim.write_bytes(original)
    actual_open = os.open
    def replace_at_open(path, flags, *args, **kwargs):
        if flags & os.O_RDWR:
            target.unlink()
            os.link(victim, target)
        return actual_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(mp3_gapless.os, 'open', replace_at_open)
    with pytest.raises(RuntimeError, match='changed while opening'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target)
    assert target.read_bytes() == victim.read_bytes() == original


def test_cancel_at_prewrite_boundary_closes_descriptor_without_editing(tmp_path, binary):
    _, target = encoded(tmp_path, binary)
    original = set_delay(target, 47)
    calls = 0
    def check():
        nonlocal calls
        calls += 1
        if calls == 4:
            raise InterruptedError('Stopped before writing')
    with pytest.raises(InterruptedError, match='before writing'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target, check=check)
    assert target.read_bytes() == original
    with target.open('r+b') as stream:
        assert stream.read() == original


@pytest.mark.parametrize('mutation', ['header', 'payload', 'hardlink'])
def test_prewrite_callback_cannot_rebind_the_admitted_output(tmp_path, binary, monkeypatch, mutation):
    _, target = encoded(tmp_path, binary)
    original = set_delay(target, 47)
    start, size, xing, _, _ = layout(original)
    calls, changed = 0, []
    before_time = target.stat()
    native_change = [1]
    if mutation == 'payload':
        # Model Windows birth-time identity: restoring mtime is insufficient;
        # the existing native change-time query must still reject the edit.
        real_identity = mp3_gapless.file_identity
        creation_time = real_identity(before_time)[4]
        monkeypatch.setattr(mp3_gapless, 'file_identity',
            lambda info: (*real_identity(info)[:4], creation_time))
        monkeypatch.setattr(mp3_gapless, 'stream_change_time', lambda stream: native_change[0])
    def check():
        nonlocal calls
        calls += 1
        if calls == 4:
            if mutation == 'hardlink':
                os.link(target, tmp_path / 'new-alias.mp3')
            else:
                offset = xing + 27 if mutation == 'header' else start + size + 12
                with target.open('r+b') as stream:
                    stream.seek(offset)
                    stream.write(bytes([original[offset] ^ 1]))
                if mutation == 'payload':
                    os.utime(target, ns=(before_time.st_atime_ns, before_time.st_mtime_ns))
                    native_change[0] += 1
            changed.append(target.read_bytes())
    with pytest.raises((RuntimeError, PermissionError)) as refused:
        mp3_gapless.correct_ffmpeg_mp3_delay(target, check=check)
    if isinstance(refused.value, PermissionError):
        assert refused.value.filename == str(target) and not changed
        assert target.read_bytes() == original
    else:
        assert 'changed before' in str(refused.value) and len(changed) == 1
        assert target.read_bytes() == changed[0]


def test_media_converter_corrects_before_actual_decode_and_receipt(environment, tmp_path, monkeypatch):
    _, service, source, broker = environment
    original = source.read_bytes()
    attempts = inject_split_delay(monkeypatch, media_worker, '_run')
    job_id = prepared(environment, preset=ConversionPreset(format='mp3', sample_rate=24000,
        channels=1, bitrate_kbps=64))
    assert service.run(job_id)['completed'] == 1
    result = service.verify(job_id)['outputs'][0]
    assert len(attempts) == 1 and 0 <= result['decoded_frames'] - 4800 <= 46
    output = service.root / job_id / 'results/000001' / result['path']
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    assert source.read_bytes() == original and broker.snapshot()['leases'] == []


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
def test_publication_corrects_before_packaged_audio_duration_and_digest(rendered, tmp_path, monkeypatch, kind):
    _, studio, _, service, result = rendered
    source = Path(result['output'])
    original = source.read_bytes()
    frames = audio.wav_info(source).frames
    attempts = inject_split_delay(monkeypatch, audio, 'run_ffmpeg')
    target = tmp_path / ('book.epub' if kind == 'epub' else 'book.zip')
    record = _export(service, result, target, kind)
    assert record['status'] == 'complete' and len(attempts) == 1
    from carr_library.audio import publishing
    from carr_library.audio.daisy import inspect_daisy
    proof = (publishing.inspect_epub if kind == 'epub' else inspect_daisy)(target)
    assert 0 <= proof['audio']['decoded_frames'] - (frames + 1) <= 46
    assert source.read_bytes() == original


@pytest.mark.parametrize('format,rate,changed', [
    ('mp3', 8000, True), ('mp3', 48000, True), ('mp3', 96000, False),
    ('wav', 8000, False), ('flac', 8000, False)])
def test_only_affected_completed_exports_change_identity_without_resynthesis(tmp_path, binary, monkeypatch, format, rate, changed):
    plan = production.parse_script(f'[output format={format} sample_rate={rate} stems=false]\nAffected.',
                                   voice='local:fixture')
    engine = SpeechFixture()
    current = audio.mp3_gapless_cache_identity
    # The previously shipped identity changed low-rate exports only.
    monkeypatch.setattr(audio, 'mp3_gapless_cache_identity', lambda format, rate:
                        {'mp3_gapless_revision': 1} if format == 'mp3' and rate < 32000 else {})
    previous = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    previous_bytes = Path(previous['output']).read_bytes()
    chunks = {path.name: sha256(path.read_bytes()).hexdigest() for path in (tmp_path / 'cache').glob('*.wav')}
    assert engine.calls == ['Affected.'] and chunks
    monkeypatch.setattr(audio, 'mp3_gapless_cache_identity', current)
    renewed = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert (renewed['run_key'] != previous['run_key']) is changed
    assert engine.calls == ['Affected.']
    assert {path.name: sha256(path.read_bytes()).hexdigest() for path in (tmp_path / 'cache').glob('*.wav')} == chunks
    assert Path(previous['output']).read_bytes() == previous_bytes
    repeated = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert repeated['run_key'] == renewed['run_key'] and engine.calls == ['Affected.']


def capped_terminal_tag(path):
    """Keep real audio packets; reproduce only the old muxer's bounded tag."""
    raw = bytearray(set_delay(path, 576))
    start, _, _, packed, crc = layout(raw)
    frame_samples = 1152 if (int.from_bytes(raw[start:start + 4], 'big') >> 19) & 3 == 3 else 576
    raw[packed:packed + 3] = ((576 << 12) | (frame_samples + 529)).to_bytes(3, 'big')
    raw[crc:crc + 2] = tag_crc(raw).to_bytes(2, 'big')
    path.write_bytes(raw)
    return bytes(raw)


@pytest.mark.parametrize('rate,frames', [
    (24000, 421057), (24000, 421093), (24000, 421102),
    (48000, 842113), (48000, 842149), (48000, 842158)])
@pytest.mark.parametrize('channels', [1, 2])
def test_real_long_mp3_matches_pcm_at_terminal_split_lengths(tmp_path, binary, rate, frames, channels):
    source, output = tmp_path / 'master.wav', tmp_path / 'listening.mp3'
    pcm(source, rate, channels, frames)
    before = sha256(source.read_bytes()).hexdigest()
    audio.transcode(source, output, ffmpeg=binary, format='mp3')
    assert len(decode(binary, output, 'mp3')) == frames * channels * 2
    assert sha256(source.read_bytes()).hexdigest() == before


@pytest.mark.parametrize('rate', [8000, 24000, 48000])
@pytest.mark.parametrize('channels', [1, 2])
def test_capped_terminal_padding_repairs_only_bound_tag_bytes(tmp_path, binary, rate, channels):
    frame_samples = 1152 if rate >= 32000 else 576
    frames = frame_samples + 37
    source, target = encoded(tmp_path, binary, rate=rate, channels=channels, frames=frames)
    source_before = source.read_bytes()
    before = capped_terminal_tag(target)
    assert len(decode(binary, target, 'mp3')) // (channels * 2) == frames + 10
    assert mp3_gapless.correct_ffmpeg_mp3_delay(target, expected_rate=rate,
        expected_channels=channels, expected_frames=frames)
    after = target.read_bytes()
    _, _, _, packed, crc = layout(after)
    permitted = set(range(packed, packed + 3)) | set(range(crc, crc + 2))
    assert len(before) == len(after)
    assert {i for i, (a, b) in enumerate(zip(before, after)) if a != b} <= permitted
    assert int.from_bytes(after[crc:crc + 2], 'big') == tag_crc(after)
    assert len(decode(binary, target, 'mp3')) == frames * channels * 2
    stamp = target.stat().st_mtime_ns
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target, expected_rate=rate,
        expected_channels=channels, expected_frames=frames)
    assert target.read_bytes() == after and target.stat().st_mtime_ns == stamp
    assert source.read_bytes() == source_before


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('missing', ['rate', 'channels', 'frames'])
def test_terminal_padding_requires_complete_exact_geometry_without_writing(tmp_path, binary, monkeypatch, rate, missing):
    frames = (1152 if rate >= 32000 else 576) + 37
    _, target = encoded(tmp_path, binary, rate=rate, frames=frames)
    original = capped_terminal_tag(target)
    kwargs = dict(expected_rate=rate, expected_channels=1, expected_frames=frames)
    kwargs['expected_' + missing] = None
    actual_open = os.open
    def no_writer(path, flags, *args, **settings):
        assert not flags & (os.O_WRONLY | os.O_RDWR)
        return actual_open(path, flags, *args, **settings)
    monkeypatch.setattr(mp3_gapless.os, 'open', no_writer)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target, **kwargs)
    assert target.read_bytes() == original


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('damage', ['declared-bytes', 'frame-count', 'crc', 'rate', 'channels', 'frames'])
def test_capped_terminal_padding_rejects_malformed_or_unbound_tag_without_writing(tmp_path, binary, rate, damage):
    frames = (1152 if rate >= 32000 else 576) + 37
    _, target = encoded(tmp_path, binary, rate=rate, frames=frames)
    raw = bytearray(capped_terminal_tag(target))
    _, _, xing, _, crc = layout(raw)
    kwargs = dict(expected_rate=rate, expected_channels=1, expected_frames=frames)
    if damage == 'declared-bytes':
        raw[xing + 12:xing + 16] = (len(raw) + 1).to_bytes(4, 'big')
    elif damage == 'frame-count':
        raw[xing + 8:xing + 12] = b'\0' * 4
    elif damage == 'crc':
        raw[crc] ^= 1
    else:
        kwargs['expected_' + damage] += 500 if damage != 'channels' else 1
    target.write_bytes(raw)
    with pytest.raises(ValueError, match='gapless header'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target, **kwargs)
    assert target.read_bytes() == raw


@pytest.mark.parametrize('rate', [24000, 48000])
@pytest.mark.parametrize('shape', ['different-delay', 'different-padding', 'already-exact'])
def test_unrecognized_terminal_shape_is_byte_identical(tmp_path, binary, monkeypatch, rate, shape):
    frames = (1152 if rate >= 32000 else 576) + 37
    _, target = encoded(tmp_path, binary, rate=rate, frames=frames)
    raw = bytearray(capped_terminal_tag(target))
    _, _, _, packed, crc = layout(raw)
    value = int.from_bytes(raw[packed:packed + 3], 'big')
    if shape == 'different-delay':
        value = (575 << 12) | (value & 4095)
    elif shape == 'different-padding':
        value -= 1
    else:
        frames += 10
    raw[packed:packed + 3] = value.to_bytes(3, 'big')
    raw[crc:crc + 2] = tag_crc(raw).to_bytes(2, 'big')
    target.write_bytes(raw)
    stamp = target.stat().st_mtime_ns
    actual_open = os.open
    def no_writer(path, flags, *args, **settings):
        assert not flags & (os.O_WRONLY | os.O_RDWR)
        return actual_open(path, flags, *args, **settings)
    monkeypatch.setattr(mp3_gapless.os, 'open', no_writer)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target, expected_rate=rate,
        expected_channels=1, expected_frames=frames)
    assert target.read_bytes() == raw and target.stat().st_mtime_ns == stamp


@pytest.mark.parametrize('rate', [8000, 24000])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('frames', [1, 37, 46])
def test_short_low_rate_terminal_overlap_is_validated_without_writing(tmp_path, binary, monkeypatch, rate, channels, frames):
    source, target = encoded(tmp_path, binary, rate=rate, channels=channels, frames=frames)
    source_before = source.read_bytes()
    original = capped_terminal_tag(target)
    assert len(decode(binary, target, 'mp3')) // (channels * 2) == 47
    stamp = target.stat().st_mtime_ns
    actual_open = os.open
    def no_writer(path, flags, *args, **settings):
        assert not flags & (os.O_WRONLY | os.O_RDWR)
        return actual_open(path, flags, *args, **settings)
    monkeypatch.setattr(mp3_gapless.os, 'open', no_writer)
    assert not mp3_gapless.correct_ffmpeg_mp3_delay(target, expected_rate=rate,
        expected_channels=channels, expected_frames=frames)
    assert target.read_bytes() == original and target.stat().st_mtime_ns == stamp
    assert source.read_bytes() == source_before
    # Compatibility is reached only after the same header/count/CRC checks.
    damaged = bytearray(original)
    _, _, _, _, crc = layout(damaged)
    damaged[crc] ^= 1
    target.write_bytes(damaged)
    with pytest.raises(ValueError, match='gapless header'):
        mp3_gapless.correct_ffmpeg_mp3_delay(target, expected_rate=rate,
            expected_channels=channels, expected_frames=frames)
    assert target.read_bytes() == damaged
