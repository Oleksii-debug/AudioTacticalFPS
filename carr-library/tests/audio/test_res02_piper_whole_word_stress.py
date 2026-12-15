"""Whole-word Ukrainian stress admission; synthetic phonemizer, not inference."""
import unicodedata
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


def inventory():
    return {'phoneme_type': 'espeak', 'num_symbols': 32,
            'phoneme_id_map': dict(zip('_^$zamokˈ', ([i] for i in range(9))))}


@pytest.mark.parametrize('bad_ids', [[32], [1000000], [8, 32], [0], [1], [2], [8, 0]])
def test_generated_stress_ids_must_not_alias_controls_or_exceed_model(bad_ids):
    config = inventory()
    config['phoneme_id_map']['ˈ'] = bad_ids
    with pytest.raises(ValueError, match='cannot represent'):
        worker.prepare_ukrainian_stress('за́мок', config, lambda *_: [list('zamok')])


@pytest.mark.parametrize('bad_size', [None, False, 0, -1, 2.5, '32'])
def test_invalid_declared_symbol_count_fails_before_phonemization(bad_size):
    config = inventory()
    config['num_symbols'] = bad_size
    with pytest.raises(ValueError, match='symbol count'):
        worker.prepare_ukrainian_stress('за́мок', config, lambda *_: pytest.fail('invalid size reached phonemizer'))


@pytest.mark.parametrize('phone', ['z', 'a', 'm', 'o', 'k'])
def test_every_generated_phone_must_fit_declared_model(phone):
    config = inventory()
    config['phoneme_id_map'][phone] = [32]
    with pytest.raises(ValueError, match='cannot represent'):
        worker.prepare_ukrainian_stress('замо́к', config, lambda *_: [list('zamok')])


@pytest.mark.parametrize('ids', [[31], [8, 31]])
def test_valid_highest_id_and_multiple_ids(ids):
    config = inventory()
    config['phoneme_id_map']['ˈ'] = ids
    assert worker.prepare_ukrainian_stress('за́мок замо́к. [[raw]]', config,
        lambda *_: [list('zamok')]) == '[[zˈamok]] [[zamˈok]]. [[raw]]'


def test_existing_map_only_helper_stays_compatible():
    config = inventory()
    del config['num_symbols']
    assert worker.prepare_ukrainian_stress('за́мок', config, lambda *_: [list('zamok')]) == '[[zˈamok]]'


@pytest.mark.parametrize('bad_control', [[], None, [True], [-1], [32], ['1']])
def test_invalid_control_ids_fail_before_phonemization(bad_control):
    config = inventory()
    config['phoneme_id_map']['^'] = bad_control
    with pytest.raises(ValueError, match='sequence control IDs'):
        worker.prepare_ukrainian_stress('за́мок', config, lambda *_: pytest.fail('invalid control reached phonemizer'))


def test_nonstandard_declared_control_id_is_reserved():
    config = inventory()
    config['phoneme_id_map']['$'] = [29]
    config['phoneme_id_map']['ˈ'] = [29]
    with pytest.raises(ValueError, match='cannot represent'):
        worker.prepare_ukrainian_stress('замо́к', config, lambda *_: [list('zamok')])


def test_unmarked_text_is_not_changed_by_stress_specific_validation():
    config = inventory()
    config['num_symbols'] = 0
    assert worker.prepare_ukrainian_stress('Україна, 42. [[raw]]', config,
        lambda *_: pytest.fail('unmarked text reached phonemizer')) == 'Україна, 42. [[raw]]'


def _text_id_inventory():
    tokens = '_^$' + ''.join(sorted(set(unicodedata.normalize('NFD', "за́мок їйп'ять"))))
    return {'phoneme_type': 'text', 'num_symbols': 64,
            'phoneme_id_map': {ch: [i] for i, ch in enumerate(tokens)}}


def _no_text_phonemizer(*args):
    pytest.fail('A TEXT voice must not initialize eSpeak')


@pytest.mark.parametrize('bad_ids', [[64], [1000000], [63, 64], [0], [1], [2], [63, 2]])
@pytest.mark.parametrize('route', ['worker', 'python-module', 'standalone'])
def test_text_stress_ids_must_fit_model_and_avoid_controls(bad_ids, route):
    config = _text_id_inventory()
    config['phoneme_id_map']['\u0301'] = bad_ids
    with pytest.raises(ValueError):
        if route == 'worker':
            worker.prepare_ukrainian_stress('за́мок', config, _no_text_phonemizer)
        else:
            worker.prepare_ukrainian_piper_request('за́мок', config, cli=route)


@pytest.mark.parametrize('bad_count', [None, False, 0, -1, 2.5, '64'])
@pytest.mark.parametrize('route', ['worker', 'inventory'])
def test_text_model_rejects_malformed_declared_symbol_count(bad_count, route):
    config = _text_id_inventory()
    config['num_symbols'] = bad_count
    with pytest.raises(ValueError, match='symbol count'):
        if route == 'worker':
            worker.prepare_ukrainian_stress('за́мок', config, _no_text_phonemizer)
        else:
            worker.prepare_ukrainian_text_inventory('замок', config)


@pytest.mark.parametrize('bad_control', [[], None, [True], [-1], [64], ['1']])
@pytest.mark.parametrize('route', ['worker', 'inventory'])
def test_text_model_rejects_malformed_sequence_controls(bad_control, route):
    config = _text_id_inventory()
    config['phoneme_id_map']['^'] = bad_control
    with pytest.raises(ValueError, match='sequence control IDs'):
        if route == 'worker':
            worker.prepare_ukrainian_stress('за́мок', config, _no_text_phonemizer)
        else:
            worker.prepare_ukrainian_text_inventory('замок', config)


