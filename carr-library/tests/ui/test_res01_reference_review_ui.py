"""Programmatic dialogue tests: exact reference review, not wx/NVDA evidence."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from carr_library.ui.voice_profiles import VoiceProfilesDialog


class Control:
    def __init__(self, value=None, index=0):
        self.value, self.index, self.enabled = value, index, None

    def GetValue(self):
        return self.value

    def GetSelection(self):
        return self.index

    def Enable(self, value):
        self.enabled = bool(value)


def dialog():
    obj = VoiceProfilesDialog.__new__(VoiceProfilesDialog)
    audio = dict(peak=.25, clipped=False, channels=1, sample_rate=24000,
                 frames=24000, duration_seconds=1.)
    row = dict(reference=dict(sha256='a'*64, size_bytes=48044), audio=audio, languages=['uk'])
    obj.rows = (dict(id='fixture', state='prepared', versions=[row]),)
    obj.review = SimpleNamespace(sha256='a'*64, size_bytes=48044, audio=deepcopy(audio))
    obj.list = Control()
    obj.voice_choice = Control()
    obj.voices = (SimpleNamespace(id='carrier:one'),)
    obj.registry = object()
    obj.revision = 7
    obj._alive = True
    obj.current = lambda: True
    obj.fields = {key: Control(value) for key, value in dict(local=True, listened=True,
                   output_languages='ja, pl', languages_listened=True).items()}
    obj.buttons = {key: Control() for key in ('save','version','preview','bind','revoke','export','delete','cancel','close')}
    obj.messages, obj.calls, obj.stops = [], [], []
    obj.report = obj.messages.append
    obj.stop_preview = lambda: obj.stops.append(True)
    obj.store = SimpleNamespace(bind=lambda *args, **kwargs: obj.calls.append((args, kwargs)))
    obj.session = SimpleNamespace(busy=False, closed=False, close_requested=False, stopped=lambda: False,
        submit=lambda title, work, completed, kind: work())
    return obj


@pytest.mark.parametrize('change', ['missing','other-wav','size','audio','revoked','deleted'])
def test_bind_button_and_handler_require_review_of_selected_reference(change):
    obj = dialog()
    if change == 'missing':
        obj.review = None
    elif change == 'other-wav':
        obj.review.sha256 = 'b'*64
    elif change == 'size':
        obj.review.size_bytes += 2
    elif change == 'audio':
        obj.review.audio['peak'] = .5
    elif change == 'revoked':
        obj.rows[0]['state'] = 'revoked'
    elif change == 'deleted':
        obj.rows[0].update(state='deleted', versions=[])
    obj.controls()
    obj.bind_voice()
    assert obj.buttons['bind'].enabled is False
    assert not obj.calls and not obj.stops
    assert obj.messages


def test_exact_review_can_bind_two_other_languages_without_mutating_reference():
    obj = dialog()
    before = deepcopy(obj.rows)
    obj.controls()
    obj.bind_voice()
    assert obj.buttons['bind'].enabled is True
    assert len(obj.calls) == len(obj.stops) == 1
    args, kwargs = obj.calls[0]
    assert args == ('fixture', obj.registry, 'carrier:one')
    assert kwargs['expected_revision'] == 7
    assert kwargs['consent_confirmed'] is True and kwargs['reference_reviewed'] is True
    assert kwargs['output_languages'] == kwargs['listened_languages'] == ['ja','pl']
    assert obj.rows == before
