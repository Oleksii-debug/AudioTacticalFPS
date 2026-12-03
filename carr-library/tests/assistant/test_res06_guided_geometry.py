"""Review-to-narration geometry: no rendering or device calls."""
from hashlib import sha256

import pytest
from carr_library.assistant.models import Scope
from carr_library.assistant.planner import preview
from carr_library.audio.production import plan_narration


@pytest.mark.parametrize('source', [
    'Питання?\fВідповідь!', '\fFirst\f\fSecond\f',
    'First\r\nSecond\fThird\rFourth  ',
    'Narrator: Hello\n[pause 2]\f[role Alice voice="test"]\nAlice: Hi',
    ('Довгий розділ. ' * 1000) + '\f' + ('English chapter. ' * 1000) + '\f',
], ids=['uk-sections', 'empty-sections', 'mixed-newlines', 'literal-markup',
        'long-bilingual-sections'])
def test_original_source_geometry_matches_manual_plan(source):
    reviewed = preview('Озвуч: ' + source, Scope())
    candidate = plan_narration(reviewed.steps[0].arguments['text'], voice='sapi5:default', language='uk')
    manual = plan_narration(source, voice='sapi5:default', language='uk')
    assert candidate == manual
    assert sha256(candidate.original_script.encode()).digest() == sha256(source.encode()).digest()
    assert len(candidate.scenes) == len(source.split('\f'))
    for scene, segment in zip(candidate.scenes, source.split('\f')):
        assert ''.join(event.text for event in scene.events) == segment
        for event in scene.events:
            assert event.literal is True
            assert source[event.source_start:event.source_end] == event.text
            assert len(event.text) <= 7000


@pytest.mark.parametrize('invalid', ['first\vsecond', 'first\x1csecond'])
def test_unsupported_source_control_is_not_silently_normalized(invalid):
    reviewed = preview('Produce audio: ' + invalid, Scope())
    with pytest.raises(ValueError, match='control character'):
        plan_narration(reviewed.steps[0].arguments['text'])
