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


@pytest.mark.parametrize('changes', [
    {'name': None}, {'name': '  '}, {'languages': 'uk'}, {'languages': None},
    {'languages': ('uk', 42)}, {'languages': (' ',)}, {'languages': ()},
    {'languages': ['uk']}, {'available': 1}, {'available': 'false'},
    {'controls': 'volume'}, {'controls': (None,)}, {'controls': ['volume']},
    {'reason': None}, {'license': None}, {'revision': object()},
])
def test_invalid_voice_fields_cannot_break_independent_voice_choices(changes):
    from dataclasses import replace

    malformed = replace(voice(token='malformed'), **changes)
    local = Adapter('local', lambda: iter((voice(), malformed)))
    independent = Adapter('other', lambda: (voice('other'),))
    registry = engines.VoiceRegistry([local, independent])
    assert registry.voices() == (voice('other'),)
    assert [row['engine'] for row in registry.notices] == ['local']
    assert registry.capabilities()[0]['available'] is False


def test_unavailable_voice_remains_diagnostic_but_does_not_count_as_usable():
    from dataclasses import replace

    unavailable = replace(voice(), available=False, languages=(), reason='Model absent.')
    registry = engines.VoiceRegistry([Adapter('local', lambda: (unavailable,))])
    assert registry.voices() == (unavailable,)
    assert registry.capabilities() == ({'engine': 'local', 'available': False, 'voices': 0,
                                        'reason': 'No usable installed voices were enumerated.'},)


def test_mixed_inventory_counts_only_usable_voices_without_losing_metadata():
    from dataclasses import replace

    usable = replace(voice(), languages=('uk-UA', 'en-US'), controls=())
    unavailable = replace(voice(token='missing'), available=False, reason='Not installed.')
    registry = engines.VoiceRegistry([Adapter('local', lambda: (unavailable, usable))])
    assert registry.voices() == (unavailable, usable)
    assert registry.capabilities() == ({'engine': 'local', 'available': True, 'voices': 1},)



@pytest.mark.parametrize('changes', [
    {'id': 'local:\ud800'}, {'name': '\udfff'}, {'languages': ('uk\ud800',)},
    {'controls': ('rate\udfff',)}, {'reason': '\ud800'}, {'license': '\udfff'},
    {'revision': '\ud800'},
])
def test_non_scalar_voice_metadata_cannot_escape_inventory(changes):
    from dataclasses import replace

    malformed = replace(voice(token='malformed'), **changes)
    local = Adapter('local', lambda: (voice(), malformed))
    independent = Adapter('other', lambda: (voice('other'),))
    registry = engines.VoiceRegistry([local, independent])
    assert registry.voices() == (voice('other'),)
    assert [row['engine'] for row in registry.notices] == ['local']


def test_valid_combining_and_supplementary_voice_metadata_stays_exact():
    from dataclasses import replace

    valid = replace(voice(), name='украї́нська 🎙', reason='Тест 🎵', revision='v1')
    registry = engines.VoiceRegistry([Adapter('local', lambda: (valid,))])
    assert registry.voices() == (valid,)
    assert registry.notices == []


@pytest.mark.parametrize('count', [0, 1, 4096])
def test_inventory_at_or_below_budget_is_not_truncated(count):
    local = Adapter('local', lambda: (voice(token=str(n)) for n in range(count)))
    registry = engines.VoiceRegistry([local])
    assert len(registry.voices()) == count
    assert registry.notices == []


def test_excess_inventory_is_rejected_without_consuming_remainder():
    consumed = []

    def excess():
        for n in range(5000):
            consumed.append(n)
            yield voice(token=str(n))

    registry = engines.VoiceRegistry([Adapter('local', excess),
                                      Adapter('other', lambda: (voice('other'),))])
    assert registry.voices() == (voice('other'),)
    assert len(consumed) == 4097
    assert [row['engine'] for row in registry.notices] == ['local']


def test_valid_refresh_recovers_from_over_budget_inventory():
    local = Adapter('local', lambda: (voice(token=str(n)) for n in range(4097)))
    registry = engines.VoiceRegistry([local])
    assert registry.voices() == ()
    assert registry.notices
    local.response = lambda: (voice(),)
    assert registry.voices(refresh=True) == (voice(),)
    assert registry.notices == []
