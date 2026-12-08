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



def _text_inventory_fixture():
    # Synthetic NFD inventory: the presence of the acute token and consonant
    # tokens does not imply a valid Ukrainian stress placement.
    import unicodedata
    alphabet = 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюя'
    admitted = unicodedata.normalize('NFD', alphabet + alphabet.upper() + ' \u0301')
    return {'phoneme_type': 'text', 'phoneme_id_map': {ch: [i + 1] for i, ch in enumerate(sorted(set(admitted)))}}


@pytest.mark.parametrize('word', [
    'г\u0301олос', 'к\u0301нига', 'Г\u0301олос', 'К\u0301нига',
    'г\u0341олос', 'к\u0341нига', 'Г\u0341олос', 'К\u0341нига',
    'ѓолос', 'ќнига', 'Ѓолос', 'Ќнига',
])
@pytest.mark.parametrize('route', ['inventory', 'parent-module', 'parent-standalone'])
def test_text_inventory_rejects_canonical_consonant_stress(word, route):
    config = _text_inventory_fixture()
    with pytest.raises(ValueError, match='supported letters'):
        if route == 'inventory':
            worker.prepare_ukrainian_text_inventory(word, config)
        else:
            worker.prepare_ukrainian_piper_request(
                word, config, cli='python-module' if route == 'parent-module' else 'standalone')


@pytest.mark.parametrize('source,expected', [
    ('го́лос', 'го́лос'), ('кни́га', 'кни́га'), ('Го́лос', 'Го́лос'),
    ('Кни́га', 'Кни́га'), ('і\u0308\u0301жа', 'ї́жа'), ('ї́жа', 'ї́жа'),
    ('го\u0341лос', 'го́лос'), ('голос книга', 'голос книга'),
    ('за́мок замо́к', 'за́мок замо́к'), ('йо́го', 'йо́го'),
])
@pytest.mark.parametrize('route', ['inventory', 'parent-module', 'parent-standalone'])
def test_text_inventory_preserves_valid_stress_and_plain_words(source, expected, route):
    config = _text_inventory_fixture()
    if route == 'inventory':
        actual = worker.prepare_ukrainian_text_inventory(source, config)
    else:
        actual = worker.prepare_ukrainian_piper_request(
            source, config, cli='python-module' if route == 'parent-module' else 'standalone')
    assert actual == expected


@pytest.mark.parametrize('source,expected', [
    ('за\u0341мок', 'за́мок'), ('замо\u0341к', 'замо́к'),
    ('і\u0308\u0341жа', 'ї́жа'), ('п’Я\u0341ть', 'п’Я́ть'),
    ('Cafe\u0341, за\u0341мок', 'Cafe\u0341, за́мок'),
    ('[[за\u0341мок]] за\u0341мок', '[[за\u0341мок]] за́мок'),
    ('Cafe\u0341Україна', 'Cafe\u0341Україна'),
    ('Cafe\u0341', 'Cafe\u0341'),
])
def test_espeak_canonical_acute_alias_parent(source, expected):
    assert worker.prepare_ukrainian_piper_request(source, {}, cli='python-module') == expected


@pytest.mark.parametrize('source,expected', [
    ('за\u0341мок', '[[zˈamok]]'), ('замо\u0341к', '[[zamˈok]]'),
    ('Cafe\u0341, за\u0341мок', 'Cafe\u0341, [[zˈamok]]'),
    ('[[за\u0341мок]] за\u0341мок', '[[за\u0341мок]] [[zˈamok]]'),
])
def test_espeak_canonical_acute_alias_worker(source, expected):
    calls = []
    def phonemize(locale, word):
        calls.append((locale, word))
        return [list('zamok')]
    assert worker.prepare_ukrainian_stress(source, {}, phonemize) == expected
    assert calls == [('uk', 'замок')]


@pytest.mark.parametrize('word', [
    '\u0341замок', 'з\u0341амок', 'за\u0341\u0341мок', 'за́\u0341мок',
    'п’\u0341ять', 'Xза\u0341мок', 'за\u0341мок2', 'за\u0323\u0341',
    'за\u0341\u0323', 'за\u0323\u0341мок',
])
@pytest.mark.parametrize('route', ['parent', 'worker'])
def test_espeak_reject_malformed_acute_alias(word, route):
    def no_phonemizer(*args):
        pytest.fail('Malformed alias reached phonemizer')
    with pytest.raises(ValueError):
        if route == 'parent':
            worker.prepare_ukrainian_piper_request(word, {}, cli='python-module')
        else:
            worker.prepare_ukrainian_stress(word, {}, no_phonemizer)


def test_standalone_espeak_refuses_alias_instead_of_silent_fallback():
    with pytest.raises(ValueError, match='reviewed Python-module'):
        worker.prepare_ukrainian_piper_request('за\u0341мок', {}, cli='standalone')


@pytest.mark.parametrize('missing', ['ˈ', 'z', 'a', 'm', 'o', 'k'])
def test_espeak_generated_ipa_requires_every_model_phone(missing):
    inventory = {phone: [i + 3] for i, phone in enumerate('zamokˈ') if phone != missing}
    with pytest.raises(ValueError, match='cannot represent'):
        worker.prepare_ukrainian_stress('за́мок',
            {'phoneme_type': 'espeak', 'phoneme_id_map': inventory},
            lambda *_: [list('zamok')])


@pytest.mark.parametrize('invalid', [[], None, [True], [-1], ['9'], 9])
def test_espeak_rejects_invalid_generated_stress_ids(invalid):
    inventory = {phone: [i + 3] for i, phone in enumerate('zamokˈ')}
    inventory['ˈ'] = invalid
    with pytest.raises(ValueError, match='cannot represent'):
        worker.prepare_ukrainian_stress('замо́к',
            {'phoneme_type': 'espeak', 'phoneme_id_map': inventory},
            lambda *_: [list('zamok')])


@pytest.mark.parametrize('inventory', [None, [], 'invalid'])
def test_espeak_rejects_invalid_inventory(inventory):
    with pytest.raises(ValueError, match='invalid phoneme inventory'):
        worker.prepare_ukrainian_stress('за́мок',
            {'phoneme_type': 'espeak', 'phoneme_id_map': inventory},
            lambda *_: pytest.fail('Invalid inventory reached the phonemizer'))


def test_espeak_complete_inventory_preserves_generated_stress_and_other_text():
    inventory = {phone: [i + 3] for i, phone in enumerate('zamokˈ')}
    config = {'phoneme_type': 'espeak', 'phoneme_id_map': inventory}
    text = 'Café, за́мок замо́к. [[raw]]'
    assert worker.prepare_ukrainian_stress(text, config, lambda *_: [list('zˈamok')]) == (
        'Café, [[zˈamok]] [[zamˈok]]. [[raw]]')
    assert worker.prepare_ukrainian_stress('Unmarked', config, lambda *_: pytest.fail('Unmarked')) == 'Unmarked'
