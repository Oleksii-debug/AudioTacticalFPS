"""Consolidation receipt and all referenced PCM must survive one validation interval."""
from dataclasses import asdict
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
        os.replace(substitute, path)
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


@pytest.mark.skipif(os.name != 'posix', reason='POSIX external writer fault injection; Windows native leases tested separately')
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
    def read_then_change(*args, **kwargs):
        value = read_json(*args, **kwargs)
        if after == 0:
            _mutate(selected, mode)
        return value
    def verify_then_change(*args, **kwargs):
        nonlocal calls
        result = original(*args, **kwargs)
        calls += 1
        if calls == after:
            _mutate(selected, mode)
        return result
    monkeypatch.setattr(consolidation, 'read_json', read_then_change)
    monkeypatch.setattr(consolidation, '_asset', verify_then_change)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        consolidation.verify_receipt(tmp_path, receipt)
    assert calls >= after or after == 0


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
