"""Actual file publication, controlled native peer; not model inference."""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from carr_library import native_file_metadata
from carr_library.audio import jobs, omnivoice_avx2 as avx


def write_pcm(path):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 24000)


@pytest.mark.parametrize('volume', [0, .5, 1])
@pytest.mark.parametrize('boundary', ['unchanged', 'publisher-entry', 'post-flush'])
def test_separate_family_output_content_authority(tmp_path, monkeypatch, volume, boundary):
    ref = tmp_path / avx.WAV
    transcript = tmp_path / avx.TRANSCRIPT
    write_pcm(ref)
    transcript.write_text('Public synthetic fixture.', encoding='utf-8')
    manifest = SimpleNamespace(
        settings={'toolkit_root': str(tmp_path), 'interpreter_sha256': 'a' * 64,
                  'toolkit_manifest_sha256': 'b' * 64},
        files={p.name: sha256(p.read_bytes()).hexdigest() for p in (ref, transcript)},
        asset=lambda name: tmp_path / name, manifest_sha256='c' * 64)
    engine = SimpleNamespace(store=object(), _selected=lambda *args: (manifest, ('en',)))
    monkeypatch.setattr(avx, 'borrowed_lease', lambda *args: lambda: False)

    @contextmanager
    def runtime(*args, **kwargs):
        yield tmp_path, Path('python'), None, None

    def owned_call(*args, watch, **kwargs):
        write_pcm(watch[0])
        return SimpleNamespace(stdout=b'')

    monkeypatch.setattr(avx, 'runtime', runtime)
    monkeypatch.setattr(avx, 'owned_call', owned_call)
    monkeypatch.setattr(avx, '_worker_result', lambda *args: {'output': {'frames': 24000}})

    creation = {}
    if os.name != 'nt':
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                            creation.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(avx, 'stream_change_time', lambda stream: 1, raising=False)
    real_publish = avx.publish_noreplace
    mutations = []

    def mutate(path):
        before = path.stat()
        original = path.read_bytes()
        with path.open('r+b') as stream:
            stream.seek(-1, os.SEEK_END)
            tail = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([tail[0] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert path.read_bytes() != original
        assert jobs.file_identity(path.stat()) == jobs.file_identity(before)
        mutations.append(path)

    def publish(source, destination, **kwargs):
        if boundary == 'publisher-entry':
            mutate(source)
        elif boundary == 'post-flush':
            original_callback = kwargs['cancelled']
            calls = 0

            def callback():
                nonlocal calls
                calls += 1
                if calls == 2:
                    mutate(source)
                return original_callback()

            kwargs['cancelled'] = callback
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(avx, 'publish_noreplace', publish)
    output = tmp_path / 'take.wav'

    def render():
        return avx.synthesize(engine, manifest, ('en',), 'Fixture.', output,
                              voice='local-voice', language='en', volume=volume,
                              cancelled=lambda: False, resource_lease=None)

    if boundary == 'unchanged':
        assert render() == output
        with wave.open(str(output), 'rb') as stream:
            assert stream.getnframes() == 24000
            assert stream.readframes(1) == round(0x1211 * volume).to_bytes(2, 'little', signed=True)
        assert not mutations
    else:
        with pytest.raises((RuntimeError, ValueError), match='changed'):
            render()
        assert len(mutations) == 1
        assert not output.exists()
    assert not list(tmp_path.glob('.omnivoice-avx2-render-*'))
