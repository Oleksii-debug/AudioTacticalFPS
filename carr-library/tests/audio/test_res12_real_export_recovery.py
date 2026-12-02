"""Exercise the actual encoder at the export/publication recovery boundary."""
import errno
from hashlib import sha256
import os
from pathlib import Path
import shutil
import struct
import subprocess
import wave

import pytest
from carr_library.audio import ffmpeg, jobs


@pytest.fixture
def encoder():
    selected = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not selected or not Path(selected).is_file():
        pytest.skip('Requires a real local FFmpeg executable.')
    return Path(selected).absolute()


def _source(path, *, repeats=1):
    pcm = b''.join(struct.pack('<h', 3000 if n % 120 < 60 else -3000)
                   for n in range(4800)) * repeats
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
    return pcm


def _decode(binary, path):
    result = subprocess.run([str(binary), '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-protocol_whitelist', 'file', '-i', str(path), '-map', '0:a:0',
        '-f', 's16le', '-acodec', 'pcm_s16le', '-'],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    return result.stdout


@pytest.mark.parametrize('format', ['flac', 'aiff', 'opus'])
@pytest.mark.parametrize('boundary', ['stop-after-encode', 'competing-output', 'sync-after-commit'])
def test_actual_export_recovery_does_not_replace_or_repeat_committed_output(
        tmp_path, monkeypatch, encoder, format, boundary):
    source = tmp_path / 'вхід.wav'
    expected_pcm = _source(source)
    source_digest = sha256(source.read_bytes()).hexdigest()
    output = tmp_path / ('результат.' + format)
    other = tmp_path / 'unrelated.txt'
    other.write_bytes(b'other writer')
    calls = []
    stopped = False
    original_encode, original_sync = ffmpeg.run_ffmpeg, jobs._sync_directory
    def encode(*args, **kwargs):
        nonlocal stopped
        result = original_encode(*args, **kwargs)
        calls.append(1)
        if len(calls) == 1:
            if boundary == 'stop-after-encode':
                stopped = True
            elif boundary == 'competing-output':
                output.write_bytes(b'competing writer')
        return result
    def sync(path):
        if boundary == 'sync-after-commit' and output.is_file():
            raise OSError(errno.ENOSPC, 'controlled post-rename sync failure')
        return original_sync(path)
    with monkeypatch.context() as patch:
        patch.setattr(ffmpeg, 'run_ffmpeg', encode)
        patch.setattr(jobs, '_sync_directory', sync)
        expected_error = (jobs.RenderCancelled if boundary == 'stop-after-encode'
                          else FileExistsError if boundary == 'competing-output' else OSError)
        with pytest.raises(expected_error) as error:
            ffmpeg.transcode(source, output, ffmpeg=encoder, format=format,
                              cancelled=lambda: stopped)
        assert len(calls) == 1
        assert not list(tmp_path.glob('.encode-*'))
        assert sha256(source.read_bytes()).hexdigest() == source_digest
        if boundary == 'stop-after-encode':
            assert not output.exists()
        elif boundary == 'competing-output':
            assert output.read_bytes() == b'competing writer'
        else:
            assert error.value.errno == errno.ENOSPC
            assert output.is_file()
        stopped = False
        if output.exists():
            # A committed or competing file is never overwritten or encoded again.
            previous = output.read_bytes()
            with pytest.raises(FileExistsError):
                ffmpeg.transcode(source, output, ffmpeg=encoder, format=format)
            assert len(calls) == 1 and output.read_bytes() == previous
        if boundary == 'competing-output':
            # The user explicitly selects a different destination on retry.
            output = tmp_path / ('інший.' + format)
        if boundary != 'sync-after-commit':
            assert ffmpeg.transcode(source, output, ffmpeg=encoder, format=format) == output
            assert len(calls) == 2
    actual = _decode(encoder, output)
    assert len(actual) == len(expected_pcm) and any(actual)
    if format in ('flac', 'aiff'):
        assert sha256(actual).digest() == sha256(expected_pcm).digest()
    assert not list(tmp_path.glob('.encode-*'))
    assert sha256(source.read_bytes()).hexdigest() == source_digest
    assert other.read_bytes() == b'other writer'


@pytest.mark.skipif(os.name == 'nt', reason='Windows holds an exclusive-to-writers input handle.')
@pytest.mark.parametrize('format', ['flac', 'aiff', 'opus'])
def test_actual_export_rejects_same_size_changed_input_after_encode(
        tmp_path, monkeypatch, encoder, format):
    source = tmp_path / 'вхід.wav'
    _source(source)
    original = source.read_bytes()
    original_info = source.stat()
    output = tmp_path / ('результат.' + format)
    encode = ffmpeg.run_ffmpeg
    def change(*args, **kwargs):
        result = encode(*args, **kwargs)
        # Preserve length and mtime. The retained source descriptor must still
        # reject the modified bytes before the temporary export is committed.
        changed = original[:-1] + bytes([original[-1] ^ 1])
        source.write_bytes(changed)
        os.utime(source, ns=(original_info.st_atime_ns, original_info.st_mtime_ns))
        return result
    with monkeypatch.context() as patch:
        patch.setattr(ffmpeg, 'run_ffmpeg', change)
        with pytest.raises(RuntimeError, match='changed'):
            ffmpeg.transcode(source, output, ffmpeg=encoder, format=format)
    assert not output.exists() and not list(tmp_path.glob('.encode-*'))
    assert source.stat().st_size == len(original)
    assert source.read_bytes() != original
    # Restore the selected original explicitly; retry must now succeed.
    source.write_bytes(original)
    assert ffmpeg.transcode(source, output, ffmpeg=encoder, format=format) == output
    assert len(_decode(encoder, output)) == 9600
    assert source.read_bytes() == original



@pytest.mark.parametrize('format', ['flac', 'aiff', 'opus'])
def test_actual_export_stops_live_encoder_before_releasing_stage(
        tmp_path, monkeypatch, encoder, format):
    import time
    source = tmp_path / 'вхід.wav'
    expected_pcm = _source(source, repeats=20)
    original = source.read_bytes()
    output = tmp_path / ('результат.' + format)
    start, encode = ffmpeg.start_owned_process, ffmpeg.run_ffmpeg
    children = []
    cancel_seen = []
    started = None
    def observe(*args, **kwargs):
        nonlocal started
        child = start(*args, **kwargs)
        children.append(child)
        started = time.monotonic()
        return child
    def throttled(binary, arguments, **kwargs):
        # Slow down the real encoder's input rather than substituting a fake.
        return encode(binary, ['-re', *arguments], **kwargs)
    def cancelled():
        if started is not None and time.monotonic() - started >= 0.035:
            if children[-1].poll() is None:
                cancel_seen.append(True)
                return True
        return False
    with monkeypatch.context() as patch:
        patch.setattr(ffmpeg, 'start_owned_process', observe)
        patch.setattr(ffmpeg, 'run_ffmpeg', throttled)
        with pytest.raises(jobs.RenderCancelled):
            ffmpeg.transcode(source, output, ffmpeg=encoder, format=format,
                              cancelled=cancelled)
    assert cancel_seen and len(children) == 1
    assert children[0].poll() is not None
    assert children[0]._carr_family_quiescent is True
    assert not output.exists() and not list(tmp_path.glob('.encode-*'))
    assert source.read_bytes() == original
    assert ffmpeg.transcode(source, output, ffmpeg=encoder, format=format) == output
    actual = _decode(encoder, output)
    assert len(actual) == len(expected_pcm) and any(actual)
    if format in ('flac', 'aiff'):
        assert actual == expected_pcm
    assert source.read_bytes() == original
