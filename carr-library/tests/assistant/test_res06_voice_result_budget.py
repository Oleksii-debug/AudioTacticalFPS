"""Budget the typed voice catalogue before retaining more rows."""
from types import SimpleNamespace
import pytest
from carr_library.assistant import local_tools
from carr_library.assistant.models import canonical


def voice(identity='fixture:one', name='Голос "🎵"', languages=('uk', 'en')):
    return SimpleNamespace(id=identity, name=name, languages=languages)


def discover(voices, budget=8 * 1024**2, limit=100):
    service = SimpleNamespace(production=SimpleNamespace(voices=lambda **kwargs: voices()))
    step = SimpleNamespace(tool='voice.list', arguments={'limit': limit})
    return local_tools.execute(service, step, SimpleNamespace(max_bytes=budget),
                               workspace=None, cancelled=lambda: False)


def size(result):
    return len(canonical(result).encode('utf-8'))


def test_impossible_budget_never_calls_catalogue():
    calls = []
    def catalogue():
        calls.append(True)
        return iter(())
    with pytest.raises(ValueError, match='reviewed byte budget'):
        discover(catalogue, budget=1)
    assert calls == []


def test_over_budget_row_does_not_request_next_voice():
    seen = []
    def catalogue():
        seen.append(1)
        yield voice(languages=('uk-' + 'x'*100,) * 20)
        seen.append(2)
        yield voice('fixture:two')
    with pytest.raises(ValueError, match='reviewed byte budget'):
        discover(catalogue, budget=256)
    assert seen == [1]


def test_cumulative_budget_stops_before_third_voice():
    first = voice()
    second = voice('fixture:two')
    one = discover(lambda: iter([first]))
    seen = []
    def catalogue():
        for item in (first, second, voice('fixture:three')):
            seen.append(item.id)
            yield item
    with pytest.raises(ValueError, match='reviewed byte budget'):
        discover(catalogue, budget=size(one))
    assert seen == [first.id, second.id]


@pytest.mark.parametrize('count,limit', [(0,1),(1,1),(2,1),(2,2),(3,2)])
def test_exact_utf8_envelope_and_one_byte_under(count, limit):
    rows = [voice(f'fixture:{i}', name='Голос "🎵"\\', languages=('uk', 'en')) for i in range(count)]
    catalogue = lambda: iter(rows)
    expected = discover(catalogue, limit=limit)
    assert expected['truncated'] == (count > limit)
    assert discover(catalogue, budget=size(expected), limit=limit) == expected
    with pytest.raises(ValueError, match='reviewed byte budget'):
        discover(catalogue, budget=size(expected)-1, limit=limit)
