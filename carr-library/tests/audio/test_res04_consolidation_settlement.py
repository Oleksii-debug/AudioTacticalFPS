"""Consolidation receipt and all referenced PCM must survive one validation interval."""
from dataclasses import asdict
import errno
import json
import os
from pathlib import Path
import struct
import wave

import pytest
from carr_library.audio import clip_consolidation as consolidation
from carr_library.audio.clip_audio import CLIP_MIX_REVISION
from carr_library.audio.jobs import RenderCancelled, sha256_file
from carr_library.audio.models import Clip, SAMPLE_RATES, digest


def _write(path, rate, frames, channels, sample):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<' + 'h' * channels, *([sample] * channels)) * frames)
    return path


def _record(path, rate, frames, channels):
    return {'asset': path.name, 'bytes': path.stat().st_size, 'sha256': sha256_file(path),
            'sample_rate': rate, 'channels': channels, 'frames': frames}


def _project(root, rate, first_channels, second_channels):
    assets = root / 'assets'
    assets.mkdir()
    first = _write(assets / 'first.wav', rate, 257, first_channels, 1000)
    second = _write(assets / 'second.wav', rate, 769, second_channels, -1000)
    output = _write(assets / 'output.wav', rate, 1026, 2, 2000)
    output = output.rename(assets / (sha256_file(output) + '.wav'))
    recipe = {'schema': consolidation.SCHEMA, 'clip_revision': CLIP_MIX_REVISION, 'sample_rate': rate,
              'processor': {'binary_sha256': 'a' * 64, 'version': 'Synthetic fixture',
                            'version_sha256': 'b' * 64},
              'inputs': [
                  {'clip': asdict(Clip('first', first.name)),
                   'audio': _record(first, rate, 257, first_channels)},
                  {'clip': asdict(Clip('second', second.name, start=257/rate)),
                   'audio': _record(second, rate, 769, second_channels)}]}
    value = {**recipe, 'output': _record(output, rate, 1026, 2)}
    receipt = root / (consolidation.PREFIX + digest(recipe) + '.json')
    receipt.write_text(json.dumps(value), encoding='utf-8')
    return receipt, (first, second, output), value


