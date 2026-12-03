"""Reject partial or misbound inventories before presenting voice choices."""
import pytest
from carr_library.audio import engines


def voice(identity='local', token='one', *, owner=None):
    return engines.Voice(identity + ':' + token, 'Контрольний голос', ('uk-UA',),
                         identity if owner is None else owner)


class Adapter:
    def __init__(self, identity, response):
        self.id = identity
        self.response = response

    def voices(self, *, cancelled):
        return self.response()


def broken(error):
    yield voice()
    raise error('late inventory failure')


@pytest.mark.parametrize('error', [OSError, ValueError, RuntimeError, TimeoutError, TypeError])
def test_failed_lazy_inventory_never_publishes_partial_voice(error):
    local = Adapter('local', lambda: broken(error))
    independent = Adapter('other', lambda: (voice('other'),))
    registry = engines.VoiceRegistry([local, independent])
    assert registry.voices() == (voice('other'),)
    assert len(registry.notices) == 1
    assert registry.notices[0]['engine'] == 'local'
    assert registry.capabilities()[0] == {'engine': 'local', 'available': False, 'voices': 0}


@pytest.mark.parametrize('bad', [
    None, 42, 'not a voice', voice('other'), voice(owner='other'),
    voice(token=''), voice(token='  '), voice(),
])
def test_invalid_or_duplicate_record_rejects_complete_inventory(bad):
    local = Adapter('local', lambda: [voice(), bad])
    registry = engines.VoiceRegistry([local])
    assert registry.voices() == ()
    assert registry.notices[0]['engine'] == 'local'


@pytest.mark.parametrize('response', [None, 42])
def test_noniterable_response_is_isolated(response):
    registry = engines.VoiceRegistry([Adapter('local', lambda: response),
                                      Adapter('other', lambda: [voice('other')])])
    assert registry.voices() == (voice('other'),)
    assert registry.notices[0]['engine'] == 'local'


def test_late_cancel_stops_iteration_and_preserves_previous_snapshot():
    local = Adapter('local', lambda: [voice()])
    registry = engines.VoiceRegistry([local])
    old = registry.voices()
    cancelled = False
    continued = []

    def interrupted():
        nonlocal cancelled
        cancelled = True
        yield voice(token='new')
        continued.append(True)
        yield voice(token='unexpected')

    local.response = interrupted
    with pytest.raises(InterruptedError):
        registry.voices(refresh=True, cancelled=lambda: cancelled)
    assert continued == []
    assert registry.voices() is old
    assert registry.notices == []


def test_successful_generator_refresh_clears_failed_inventory_notice():
    local = Adapter('local', lambda: broken(OSError))
    registry = engines.VoiceRegistry([local])
    assert registry.voices() == ()
    assert registry.notices
    local.response = lambda: (v for v in (voice(), voice(token='two:variant')))
    assert registry.voices(refresh=True) == (voice(), voice(token='two:variant'))
    assert registry.notices == []


def test_legacy_adapter_and_distinct_engine_same_token_remain_supported():
    class Legacy:
        id = 'local'
        def voices(self):
            return [voice()]

    registry = engines.VoiceRegistry([Legacy(), Adapter('other', lambda: [voice('other')])])
    assert registry.voices() == (voice(), voice('other'))
    assert registry.notices == []
