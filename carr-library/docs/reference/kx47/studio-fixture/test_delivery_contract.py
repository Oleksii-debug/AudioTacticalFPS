"""Regression for sparse language overrides and actual synthesis routing."""
import pytest

from verify_selective_render import (
    PAUSE_FRAMES, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES,
    verify_delivery_events, verify_synthesis_requests,
)


def events_for(profiles, overrides):
    return [dict(delivery={'profile': profile}, pause_after_frames=PAUSE_FRAMES[profile],
                 **({'language': override} if override is not None else {}))
            for profile, override in zip(profiles, overrides)]


@pytest.mark.parametrize('count', [1, 5, 24])
def test_inherited_role_language_is_not_a_timeline_override(count):
    profiles = tuple(SHORT_PROFILES[i % 5] for i in range(count))
    overrides = (None,) * count
    verify_delivery_events(events_for(profiles, overrides), profiles, overrides)


def test_short_explicit_override_survives():
    verify_delivery_events(events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES),
                           SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


@pytest.mark.parametrize('index', [0, 2, 3, 4])
@pytest.mark.parametrize('value', [None, 'en', 'uk'])
def test_unexpected_override_rejected(index, value):
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    events[index]['language'] = value
    with pytest.raises(AssertionError, match='language override'):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


@pytest.mark.parametrize('value', [None, 'en', '', 'UK'])
def test_wrong_explicit_override_rejected(value):
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    events[1]['language'] = value
    with pytest.raises(AssertionError, match='language override'):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


def test_missing_explicit_override_rejected():
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    del events[1]['language']
    with pytest.raises(AssertionError, match='language override'):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


@pytest.mark.parametrize('field', ['delivery', 'pause_after_frames', 'count'])
def test_other_delivery_authority_remains(field):
    events = events_for(SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)
    if field == 'count':
        events.pop()
    elif field == 'delivery':
        events[0][field] = {'profile': 'dry'}
    else:
        events[0][field] += 1
    with pytest.raises(AssertionError):
        verify_delivery_events(events, SHORT_PROFILES, SHORT_LANGUAGE_OVERRIDES)


def test_synthesis_routing_uses_voice_language_and_text():
    expected = [('fixture:guide', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт')]
    verify_synthesis_requests(expected, expected)


@pytest.mark.parametrize('bad', [
    [('fixture:guide', 'uk', 'Hello'), ('fixture:guest', 'uk', 'Привіт')],
    [('fixture:guest', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт')],
    [('fixture:guide', 'en', 'Wrong'), ('fixture:guest', 'uk', 'Привіт')],
    [('fixture:guest', 'uk', 'Привіт'), ('fixture:guide', 'en', 'Hello')],
    [('fixture:guide', 'en', 'Hello')],
    [('fixture:guide', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт'),
     ('fixture:guest', 'uk', 'Привіт')],
])
def test_wrong_actual_synthesis_routing_rejected(bad):
    expected = [('fixture:guide', 'en', 'Hello'), ('fixture:guest', 'uk', 'Привіт')]
    with pytest.raises(AssertionError, match='routing mismatch'):
        verify_synthesis_requests(bad, expected)