def _mutate(path, mode):
    original = path.read_bytes()
    stamp = path.stat()
    # A same-size edit with restored mtime is not evidence of unchanged bytes.
    if path.suffix == '.json':
        changed = original.replace(b'Synthetic fixture', b'Substitut fixture')
    else:
        changed = original[:-2] + bytes((original[-2] ^ 1, original[-1]))
    assert len(changed) == len(original) and changed != original
    if mode == 'replace':
        substitute = path.with_suffix('.swap')
        substitute.write_bytes(changed)
        os.utime(substitute, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        try:
            os.replace(substitute, path)
        finally:
            substitute.unlink(missing_ok=True)
    else:
        path.write_bytes(changed)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('first_channels,second_channels', [(1, 1), (1, 2), (2, 1), (2, 2)])
def test_unchanged_receipt_and_pcm(tmp_path, rate, first_channels, second_channels):
    receipt, assets, value = _project(tmp_path, rate, first_channels, second_channels)
    stamps = [sha256_file(path) for path in (receipt, *assets)]
    assert consolidation.verify_receipt(tmp_path, receipt) == value
    assert [sha256_file(path) for path in (receipt, *assets)] == stamps


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('mode', ['rewrite', 'replace'])
@pytest.mark.parametrize('target,after', [('receipt', 0), ('receipt', 3), ('first', 1), ('first', 2), ('first', 3),
                                           ('second', 2), ('second', 3), ('output', 3)])
def test_changed_receipt_or_previously_verified_asset(tmp_path, monkeypatch, rate, mode, target, after):
    receipt, assets, _ = _project(tmp_path, rate, 1, 2)
    selected = dict(zip(('receipt', 'first', 'second', 'output'), (receipt, *assets)))[target]
    original = consolidation._asset
    read_json = consolidation.read_json
    calls = 0
    denied = []
    before = {path: sha256_file(path) for path in (receipt, *assets)}

    def attempt_change():
        if os.name == 'nt':
            # Real Windows read leases must refuse both write and rename.
            # Do not let an arbitrary callback exception count as rejection.
            with pytest.raises(OSError) as exc:
                _mutate(selected, mode)
            assert (exc.value.errno in (errno.EACCES, errno.EPERM)
                    or getattr(exc.value, 'winerror', None) in (5, 32, 33))
            denied.append(True)
        else:
            _mutate(selected, mode)

    def read_then_change(*args, **kwargs):
        value = read_json(*args, **kwargs)
        if after == 0:
            attempt_change()
        return value
    def verify_then_change(*args, **kwargs):
        nonlocal calls
        result = original(*args, **kwargs)
        calls += 1
        if calls == after:
            attempt_change()
        return result
    monkeypatch.setattr(consolidation, 'read_json', read_then_change)
    monkeypatch.setattr(consolidation, '_asset', verify_then_change)
    if os.name == 'nt':
        assert consolidation.verify_receipt(tmp_path, receipt) is not None
        assert denied == [True] and calls == 3
        assert {path: sha256_file(path) for path in before} == before
        # Positive control: after all leases close, the same mutation is
        # possible. A permission/configuration failure cannot fake protection.
        _mutate(selected, mode)
        assert sha256_file(selected) != before[selected]
        assert all(sha256_file(path) == old for path, old in before.items() if path != selected)
    else:
        with pytest.raises((ValueError, RuntimeError, OSError)):
            consolidation.verify_receipt(tmp_path, receipt)
        assert calls >= after or after == 0
        assert sha256_file(selected) != before[selected]


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('target', ['receipt', 'first', 'second', 'output'])
def test_corrupted_identity_before_verification(tmp_path, rate, target):
    receipt, assets, _ = _project(tmp_path, rate, 2, 1)
    selected = dict(zip(('receipt', 'first', 'second', 'output'), (receipt, *assets)))[target]
    _mutate(selected, 'rewrite')
    with pytest.raises((ValueError, RuntimeError)):
        consolidation.verify_receipt(tmp_path, receipt)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('target', ['receipt', 'first', 'second', 'output'])
def test_hardlink_alias_rejected(tmp_path, rate, target):
    receipt, assets, _ = _project(tmp_path, rate, 2, 2)
    selected = dict(zip(('receipt', 'first', 'second', 'output'), (receipt, *assets)))[target]
    try:
        os.link(selected, tmp_path / 'alias')
    except OSError:
        pytest.skip('Filesystem does not support hard links')
    with pytest.raises(ValueError, match='hard-link'):
        consolidation.verify_receipt(tmp_path, receipt)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('boundary', ['initial', 'receipt', 'first', 'second', 'output'])
def test_cancelled_verification_does_not_acknowledge(tmp_path, monkeypatch, rate, boundary):
    receipt, assets, _ = _project(tmp_path, rate, 2, 1)
    stopped = boundary == 'initial'
    calls = []
    read_json = consolidation.read_json
    original = consolidation._asset
    def read_then_stop(*args, **kwargs):
        nonlocal stopped
        calls.append('receipt')
        value = read_json(*args, **kwargs)
        if boundary == 'receipt':
            stopped = True
        return value
    def verify_then_stop(root, record, **kwargs):
        nonlocal stopped
        step = ('first' if record['asset'] == assets[0].name else
                'second' if record['asset'] == assets[1].name else 'output')
        calls.append(step)
        value = original(root, record, **kwargs)
        if boundary == step:
            stopped = True
        return value
    monkeypatch.setattr(consolidation, 'read_json', read_then_stop)
    monkeypatch.setattr(consolidation, '_asset', verify_then_stop)
    with pytest.raises(RenderCancelled):
        consolidation.verify_receipt(tmp_path, receipt, cancelled=lambda: stopped)
    assert calls == ([] if boundary == 'initial' else ['receipt', 'first', 'second', 'output'][:
        ['receipt', 'first', 'second', 'output'].index(boundary)+1])


def _reuse(tmp_path, monkeypatch, rate, *, boundary=None, target=None, mode=None):
    receipt, assets, value = _project(tmp_path, rate, 1, 2)
    binary = tmp_path / 'fixture-processor'
    binary.write_bytes(b'Controlled processor identity; no native render on cache hit')
    monkeypatch.setattr(consolidation.audio, 'trusted_ffmpeg', lambda path: path, raising=False)
    monkeypatch.setattr(consolidation.audio, 'ffmpeg_identity', lambda *a, **k: value['processor'])
    monkeypatch.setattr(consolidation, 'process_clip', lambda *a, **k: pytest.fail('Cache hit must not render'))
    source = dict(zip(('receipt', 'first', 'second', 'output'), (receipt, *assets)))
    original = {key: sha256_file(path) for key, path in source.items()}
    sync = consolidation._sync_directory
    stopped = False
    calls = []
    def sync_then_inject(path):
        nonlocal stopped
        sync(path)
        calls.append('assets' if path == tmp_path/'assets' else 'root')
        if calls[-1] == boundary:
            if target is None:
                stopped = True
            else:
                _mutate(source[target], mode)
    monkeypatch.setattr(consolidation, '_sync_directory', sync_then_inject)
    def run():
        return consolidation.consolidate_clips(tmp_path, *(Clip(**row['clip']) for row in value['inputs']),
            ffmpeg=binary, sample_rate=rate, cancelled=lambda: stopped)
    return run, source, original, calls, receipt


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('boundary', ['assets', 'root'])
def test_cancelled_directory_settlement_cannot_acknowledge(tmp_path, monkeypatch, rate, boundary):
    run, source, original, calls, receipt = _reuse(tmp_path, monkeypatch, rate, boundary=boundary)
    with pytest.raises(RenderCancelled):
        run()
    assert calls == (['assets'] if boundary == 'assets' else ['assets', 'root'])
    assert {key: sha256_file(path) for key,path in source.items()} == original


# No payload read lease is held during directory settlement on either OS.
# Mutations must be detected during the subsequent final verification.
@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('boundary', ['assets', 'root'])
@pytest.mark.parametrize('target', ['receipt', 'first', 'second', 'output'])
@pytest.mark.parametrize('mode', ['rewrite', 'replace'])
def test_reuse_rejects_audio_changed_during_directory_settlement(tmp_path, monkeypatch, rate, boundary, target, mode):
    run, source, original, calls, receipt = _reuse(tmp_path, monkeypatch, rate, boundary=boundary, target=target, mode=mode)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        run()
    assert calls == ['assets', 'root']
    assert sha256_file(source[target]) != original[target]
    assert all(sha256_file(path) == original[key] for key,path in source.items() if key != target)


@pytest.mark.parametrize('rate', SAMPLE_RATES)
def test_unchanged_reuse_is_inert_and_preserves_receipt(tmp_path, monkeypatch, rate):
    run, source, original, calls, receipt = _reuse(tmp_path, monkeypatch, rate)
    value = run()
    assert value['reused'] is True and value['receipt'] == receipt.name
    assert value['clip'].asset == source['output'].name
    assert calls == ['assets', 'root']
    assert {key: sha256_file(path) for key,path in source.items()} == original


@pytest.mark.parametrize('boundary', ['entry', 'enter', 'wav', 'hash', 'close', 'none'])
def test_source_stop_settlement_preserves_pcm(tmp_path, monkeypatch, boundary):
    from contextlib import contextmanager
    receipt, assets, value = _project(tmp_path, 8000, 1, 2)
    first = assets[0]
    clip = Clip(**value['inputs'][0]['clip'])
    original = {p: p.read_bytes() for p in (receipt, *assets)}
    events = []
    stopped = boundary == 'entry'
    real_reader = consolidation.verified_reader
    real_wave = consolidation.audio.wav_info
    real_hash = consolidation.sha256_file
    real_window = consolidation.clip_window
    def mark(label):
        nonlocal stopped
        events.append(label)
        if label == boundary:
            stopped = True
    @contextmanager
    def reader(path, **kwargs):
        with real_reader(path, **kwargs) as stream:
            mark('enter')
            yield stream
        mark('close')
    def wav(path):
        result = real_wave(path)
        mark('wav')
        return result
    def hash_file(path, **kwargs):
        result = real_hash(path, **kwargs)
        mark('hash')
        return result
    def window(*args, **kwargs):
        mark('window')
        return real_window(*args, **kwargs)
    monkeypatch.setattr(consolidation, 'verified_reader', reader)
    monkeypatch.setattr(consolidation.audio, 'wav_info', wav)
    monkeypatch.setattr(consolidation, 'sha256_file', hash_file)
    monkeypatch.setattr(consolidation, 'clip_window', window)
    def run():
        return consolidation._source(tmp_path, clip, 8000, lambda: stopped)
    if boundary == 'none':
        assert run()[2] == value['inputs'][0]['audio']
    else:
        with pytest.raises(RenderCancelled):
            run()
    expected = {'entry': [], 'enter': ['enter'], 'wav': ['enter', 'wav'],
                'hash': ['enter', 'wav', 'hash'],
                'close': ['enter', 'wav', 'hash', 'window', 'close'],
                'none': ['enter', 'wav', 'hash', 'window', 'close']}
    assert events == expected[boundary]
    assert {p: p.read_bytes() for p in original} == original
    stopped = False
    # Disable the injected boundary for the explicit retry.
    boundary = 'none'
    assert run()[2] == value['inputs'][0]['audio']


@pytest.mark.parametrize('boundary', ['first-close', 'second-close', 'processor-close', 'inventory-close'])
def test_consolidation_stop_prevents_later_admission(tmp_path, monkeypatch, boundary):
    from contextlib import contextmanager
    receipt, assets, value = _project(tmp_path, 8000, 1, 2)
    binary = tmp_path / 'fixture-processor'
    binary.write_bytes(b'Controlled processor identity')
    original = {p: p.read_bytes() for p in (receipt, *assets, binary)}
    stopped = False
    enabled = True
    events = []
    real_reader = consolidation.verified_reader
    real_scan = consolidation.os.scandir
    def mark(label):
        nonlocal stopped
        events.append(label)
        if enabled and label == boundary:
            stopped = True
    @contextmanager
    def reader(path, **kwargs):
        key = {assets[0]: 'first', assets[1]: 'second', binary: 'processor'}.get(Path(path))
        with real_reader(path, **kwargs) as stream:
            if key:
                mark(key + '-enter')
            yield stream
        if key:
            mark(key + '-close')
    def identity(*args, **kwargs):
        mark('processor-identity')
        return value['processor']
    class Scan:
        def __init__(self, path):
            self.inner = real_scan(path)
        def __enter__(self):
            return self.inner.__enter__()
        def __exit__(self, *exc):
            result = self.inner.__exit__(*exc)
            mark('inventory-close')
            return result
    def scan(path='.'):
        if isinstance(path, (str, Path)) and Path(path) == tmp_path:
            return Scan(path)
        return real_scan(path)
    monkeypatch.setattr(consolidation, 'verified_reader', reader)
    monkeypatch.setattr(consolidation.audio, 'trusted_ffmpeg', lambda path: path)
    monkeypatch.setattr(consolidation.audio, 'ffmpeg_identity', identity)
    monkeypatch.setattr(consolidation.os, 'scandir', scan)
    monkeypatch.setattr(consolidation, 'ChunkCache',
                        lambda *a, **k: pytest.fail('Stopped operation reached render admission.'))
    monkeypatch.setattr(consolidation, 'process_clip',
                        lambda *a, **k: pytest.fail('Unexpected render.'))
    if boundary == 'inventory-close':
        receipt.unlink()
    def run():
        return consolidation.consolidate_clips(
            tmp_path, *(Clip(**row['clip']) for row in value['inputs']),
            ffmpeg=binary, sample_rate=8000, cancelled=lambda: stopped)
    with pytest.raises(RenderCancelled):
        run()
    assert boundary in events
    if boundary == 'first-close':
        assert 'second-enter' not in events
    if boundary in ('first-close', 'second-close'):
        assert 'processor-identity' not in events
    if boundary == 'processor-close':
        assert 'inventory-close' not in events
    if boundary == 'inventory-close':
        assert not receipt.exists()
        receipt.write_bytes(original[receipt])
    assert {p: p.read_bytes() for p in original} == original
    assert not (tmp_path / 'cache').exists()
    stopped = False
    enabled = False
    result = run()
    assert result['reused'] and result['receipt'] == receipt.name
    assert {p: p.read_bytes() for p in original} == original
