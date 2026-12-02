"""Probe the selected Vorbis encoder without reading or retaining user media."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio import media_worker as worker
from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioError
from carr_library.audio.media_types import ConversionPreset


@pytest.mark.parametrize('rate,channels,bitrate,layout', [
    (8000, 1, 32, 'mono'), (16000, 2, 192, 'stereo'),
    (44100, 1, 192, 'mono'), (96000, 2, 320, 'stereo'),
])
def test_exact_internal_probe(monkeypatch, rate, channels, bitrate, layout):
    preset = ConversionPreset(format='ogg', sample_rate=rate, channels=channels,
                              bitrate_kbps=bitrate, title='Назва č')
    calls = []
    budget = AudioBudget()
    cancelled = lambda: False
    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(stdout=b'OggS...')
    monkeypatch.setattr(worker, '_run', run)
    worker.preflight_vorbis(Path('ffmpeg'), preset, cancelled=cancelled, budget=budget)
    command, kwargs = calls[0]
    assert len(calls) == 1
    assert command[command.index('-i') + 1] == f'anullsrc=r={rate}:cl={layout}'
    assert command[-len(worker.encoding_options(preset))-1:-1] == worker.encoding_options(preset)
    assert command[-1] == 'pipe:1' and '-xerror' in command
    assert kwargs == {'cancelled': cancelled, 'budget': budget}
    assert 'Назва č' in ' '.join(map(str, command))


@pytest.mark.parametrize('format', ['wav', 'flac', 'mp3', 'opus', 'm4a', 'aac'])
def test_other_formats_do_not_start_probe(monkeypatch, format):
    def forbidden(*args, **kwargs):
        pytest.fail('A non-Vorbis format launched a probe.')
    monkeypatch.setattr(worker, '_run', forbidden)
    worker.preflight_vorbis(Path('ffmpeg'), ConversionPreset(format=format),
                            cancelled=lambda: False, budget=AudioBudget())


@pytest.mark.parametrize('payload', [b'', b'not an Ogg stream'])
def test_empty_or_wrong_output_rejected(monkeypatch, payload):
    monkeypatch.setattr(worker, '_run', lambda *args, **kwargs: SimpleNamespace(stdout=payload))
    with pytest.raises(AudioError, match='no Ogg stream'):
        worker.preflight_vorbis(Path('ffmpeg'), ConversionPreset(format='ogg'),
                                cancelled=lambda: False, budget=AudioBudget())


def test_failure_identifies_geometry(monkeypatch):
    def run(*args, **kwargs):
        raise AudioError('Local audio worker failed (exit 234).')
    monkeypatch.setattr(worker, '_run', run)
    with pytest.raises(AudioError, match=r'96000 Hz, 2 channel\(s\), 192 kbit/s') as error:
        worker.preflight_vorbis(Path('ffmpeg'), ConversionPreset(format='ogg', sample_rate=96000),
                                cancelled=lambda: False, budget=AudioBudget())
    assert type(error.value.__cause__) is AudioError


def test_native_cancellation_not_relabelled(monkeypatch):
    failure = AudioCancelled('cancelled')
    def run(*args, **kwargs):
        raise failure
    monkeypatch.setattr(worker, '_run', run)
    with pytest.raises(AudioCancelled) as error:
        worker.preflight_vorbis(Path('ffmpeg'), ConversionPreset(format='ogg'),
                                cancelled=lambda: False, budget=AudioBudget())
    assert error.value is failure


@pytest.mark.parametrize('late', [False, True])
def test_cancellation_before_and_after_probe(monkeypatch, late):
    stopped = [not late]
    calls = []
    def run(*args, **kwargs):
        calls.append(True)
        stopped[0] = True
        return SimpleNamespace(stdout=b'OggS...')
    monkeypatch.setattr(worker, '_run', run)
    with pytest.raises(InterruptedError):
        worker.preflight_vorbis(Path('ffmpeg'), ConversionPreset(format='ogg'),
                                cancelled=lambda: stopped[0], budget=AudioBudget())
    assert len(calls) == int(late)


def choice(preset):
    return SimpleNamespace(preset=preset, source=SimpleNamespace(processor=('a'*64, 'b'*64)))


def test_batch_deduplicates_geometry_and_binds_processor(monkeypatch):
    events = []
    @contextmanager
    def processors(selected, *, expected, cancelled):
        events.append(('open', selected, expected))
        yield Path('ffmpeg'), Path('ffprobe'), expected
        events.append(('close',))
    def probe(binary, preset, *, cancelled, budget):
        events.append(('probe', preset.sample_rate, preset.channels, preset.bitrate_kbps))
        assert budget.threads == 1 and budget.timeout == 30
    monkeypatch.setattr(worker, 'processors', processors)
    monkeypatch.setattr(worker, 'preflight_vorbis', probe)
    rows = [choice(ConversionPreset(format='wav')),
            choice(ConversionPreset(format='ogg', title='one')),
            choice(ConversionPreset(format='ogg', title='two')),
            choice(ConversionPreset(format='ogg', channels=1))]
    worker.preflight_vorbis_choices(rows, 'selected', cancelled=lambda: False)
    assert events == [('open', 'selected', rows[0].source.processor),
                      ('probe', 48000, 2, 192), ('probe', 48000, 1, 192), ('close',)]


def test_batch_without_vorbis_does_not_open_processor(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('No Vorbis job selected.')
    monkeypatch.setattr(worker, 'processors', forbidden)
    worker.preflight_vorbis_choices([choice(ConversionPreset())], cancelled=lambda: False)


def test_batch_processor_identity_failure_prevents_probe(monkeypatch):
    @contextmanager
    def processors(*args, **kwargs):
        raise ValueError('The installed media processor changed')
        yield
    def forbidden(*args, **kwargs):
        pytest.fail('A changed processor was admitted.')
    monkeypatch.setattr(worker, 'processors', processors)
    monkeypatch.setattr(worker, 'preflight_vorbis', forbidden)
    with pytest.raises(ValueError, match='processor changed'):
        worker.preflight_vorbis_choices([choice(ConversionPreset(format='ogg'))], cancelled=lambda: False)


def test_batch_refusal_stops_before_next_geometry(monkeypatch):
    seen = []
    @contextmanager
    def processors(*args, **kwargs):
        yield Path('ffmpeg'), Path('ffprobe'), None
    def refuse(binary, preset, **kwargs):
        seen.append(preset.channels)
        raise AudioError('refused')
    monkeypatch.setattr(worker, 'processors', processors)
    monkeypatch.setattr(worker, 'preflight_vorbis', refuse)
    with pytest.raises(AudioError, match='refused'):
        worker.preflight_vorbis_choices([choice(ConversionPreset(format='ogg', channels=c)) for c in (1, 2)],
                                       cancelled=lambda: False)
    assert seen == [1]