@pytest.mark.parametrize('token,source', [('з', 'замок'), ('\u0308', 'ї'), ('\u0306', 'й'), (' ', 'замок\tзамок')])
@pytest.mark.parametrize('ids', [[64], [2]])
def test_text_model_checks_every_emitted_nfd_token(token, source, ids):
    config = _text_id_inventory()
    config['phoneme_id_map'][token] = ids
    with pytest.raises(ValueError, match='invalid phoneme IDs'):
        worker.prepare_ukrainian_text_inventory(source, config)


def test_text_model_does_not_hide_corrupt_declared_uppercase_or_apostrophe():
    config = _text_id_inventory()
    config['phoneme_id_map']['З'] = [64]
    config['phoneme_id_map']['’'] = [2]
    for source in ('Замок', 'п’ять'):
        with pytest.raises(ValueError, match='invalid phoneme IDs'):
            worker.prepare_ukrainian_text_inventory(source, config)


def test_text_model_honors_nonstandard_reserved_ids():
    config = _text_id_inventory()
    config['phoneme_id_map']['$'] = [61, 62]
    config['phoneme_id_map']['\u0301'] = [62]
    with pytest.raises(ValueError):
        worker.prepare_ukrainian_stress('за́мок', config, _no_text_phonemizer)
    with pytest.raises(ValueError):
        worker.prepare_ukrainian_piper_request('за́мок', config, cli='python-module')


@pytest.mark.parametrize('ids', [[63], [45, 63]])
def test_text_model_retains_valid_highest_and_multiple_ids(ids):
    config = _text_id_inventory()
    config['phoneme_id_map']['\u0301'] = ids
    source = 'За́мок замо́к ЇЙ п’ять'
    expected = "за́мок замо́к їй п'ять"
    for cli in ('standalone', 'python-module'):
        assert worker.prepare_ukrainian_piper_request(source, config, cli=cli) == expected
    assert worker.prepare_ukrainian_stress(expected, config, _no_text_phonemizer) == expected


def test_text_model_map_only_fixture_stays_compatible():
    config = {'phoneme_type': 'text', 'phoneme_id_map': {'\u0301': [45]}}
    assert worker.prepare_ukrainian_stress('за́мок', config, _no_text_phonemizer) == 'за́мок'


def _structural_config(kind):
    symbols = '_^$' + ('замок\u0301' if kind == 'text' else 'zamokˈ')
    return {'phoneme_type': kind, 'num_symbols': 32,
            'phoneme_id_map': {ch: [i] for i, ch in enumerate(symbols)}}


def _structural_no_phonemizer(*args):
    pytest.fail('Invalid model reached the phonemizer')


@pytest.mark.parametrize('control', list('_^$'))
@pytest.mark.parametrize('route', ['worker', 'inventory', 'python-module', 'standalone'])
def test_declared_text_model_requires_every_structural_control(control, route):
    config = _structural_config('text')
    del config['phoneme_id_map'][control]
    with pytest.raises(ValueError, match='sequence control IDs'):
        if route == 'worker':
            worker.prepare_ukrainian_stress('за́мок', config, _structural_no_phonemizer)
        elif route == 'inventory':
            worker.prepare_ukrainian_text_inventory('замок', config)
        else:
            worker.prepare_ukrainian_piper_request('за́мок', config, cli=route)


@pytest.mark.parametrize('control', list('_^$'))
@pytest.mark.parametrize('route', ['worker', 'parent'])
def test_declared_espeak_model_requires_every_structural_control(control, route):
    config = _structural_config('espeak')
    del config['phoneme_id_map'][control]
    with pytest.raises(ValueError, match='sequence control IDs'):
        if route == 'worker':
            worker.prepare_ukrainian_stress('за́мок', config, _structural_no_phonemizer)
        else:
            worker.prepare_ukrainian_piper_request('за́мок', config, cli='python-module')


@pytest.mark.parametrize('control_ids', [[], None, [True], [-1], [32], ['1']])
def test_espeak_parent_rejects_malformed_declared_controls(control_ids):
    config = _structural_config('espeak')
    config['phoneme_id_map']['^'] = control_ids
    with pytest.raises(ValueError, match='sequence control IDs'):
        worker.prepare_ukrainian_piper_request('за́мок', config, cli='python-module')


@pytest.mark.parametrize('route', ['worker', 'parent'])
def test_declared_espeak_model_requires_inventory(route):
    config = _structural_config('espeak')
    del config['phoneme_id_map']
    with pytest.raises(ValueError, match='invalid phoneme inventory'):
        if route == 'worker':
            worker.prepare_ukrainian_stress('за́мок', config, _structural_no_phonemizer)
        else:
            worker.prepare_ukrainian_piper_request('за́мок', config, cli='python-module')


@pytest.mark.parametrize('kind', ['text', 'espeak'])
def test_structural_model_valid_and_legacy_helper_remain_supported(kind):
    config = _structural_config(kind)
    expected = 'за́мок' if kind == 'text' else '[[zˈamok]]'
    for legacy in (False, True):
        if legacy:
            del config['num_symbols']
            for control in '_^$':
                del config['phoneme_id_map'][control]
        assert worker.prepare_ukrainian_piper_request('за́мок', config, cli='python-module') == 'за́мок'
        assert worker.prepare_ukrainian_stress('за́мок', config, lambda *_: [list('zamok')]) == expected


def test_espeak_parent_does_not_change_unmarked_text():
    config = _structural_config('espeak')
    del config['phoneme_id_map']['^']
    assert worker.prepare_ukrainian_piper_request('Україна, 42.', config, cli='python-module') == 'Україна, 42.'
