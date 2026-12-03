"""Synthetic registered-profile transport test. Never reads a private voice or model."""
import importlib
import math
from pathlib import Path
import shutil
import struct
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.engines import Voice, VoiceRegistry

VOICE = 'local-' + 'a' * 32 + ':voice'


class FixtureEngine:
    id = VOICE.split(':')[0]
    max_segment_chars = 400

    def __init__(self):
        self.calls = []

    def voices(self, *, cancelled=lambda: False):
        return (Voice(VOICE, 'Synthetic fixture', ('uk', 'en'), self.id, controls=('volume',)),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        assert voice == VOICE and not cancelled()
        return {'engine': self.id, 'voice': voice, 'revision': 'synthetic-only'}

    def synthesize(self, text, output, *, voice, language, rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        assert voice == VOICE and language in ('uk', 'en')
        assert not cancelled() and rate == pitch == 0 and volume == 1
        self.calls.append((voice, language, text))
        frequency = 331 if language == 'uk' else 487
        with wave.open(str(output), 'wb') as audio:
            audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            audio.writeframes(b''.join(struct.pack('<h', int(1800 * math.sin(2 * math.pi * frequency * i / 24000)))
                                       for i in range(12000)))
        return output


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'scripts'))
    return importlib.import_module('res06_omnivoice_handoff')


@pytest.mark.parametrize('languages', [('uk', 'en'), ('en', 'uk')])
def test_one_profile_both_languages_real_ffmpeg(tmp_path, probe, languages):
    binary = shutil.which('ffmpeg')
    assert binary, 'This required qualification needs FFmpeg.'
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    engine = FixtureEngine()
    registry = VoiceRegistry([engine])
    handoff = probe.prepare_handoff(app, registry, Path(binary), VOICE, languages, output)
    assert engine.calls == []
    receipt = probe.render_checked(handoff, VOICE, languages)
    assert all(receipt[key] == 'PASS' for key in ('handoff', 'cancelled_render',
        'manual_render', 'direct_render', 'profile_identity_parity', 'source_identity_parity'))
    expected = [(VOICE, languages[0], probe.CASES[languages[0]][0]),
                (VOICE, languages[1], probe.CASES[languages[1]][1])]
    assert engine.calls == expected * 2
    plan = handoff[0].plan()
    wrong = 'Narrator' if plan.render_schema_version >= 3 else 'Narrator (pre-master)'
    with pytest.raises(ValueError, match='Incorrect Narrator stem identity'):
        probe.verify_render(handoff[0].result, [item[2] for item in expected], stem_label=wrong)


@pytest.mark.parametrize('voice,languages', [('fake:voice', ('uk', 'en')),
    (VOICE, ('uk', 'uk')), (VOICE, ('uk', 'xx'))])
def test_invalid_profile_or_language_rejected_before_output(tmp_path, probe, voice, languages):
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    with pytest.raises(ValueError):
        probe.prepare_handoff(app, VoiceRegistry([FixtureEngine()]), None, voice, languages, output)
    assert not list(output.iterdir())
