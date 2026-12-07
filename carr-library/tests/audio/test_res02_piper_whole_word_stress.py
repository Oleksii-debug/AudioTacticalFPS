"""Whole-word Ukrainian stress admission; synthetic phonemizer, not inference."""
import pytest
from carr_library.audio import piper_module_worker as worker


@pytest.mark.parametrize('word', [
    'за́м\u0323ок', 'за\u0323мо́к', 'за́м\u034fок', 'за\u20ddмо́к',
    'Xза́мок', 'за́мокX', '2за́мок', 'за́мок2', 'за́мок_2',
    'а́\U000e0100', 'і\u0308\u0301жа\u0323',
])
@pytest.mark.parametrize('route', ['parent', 'worker'])
def test_reject_partial_word_before_phonemization(word, route):
    def no_phonemizer(*args):
        pytest.fail('A partial Ukrainian word reached the phonemizer')
    with pytest.raises(ValueError, match='complete Ukrainian word'):
        if route == 'parent':
            worker.prepare_ukrainian_piper_request(word, {}, cli='python-module')
        else:
            worker.prepare_ukrainian_stress(word, {}, no_phonemizer)


@pytest.mark.parametrize('source,expected', [
    ('Café, за́мок', 'Café, за́мок'),
    ('[[за́м\u0323ок]]', '[[за́м\u0323ок]]'),
    ('і\u0308\u0301жа', 'ї́жа'),
    ('«за́мок»', '«за́мок»'),
    ('за́мок-за́мок', 'за́мок-за́мок'),
    ('JoséУкраїна', 'JoséУкраїна'),
    ('за́мок 42', 'за́мок 42'),
    ('П’Я́ТЬ', 'П’Я́ТЬ'),
])
def test_preserve_existing_boundaries(source, expected):
    assert worker.prepare_ukrainian_piper_request(source, {}, cli='python-module') == expected


def test_worker_preserves_foreign_accent_and_converts_whole_word():
    assert worker.prepare_ukrainian_stress(
        'Café, за́мок', {}, lambda *_: [list('zamok')]) == 'Café, [[zˈamok]]'


@pytest.mark.parametrize('separator', [
    '\u00ad', '\u200c', '\u200d', '\u203f', '\u2040', '\u2054',
    '\ufe33', '\uff3f', "'", '’', 'ʼ',
])
@pytest.mark.parametrize('template', [
    'X{sep}за́мок', 'за́мок{sep}X', '2{sep}за́мок', 'за́мок{sep}2',
])
@pytest.mark.parametrize('route', ['parent', 'worker'])
def test_reject_hidden_token_continuation(separator, template, route):
    source = template.format(sep=separator)
    def no_phonemizer(*args):
        pytest.fail('A partial marked word reached the phonemizer')
    with pytest.raises(ValueError, match='complete Ukrainian word'):
        if route == 'parent':
            worker.prepare_ukrainian_piper_request(source, {}, cli='python-module')
        else:
            worker.prepare_ukrainian_stress(source, {}, no_phonemizer)


@pytest.mark.parametrize('source,expected', [
    ('«за́мок»', '«за́мок»'), ("'за́мок'", "'за́мок'"),
    ('’за́мок’', '’за́мок’'), ('П’Я́ТЬ', 'П’Я́ТЬ'),
    ('пʼя́ть', 'пʼя́ть'), ("п'я́ть", "п'я́ть"),
    ('і\u0308\u0301жа', 'ї́жа'), ('Café, за́мок', 'Café, за́мок'),
    ('за́мок-за́мок', 'за́мок-за́мок'), ('[[Xʼза́мок]]', '[[Xʼза́мок]]'),
    ('за́мок\u200bX', 'за́мок\u200bX'), ('за́мок 2', 'за́мок 2'),
    ("A 'за́мок' B", "A 'за́мок' B"), ('за́мок, X', 'за́мок, X'),
])
def test_preserve_delimiters_and_existing_ipa(source, expected):
    assert worker.prepare_ukrainian_piper_request(source, {}, cli='python-module') == expected
