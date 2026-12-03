"""Synthetic Unicode admission tests, not Piper inference or listening evidence."""
import pytest

from carr_library.audio import piper_module_worker as worker


@pytest.mark.parametrize('word', [
    'ма\u0301\u0306ма',  # breve after a marked vowel
    'м\u0308а\u0301ма',  # diaeresis on a consonant before the stress
    'і\u0301\u0308жа',  # wrong order of diaeresis and explicit stress
    'ма\u0301\u0308ма',  # diaeresis on а
    'й\u0308о\u0301го',  # diaeresis on й
    'и\u0306\u0308о\u0301',  # extra diaeresis after a valid й pair
])
@pytest.mark.parametrize('route', ['parent', 'worker'])
def test_invalid_combining_mark_cannot_split_a_marked_word(word, route):
    def no_phonemizer(*args):
        pytest.fail('A malformed Ukrainian word reached the phonemizer')

    with pytest.raises(ValueError, match='combining marks'):
        if route == 'parent':
            worker.prepare_ukrainian_piper_request(word, {'phoneme_type': 'espeak'}, cli='python-module')
        else:
            worker.prepare_ukrainian_stress(word, {'phoneme_type': 'espeak'}, no_phonemizer)


@pytest.mark.parametrize(('text', 'expected'), [
    ('і\u0308\u0301жа', 'ї\u0301жа'),
    ('и\u0306о\u0301го', 'йо\u0301го'),
    ('І\u0308\u0301ЖА', 'Ї\u0301ЖА'),
    ('И\u0306о\u0301го', 'Йо\u0301го'),
    ('і\u0308жа та за\u0301мок', 'і\u0308жа та за\u0301мок'),
    ('Cafe\u0301, 42: за\u0301мок', 'Cafe\u0301, 42: за\u0301мок'),
    ('[[і\u0301\u0308жа]]', '[[і\u0301\u0308жа]]'),
])
def test_valid_or_non_target_text_is_not_damaged(text, expected):
    assert worker.prepare_ukrainian_piper_request(
        text, {'phoneme_type': 'espeak'}, cli='python-module') == expected


def test_explicit_homograph_stress_maps_to_different_vowels():
    calls = []

    def phonemize(language, word):
        calls.append((language, word))
        return [list('zɑmˈɔk')]

    source = 'за\u0301мок / замо\u0301к, English 42'
    assert worker.prepare_ukrainian_stress(source, {'phoneme_type': 'espeak'}, phonemize) == (
        '[[zˈɑmɔk]] / [[zɑmˈɔk]], English 42')
    assert calls == [('uk', 'замок'), ('uk', 'замок')]
