"""Preserve explicit availability in the typed local voice catalogue."""
from types import SimpleNamespace

import pytest

from carr_library.assistant import local_tools
from carr_library.assistant.models import canonical


def voice(identity='fixture:one', **metadata):
    return SimpleNamespace(id=identity, name='Голос 🎵', languages=('uk', 'en'), **metadata)


def discover(voices, *, budget=8 * 1024**2, limit=100):
    service = SimpleNamespace(production=SimpleNamespace(voices=lambda **kwargs: voices()))
    step = SimpleNamespace(tool='voice.list', arguments={'limit': limit})
    return local_tools.execute(service, step, SimpleNamespace(max_bytes=budget),
                               workspace=None, cancelled=lambda: False)


@pytest.mark.parametrize('available', [True, False])
def test_catalogue_preserves_explicit_boolean(available):
    result = discover(lambda: iter([voice(available=available)]))
    assert result['voices'][0]['available'] is available
    assert result['voices'][0]['languages'] == ['uk', 'en']


def test_legacy_adapter_does_not_invent_availability():
    result = discover(lambda: iter([voice()]))
    assert result['voices'] == [{'id': 'fixture:one', 'name': 'Голос 🎵',
                                 'languages': ['uk', 'en']}]


@pytest.mark.parametrize('available', [None, 0, 1, 'false', [], {}])
def test_rejects_malformed_availability_before_advancing(available):
    seen = []

    def catalogue():
        seen.append(1)
        yield voice(available=available)
        seen.append(2)
        yield voice('fixture:two', available=True)

    with pytest.raises(ValueError, match='boolean availability'):
        discover(catalogue)
    assert seen == [1]


@pytest.mark.parametrize('limit', [1, 2, 3])
def test_mixed_inventory_and_exact_utf8_budget(limit):
    rows = [voice(available=False), voice('fixture:two', available=True),
            voice('fixture:three')]
    catalogue = lambda: iter(rows)
    result = discover(catalogue, limit=limit)
    assert [row.get('available') for row in result['voices']] == [False, True, None][:limit]
    assert result['truncated'] == (limit < len(rows))
    size = len(canonical(result).encode('utf-8'))
    assert discover(catalogue, budget=size, limit=limit) == result
    with pytest.raises(ValueError, match='reviewed byte budget'):
        discover(catalogue, budget=size-1, limit=limit)
