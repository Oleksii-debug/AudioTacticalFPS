"""Direct OpenVoice must reject digital silence before model work/publication."""
from hashlib import sha256
import wave
import pytest
from carr_library.audio import kx47_voice_profile as adapter


def wav(path, width, channels, rate, signal, seconds=2):
    n = rate * seconds * channels
    zero = 128 if width == 1 else 0
    sample = zero.to_bytes(width, 'little')
    data = bytearray(sample * n)
    if signal != 'silent':
        at = {'first': 0, 'middle': n // 2, 'last': n - 1}[signal]
        data[at * width: (at + 1) * width] = (zero + 1).to_bytes(width, 'little')
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(data)
    return path


@pytest.mark.parametrize('rate', [8000, 48000, 192000])
@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
@pytest.mark.parametrize('signal', ['silent', 'first', 'middle', 'last'])
def test_integer_pcm_signal(tmp_path, rate, width, channels, signal):
    path = wav(tmp_path / 'reference.wav', width, channels, rate, signal)
    digest = sha256(path.read_bytes()).hexdigest()
    if signal == 'silent':
        with pytest.raises(ValueError, match='silent'):
            adapter._read_wav(path, minimum=1.5, maximum=60)
    else:
        adapter._read_wav(path, minimum=1.5, maximum=60)
    assert sha256(path.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_cancel_during_long_silent_scan(tmp_path, monkeypatch, width, channels):
    path = wav(tmp_path / 'reference.wav', width, channels, 192000, 'last', seconds=4)
    original = wave.Wave_read.readframes
    scans = []
    def counted(self, n):
        if n > 2:
            scans.append(n)
        return original(self, n)
    monkeypatch.setattr(wave.Wave_read, 'readframes', counted)
    with pytest.raises(InterruptedError):
        adapter._read_wav(path, cancelled=lambda: len(scans) >= 2)
    assert len(scans) == 2


@pytest.mark.parametrize('languages', [('uk',), ('uk', 'pl'), ('uk', 'en', 'ja')])
def test_new_admission_has_separate_cache_identity(monkeypatch, languages):
    from types import SimpleNamespace
    from carr_library.audio import kx47_named_voice as named
    engine = object.__new__(named.NamedOpenVoiceEngine)
    engine.profile_id = 'fixture'
    runtime = {'weights': 'fixture'}
    manifest = SimpleNamespace(settings={'runtime': runtime}, cache_identity=lambda: {'source': 'fixture'},
                               manifest_sha256='b' * 64)
    registration = SimpleNamespace(enabled=True, engine=named.ENGINE, manifest_sha256=manifest.manifest_sha256)
    engine.store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda _: registration))
    carriers = {language: ('carrier:' + language, 'a' * 64) for language in languages}
    seen = []
    from threading import Event
    cancel = Event().is_set
    monkeypatch.setattr(engine, '_selected', lambda voice, cancelled: (manifest, 'toolkit', carriers, 'profile'), raising=False)
    monkeypatch.setattr(engine, '_verified_carrier', lambda row, language, cancelled: seen.append((row, language, cancelled)), raising=False)
    def review_runtime(toolkit, *, cancelled):
        assert toolkit == 'toolkit'
        assert cancelled is cancel
        seen.append(('runtime',))
        return runtime
    monkeypatch.setattr(named, 'openvoice_transfer_identity', review_runtime)
    result = engine.cache_identity('local-fixture:voice', cancelled=cancel)
    assert result == {'source': 'fixture', 'local_profile_id': 'fixture', 'adapter': 'kx47-registered-voice-8'}
    expected = [(row, language, cancel) for language, row in carriers.items()]
    # A proven-pure Stop query needs exactly one expensive runtime review.
    # Arbitrary legacy callbacks receive separate final admission (covered by
    # the runtime admission mutation regressions).
    assert seen == expected + [('runtime',)] + expected


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_cancel_after_final_silent_read_is_not_reported_as_bad_recording(tmp_path, monkeypatch, width, channels):
    path = wav(tmp_path / 'reference.wav', width, channels, 8000, 'silent')
    original = wave.Wave_read.readframes
    stopped = False
    def cancel_after_read(self, n):
        nonlocal stopped
        result = original(self, n)
        if n > 2:
            stopped = True
        return result
    monkeypatch.setattr(wave.Wave_read, 'readframes', cancel_after_read)
    with pytest.raises(InterruptedError):
        adapter._read_wav(path, cancelled=lambda: stopped)
