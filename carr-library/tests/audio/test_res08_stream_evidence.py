"""Per-stream media metadata must not borrow a container's duration."""
import json
from types import SimpleNamespace

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget


def _stream(index=0, **changes):
    row = dict(index=index, codec_type='audio', codec_name='pcm_s16le',
               sample_rate='16000', channels=1, bits_per_sample=16)
    row.update(changes)
    return row


def _inventory(*rows, duration='3.000000'):
    return dict(format=dict(format_name='matroska,webm', duration=duration),
                streams=list(rows))


def _fake(monkeypatch, inventory):
    monkeypatch.setattr(worker, '_run', lambda *args, **kwargs:
                        SimpleNamespace(stdout=json.dumps(inventory).encode()))


def _probe(cancelled=lambda: False):
    return worker.probe_media('ffprobe', 'selected.mkv', cancelled=cancelled,
                              budget=AudioBudget())


@pytest.mark.parametrize('declared', [None, 'N/A'])
@pytest.mark.parametrize('others', [(), (_stream(1),),
                                   (dict(index=1, codec_type='video'),)])
def test_unknown_stream_duration_is_not_container_duration(monkeypatch, declared, others):
    _fake(monkeypatch, _inventory(_stream(duration=declared), *others))
    _, _, streams = _probe()
    assert streams[0].duration_seconds is None


@pytest.mark.parametrize('declared, expected', [('1.250000', 1.25), (2, 2.), (0, 0.)])
def test_declared_duration_survives(monkeypatch, declared, expected):
    _fake(monkeypatch, _inventory(_stream(duration=declared), _stream(1)))
    assert _probe()[2][0].duration_seconds == expected


@pytest.mark.parametrize('invalid', [True, False, [], {}, 'NaN', 'inf', '-1', 'invalid'])
def test_invalid_duration_rejected_as_value_error(monkeypatch, invalid):
    _fake(monkeypatch, _inventory(_stream(duration=invalid)))
    with pytest.raises(ValueError):
        _probe()


def test_pre_cancelled_probe_does_not_invoke_runner(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('A cancelled operation invoked the probe runner')
    monkeypatch.setattr(worker, '_run', forbidden)
    with pytest.raises(InterruptedError):
        _probe(lambda: True)


def test_cancel_after_runner_before_parsing(monkeypatch):
    stopped = False
    def run(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return SimpleNamespace(stdout=b'not JSON')
    monkeypatch.setattr(worker, '_run', run)
    with pytest.raises(InterruptedError):
        _probe(lambda: stopped)


def test_cancel_during_inventory_validation(monkeypatch):
    _fake(monkeypatch, _inventory(*(_stream(i, duration='1') for i in range(4))))
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 4
    with pytest.raises(InterruptedError):
        _probe(cancelled)


def test_cancel_after_last_row_before_return(monkeypatch):
    _fake(monkeypatch, _inventory(_stream(duration='1')))
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 4
    with pytest.raises(InterruptedError):
        _probe(cancelled)
