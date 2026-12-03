"""Real saved-job validator, no runtime launch or filesystem admission."""
from hashlib import sha256

import pytest

from carr_library.assistant import models
from carr_library.assistant.models import Plan, Scope, Step, canonical
from carr_library.assistant.validation import validate_state_document


def record(tmp_path):
    scope = Scope(max_seconds=.25, max_steps=1, max_files=1)
    plan = Plan(scope, (Step('audio.plan', {'text': 'Привіт! Hello.',
        'voice_ids': ['sapi5:fixture'], 'language': 'uk'}),))
    return {'schema': 'carr-assistant-job/1', 'id': 'a' * 32,
            'data_dir': str(tmp_path / 'private'), 'plan': plan.to_dict(),
            'plan_sha256': plan.digest, 'created': '2026-11-30T12:00:00+00:00',
            'updated': '2026-11-30T12:00:00+00:00', 'status': 'queued',
            'message': '', 'workspace': None,
            'steps': [{'status': 'pending', 'intent': {}, 'result': None, 'message': ''}]}


def decode(value):
    value['plan_sha256'] = sha256(canonical(value['plan']).encode('utf-8')).hexdigest()
    return validate_state_document(value['id'] + '.json', canonical(value))


@pytest.mark.parametrize('seconds', [10**400, -(10**400), True, 0, -1])
def test_invalid_saved_time_allowance_is_a_value_error(tmp_path, seconds):
    value = record(tmp_path)
    value['plan']['scope']['max_seconds'] = seconds
    with pytest.raises(ValueError, match='checkpoint time budget'):
        decode(value)


@pytest.mark.parametrize('tool', [[], {}, ['audio.plan']])
def test_saved_nonstring_tool_is_a_value_error(tmp_path, tool):
    value = record(tmp_path)
    value['plan']['steps'][0]['tool'] = tool
    with pytest.raises(ValueError, match='tool is not allowed'):
        decode(value)


def test_saved_review_plan_remains_pending_and_does_not_touch_disk(tmp_path, monkeypatch):
    value = record(tmp_path)
    def forbidden(*args, **kwargs):
        raise AssertionError('Structural checkpoint validation accessed live filesystem paths')
    monkeypatch.setattr(models, 'local_path', forbidden)
    assert decode(value) == value
    assert value['steps'][0]['status'] == 'pending'
    assert not list(tmp_path.iterdir())
