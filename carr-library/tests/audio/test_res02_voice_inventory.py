import json
from types import SimpleNamespace
import pytest
from carr_library.audio import engines


def voice(identity):
    return engines.Voice(identity + ':one', 'Контрольний голос', ('uk-UA',), identity)


class Engine:
    def __init__(self, identity):
        self.id = identity
        self.error = None
        self.on_call = lambda: None

    def voices(self, *, cancelled):
        self.on_call()
        if self.error is not None:
            raise self.error
        return (voice(self.id),)


def failures(registry, identity):
    return [n for n in registry.notices if n['engine'] == identity]


@pytest.mark.parametrize('error', [OSError, ValueError, RuntimeError, TimeoutError])
def test_failed_refresh_does_not_accumulate_stale_notices(error):
    engine = Engine('local')
    engine.error = error('failed')
    registry = engines.VoiceRegistry((engine,))
    for _ in range(3):
        assert registry.voices(refresh=True) == ()
        assert len(failures(registry, 'local')) == 1
    engine.error = None
    assert registry.voices(refresh=True) == (voice('local'),)
    assert failures(registry, 'local') == []
    assert registry.capabilities() == ({'engine':'local','available':True,'voices':1},)


def test_refresh_retains_unrelated_configuration_notices():
    a, b = Engine('one'), Engine('two')
    static = {'engine':'sapi4','available':False,'reason':'No validated helper'}
    registry = engines.VoiceRegistry((a,b), notices=(static,))
    a.error = OSError()
    assert registry.voices() == (voice('two'),)
    a.error = None
    b.error = RuntimeError()
    assert registry.voices(refresh=True) == (voice('one'),)
    assert registry.notices[0] is static
    assert failures(registry, 'one') == []
    assert len(failures(registry, 'two')) == 1
    assert registry.voices() == (voice('one'),)


@pytest.mark.parametrize('prior_failure', [False, True])
def test_cancelled_refresh_does_not_publish_partial_notice(prior_failure):
    a, b = Engine('one'), Engine('two')
    registry = engines.VoiceRegistry((a,b))
    if prior_failure:
        b.error = OSError()
    old = registry.voices()
    old_notices = list(registry.notices)
    a.error = RuntimeError()
    b.error = InterruptedError()
    with pytest.raises(InterruptedError):
        registry.voices(refresh=True)
    assert registry.voices() is old
    assert registry.notices == old_notices


@pytest.mark.parametrize('error', [OSError, ValueError, RuntimeError, TimeoutError])
def test_last_engine_error_must_not_hide_cancellation(error):
    engine = Engine('local')
    registry = engines.VoiceRegistry((engine,))
    old = registry.voices()
    state = [False]
    engine.on_call = lambda: state.__setitem__(0, True)
    engine.error = error()
    with pytest.raises(InterruptedError):
        registry.voices(refresh=True, cancelled=lambda: state[0])
    assert registry.voices() is old
    assert registry.notices == []


def row(token='voice', language='uk-UA'):
    return dict(id=token, name='Голос', language=language, version='fixture/1', default=True)


def sapi(monkeypatch, response, native):
    engine = engines.SAPI5Engine.__new__(engines.SAPI5Engine)
    engine.id = 'sapi5'
    engine._use_native = False
    engine._native_fallback = True
    engine._records = {'old':row('old')}
    engine._default = 'old'
    def call(*args, **kwargs):
        if isinstance(response, Exception):
            raise response
        return json.dumps(response).encode()
    engine._call = call
    engine._native_voices = lambda **kwargs: native
    monkeypatch.setattr(engines, 'find_spec', lambda name: object())
    return engine


@pytest.mark.parametrize('response', [[], engines.EngineUnavailable('unavailable')])
@pytest.mark.parametrize('invalid', [[row(), row()], [row(language='invalid language')], None])
def test_invalid_fallback_inventory_does_not_switch_backend(monkeypatch, response, invalid):
    engine = sapi(monkeypatch, response, invalid)
    with pytest.raises(engines.EngineUnavailable):
        engine.voices()
    assert not engine._use_native
    assert engine._default == 'old'
    assert engine._records == {'old':row('old')}


@pytest.mark.parametrize('fallback', [False,True])
@pytest.mark.parametrize('empty', [False,True])
def test_late_sapi_cancellation_preserves_prior_inventory(monkeypatch, fallback, empty):
    inventory = [] if empty else [row()]
    # Empty native inventory is a real result; force the fallback explicitly.
    engine = sapi(monkeypatch, engines.EngineUnavailable() if fallback else inventory, inventory)
    if not fallback:
        engine._native_fallback = False
    calls = [0]
    def cancelled():
        calls[0] += 1
        return calls[0] >= 2 + len(inventory)
    with pytest.raises(InterruptedError):
        engine.voices(cancelled=cancelled)
    assert engine._records == {'old':row('old')}
    assert engine._default == 'old'
    assert not engine._use_native


@pytest.mark.parametrize('response', [[], engines.EngineUnavailable()])
def test_successful_fallback_commits_voice_and_backend(monkeypatch, response):
    engine = sapi(monkeypatch, response, [row()])
    result = engine.voices()
    assert engine._use_native
    assert result[0].languages == ('uk-UA',)
    assert result[0].engine == 'sapi5'
    assert engine._default == result[0].id
