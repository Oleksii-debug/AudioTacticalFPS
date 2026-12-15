"""Synthetic PCM and explicit admission checks; not real SAPI 4 inference."""
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import res02_sapi4_reader_probe as probe


def example(tmp_path, *, silent=False, channels=1, rate=22050):
    path = tmp_path / 'fixture.wav'
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes((b'\x00\x00' if silent else b'\x00\x01') * channels * 100)
    text = 'First.'
    return SimpleNamespace(path=path, selection=SimpleNamespace(start=0, end=len(text)),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        text_sha256=hashlib.sha256(text.encode()).hexdigest(), language='en-US',
        frames=100, sample_rate=rate), text


@pytest.mark.parametrize('rate,channels', [(8000, 1), (22050, 1), (44100, 2)])
def test_exact_pcm_geometry(tmp_path, rate, channels):
    excerpt, text = example(tmp_path, rate=rate, channels=channels)
    receipt = probe.pcm_receipt(excerpt, text, text, 'en-US')
    assert (receipt['frames'], receipt['sample_rate'], receipt['channels']) == (100, rate, channels)


@pytest.mark.parametrize('field,value', [('sha256', 'wrong'), ('text_sha256', 'wrong'),
    ('language', 'uk-UA'), ('frames', 99), ('sample_rate', 44100)])
def test_receipt_refuses_wrong_authority(tmp_path, field, value):
    excerpt, text = example(tmp_path)
    setattr(excerpt, field, value)
    with pytest.raises(AssertionError):
        probe.pcm_receipt(excerpt, text, text, 'en-US')


def test_silence_rejected(tmp_path):
    excerpt, text = example(tmp_path, silent=True)
    with pytest.raises(AssertionError, match='Silent'):
        probe.pcm_receipt(excerpt, text, text, 'en-US')


def test_truncated_pcm_rejected_even_with_new_digest(tmp_path):
    excerpt, text = example(tmp_path)
    excerpt.path.write_bytes(excerpt.path.read_bytes()[:-2])
    excerpt.sha256 = hashlib.sha256(excerpt.path.read_bytes()).hexdigest()
    with pytest.raises(AssertionError, match='Truncated'):
        probe.pcm_receipt(excerpt, text, text, 'en-US')


def cli(tmp_path):
    return ['--manifest', str(tmp_path / 'missing.json'), '--product', str(tmp_path),
            '--source-commit', 'test', '--language', 'en-US', '--output', str(tmp_path / 'receipt.json')]


def test_requires_permission_before_any_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, 'run', lambda args: pytest.fail('must not dispatch'))
    with pytest.raises(SystemExit) as exc:
        probe.main(cli(tmp_path))
    assert exc.value.code == 2 and not (tmp_path / 'receipt.json').exists()


def test_non_windows_is_not_run(tmp_path, monkeypatch):
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    monkeypatch.setattr(probe, 'run', lambda args: pytest.fail('must not dispatch'))
    assert probe.main(cli(tmp_path) + ['--accept-direct-use']) == 77
    assert not (tmp_path / 'receipt.json').exists()
