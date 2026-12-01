"""Native Windows SAPI gate, separate from portable engine contracts.

Run explicitly with ci_check.py on Windows; a skip is not acceptance.
"""
import os
import wave

import pytest

from carr_library.audio.engines import EngineUnavailable, SAPI5Engine


@pytest.mark.skipif(os.name != 'nt', reason='Actual SAPI synthesis requires Windows.')
def test_actual_installed_windows_sapi_voice(tmp_path):
    engine = SAPI5Engine()
    voices = engine.voices()
    assert voices, 'No usable installed Windows SAPI 5 voice is available.'
    selected = voices[0]
    target = engine.synthesize('This is a local Windows speech test.', tmp_path/'sapi.wav',
                              voice=selected.id, language=selected.languages[0])
    with wave.open(str(target),'rb') as source:
        assert source.getnframes() > 0
        assert any(source.readframes(source.getnframes()))
    # SelectVoice itself accepts substrings. Our actual helper must reject a
    # request that differs from the full installed name or its opaque ID.
    record = engine._records[selected.id]
    for name, identity in ((record['name'][:-1], record['id']),
                           (record['name'], record['id'] + '-not-installed')):
        rejected = tmp_path / 'wrong-voice.wav'
        with pytest.raises(EngineUnavailable):
            engine._call({'operation': 'speak', 'voice': name, 'voice_id': identity,
                          'text': 'Synthetic rejection probe.', 'output': str(rejected),
                          'rate': 0, 'volume': 100})
        assert not rejected.exists()
