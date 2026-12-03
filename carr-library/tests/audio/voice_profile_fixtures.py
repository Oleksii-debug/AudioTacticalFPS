"""Generated PCM and an explicit installed-engine boundary; no cloning claim."""
from pathlib import Path
import struct
import wave

from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.audio.voice_profiles import ManagedVoiceEngine, VoiceProfileStore


def wav(path, *, frames=72000, sample=4096, rate=24000, channels=1):
    path = Path(path)
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(struct.pack('<h', sample) * frames * channels)
    return path


def consent(*, export=True):
    return dict(authority='self', statement='Synthetic fixture speaker owns and authorizes this generated input.',
                local_synthesis=True, protected_export=export)


def prepared(tmp_path, *, export=True, name='Reviewed reference Ω'):
    root = tmp_path / 'library'
    root.mkdir(exist_ok=True)
    original = wav(tmp_path / 'user-original.wav')
    store = VoiceProfileStore(root)
    review = store.inspect_reference(original)
    result = store.prepare(review, name=name, speaker='Synthetic speaker',
        languages=['uk', 'en'], consent=consent(export=export), listened=True,
        expected_revision=store.snapshot().revision)
    return store, original, result


class InstalledEngine:
    id = 'fixture'

    def __init__(self):
        self.revision = 'fixture-v1'
        self.calls = []
        self.languages = ('uk', 'en')

    def voices(self, *, cancelled=lambda: False):
        if cancelled():
            raise InterruptedError('Stopped the named fixture boundary.')
        return (Voice('fixture:installed', 'Installed synthetic test voice',
                      self.languages, self.id, controls=('rate', 'pitch', 'volume')),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        assert voice == 'fixture:installed'
        if cancelled():
            raise InterruptedError('Stopped the named fixture boundary.')
        return {'engine': self.id, 'revision': self.revision, 'voice': voice}

    def synthesize(self, text, output, *, voice, language, cancelled=lambda: False, **settings):
        assert voice == 'fixture:installed'
        if cancelled():
            raise InterruptedError('Stopped the named fixture boundary.')
        self.calls.append((text, voice, language, settings))
        return wav(output)


def bound(store, saved, *, engine=None):
    engine = engine or InstalledEngine()
    base = VoiceRegistry((engine,))
    selected = saved['profile']
    result = store.bind(selected['id'], base, 'fixture:installed',
        expected_revision=store.snapshot().revision, consent_confirmed=True,
        reference_reviewed=True, listened_languages=selected['versions'][-1]['languages'])
    registry = VoiceRegistry((engine, ManagedVoiceEngine(store, base)))
    return engine, base, registry, result['voice_id']
