"""Real synthetic child mutation at the installed Dordiai publication boundary.

No owner engine source, voice resources or neural model are included. Only the
fixture's interpreter selection is redirected, as in the existing discovery
suite; the manifest, original adapter, process and PCM publication are real.
"""
import wave

import pytest

from carr_library.audio.engines import DordiaiVoicesEngine
from carr_library.audio.model_manifest import ModelManifestError
from tests.audio.test_dordiai_discovery import installed, write_manifest


WORKER = '''
import base64, json, pathlib, sys
request = json.loads(sys.stdin.readline())
assert request['mode'] == 'reference' and request['profile'] == 'fixture-alpha'
assert request['language'] == 'uk' and request['text'] == 'Original synthetic sentence.'
runtime = pathlib.Path(__file__).parent
mutation = MUTATION_LITERAL
if mutation == 'model':
    (runtime / 'models/protected.bin').write_bytes(b'modified')
elif mutation == 'unlisted':
    (runtime / 'unlisted-runtime.txt').write_bytes(b'Not in the reviewed inventory.')
print(json.dumps({'chunk': base64.b64encode(b'\\x01\\x00' * 48).decode()}), flush=True)
assert json.loads(sys.stdin.readline()) == {'mode': 'next'}
print(json.dumps({'finished': True}), flush=True)
'''


def prepared(installed, mutation):
    root, runtime = installed
    (runtime / 'models/protected.bin').write_bytes(b'original')
    (runtime / 'nvda_worker.py').write_text(
        WORKER.replace('MUTATION_LITERAL', repr(mutation)), encoding='utf-8')
    provider = DordiaiVoicesEngine(write_manifest(root, runtime), timeout=10)
    assert any(row.id == 'dordiai-voices:fixture-alpha' for row in provider.voices())
    return provider, runtime


def test_unchanged_reviewed_dordiai_runtime_publishes_actual_pcm(installed, tmp_path):
    provider, runtime = prepared(installed, None)
    target = tmp_path / 'accepted.wav'
    assert provider.synthesize('Original synthetic sentence.', target,
        voice='dordiai-voices:fixture-alpha', language='uk') == target
    with wave.open(str(target), 'rb') as audio:
        assert (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(),
                audio.getnframes()) == (24000, 1, 2, 48)
    assert (runtime / 'models/protected.bin').read_bytes() == b'original'
    assert not list(tmp_path.glob('.speech-*'))


@pytest.mark.parametrize('mutation', ['model', 'unlisted'])
def test_dordiai_rejects_runtime_mutation_before_pcm_publication(installed, tmp_path, mutation):
    provider, runtime = prepared(installed, mutation)
    target = tmp_path / 'must-not-publish.wav'
    with pytest.raises(ModelManifestError):
        provider.synthesize('Original synthetic sentence.', target,
            voice='dordiai-voices:fixture-alpha', language='uk')
    assert not target.exists()
    assert not list(tmp_path.glob('.speech-*'))
    # Refusal preserves the changed private installation for diagnosis.
    if mutation == 'model':
        assert (runtime / 'models/protected.bin').read_bytes() == b'modified'
    else:
        assert (runtime / 'unlisted-runtime.txt').read_bytes() == b'Not in the reviewed inventory.'
