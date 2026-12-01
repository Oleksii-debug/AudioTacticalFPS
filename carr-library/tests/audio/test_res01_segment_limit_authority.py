"""Static and callable local-engine request limits share one validated contract."""
from types import SimpleNamespace

import pytest
from carr_library.audio.engines import MAX_TEXT, VoiceRegistry, speech_segment_limit


@pytest.mark.parametrize('kind', ['static', 'legacy', 'cancellable'])
@pytest.mark.parametrize('limit', [None, 1, 400, 7000, MAX_TEXT, 0, -1, MAX_TEXT+1, True, False, 2.0, '400'])
def test_limit_authority(kind, limit):
    engine = SimpleNamespace(id='local')
    if kind == 'static':
        engine.max_segment_chars = limit
    elif kind == 'legacy':
        engine.segment_limit = lambda voice: limit
    else:
        def segment_limit(voice, *, cancelled):
            assert not cancelled()
            return limit
        engine.segment_limit = segment_limit
    registry = VoiceRegistry([engine])
    methods = [lambda: registry.segment_limit('local:voice'),
               lambda: speech_segment_limit(registry, 'local:voice', cancelled=lambda: False)]
    for get in methods:
        if limit is None or (type(limit) is int and 1 <= limit <= MAX_TEXT):
            assert get() == limit
        else:
            with pytest.raises(ValueError, match='invalid speech segment limit'):
                get()


@pytest.mark.parametrize('kind', ['static', 'legacy', 'cancellable'])
def test_cancel_after_resolving_limit(kind):
    stopped = False
    class Engine:
        id = 'local'
        @property
        def max_segment_chars(self):
            nonlocal stopped
            stopped = True
            return 400
    engine = Engine()
    if kind != 'static':
        def legacy(voice):
            nonlocal stopped
            stopped = True
            return 400
        def cancellable(voice, *, cancelled):
            assert not cancelled()
            return legacy(voice)
        engine.segment_limit = legacy if kind == 'legacy' else cancellable
    with pytest.raises(InterruptedError):
        VoiceRegistry([engine]).segment_limit('local:voice', cancelled=lambda: stopped)


def test_cancellation_precedes_engine_lookup():
    with pytest.raises(InterruptedError):
        VoiceRegistry([]).segment_limit('absent:voice', cancelled=lambda: True)


def test_adapter_type_error_is_not_retried():
    calls = []
    def limit(voice, *, cancelled):
        calls.append(voice)
        raise TypeError('adapter error')
    registry = VoiceRegistry([SimpleNamespace(id='local', segment_limit=limit)])
    with pytest.raises(TypeError, match='adapter error'):
        registry.segment_limit('local:voice')
    assert calls == ['local:voice']
