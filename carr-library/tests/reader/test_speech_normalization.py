"""Exact finite language profiles and complete-or-fail proposal boundaries."""
from dataclasses import replace
from hashlib import sha256
import pytest

from carr_library.reader import speech_normalization as module
from carr_library.reader.speech_normalization import (
    SpeechEdit, SpeechOptions, prepare_speech, validate_preview,
)


def spoken(locale='en-US', **kwargs):
    return SpeechOptions(mode='speech', locale=locale, **kwargs)


@pytest.mark.parametrize('replacement', ['Привіт!', 'Пр́ивіт?', 'Привіт?́', 'Приві́́т?'])
def test_stress_proposal_cannot_change_source_characters_even_with_valid_hashes(replacement, monkeypatch):
    from carr_library.reader import ukrainian_stress

    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', lambda *a, **k: replacement)
    with pytest.raises(ValueError, match='changed original characters'):
        module.prepare_ukrainian_stress('Привіт?', root=None)


@pytest.mark.parametrize('text', [
    '  001\r\n2026-11-27 e.g. 1.25 kg 😀 e\u0301 最後。\r\n',
    '# Title 2\n| Name | Count |\n| --- | --- |\n| A | 12 |\n',
    '```python\nx=1+2\n```\nNote[^a].\n[^a]: 42',
    '',
])
def test_verbatim_is_exact_not_normalized_and_never_invents_text(text):
    result = prepare_speech(text)
    assert result.text == text and not result.edits and not result.changed
    assert result.source_sha256 == result.output_sha256 == sha256(text.encode()).hexdigest()


@pytest.mark.parametrize(('text', 'expected'), [
    ('0 19 20 21 101', 'zero nineteen twenty twenty-one one hundred one'),
    ('1001; 2000000.', 'one thousand one; two million.'),
    ('-5; +2; 1.05.', 'minus five; plus two; one point zero five.'),
    ('999999999', 'nine hundred ninety-nine million nine hundred ninety-nine thousand nine hundred ninety-nine'),
])
def test_explicit_english_cardinals_preserve_existing_separators(text, expected):
    result = prepare_speech(text, spoken(numbers=True))
    assert result.text == expected and validate_preview(result) is result
    assert result.edits == tuple(sorted(result.edits, key=lambda edit: edit.start))
    for edit in result.edits:
        assert text[edit.start:edit.end] == edit.before


@pytest.mark.parametrize(('text', 'expected'), [
    ('21; 1001; 2002.', 'двадцять один; одна тисяча один; дві тисячі два.'),
    ('112000; 2000000.', 'сто дванадцять тисяч; два мільйони.'),
    ('1,5; 2,01; 0,000005.', "одна ціла п'ять десятих; дві цілих одна сота; нуль цілих п'ять мільйонних."),
    ('-12; +32.', 'мінус дванадцять; плюс тридцять два.'),
])
def test_explicit_ukrainian_cardinals_and_fraction_precision(text, expected):
    assert prepare_speech(text, spoken('uk-UA', numbers=True)).text == expected


def test_leading_zeroes_are_only_read_in_explicit_digit_mode():
    source = '007 0123.04'
    literal = prepare_speech(source, spoken(numbers=True))
    assert literal.text == source and literal.notices
    result = prepare_speech(source, spoken(numbers=True, number_style='digits'))
    assert result.text == 'zero zero seven zero one two three point zero four'
    assert prepare_speech('001,02', spoken('uk-UA', numbers=True, number_style='digits')).text == 'нуль нуль один кома нуль два'


@pytest.mark.parametrize(('locale', 'source', 'expected'), [
    ('en-US', '1 kg; 2 kg; 1.5 kg; 60 km/h; 2 m².', 'one kilogram; two kilograms; one point five kilograms; sixty kilometers per hour; two square meters.'),
    ('uk-UA', '1 кг; 2 кг; 5 кг; 21 кг.', "один кілограм; два кілограми; п'ять кілограмів; двадцять один кілограм."),
    ('uk-UA', '2 s; 21 хв; 1,5 kg.', "дві секунди; двадцять одна хвилина; одна ціла п'ять десятих кілограма."),
    ('en-US', '25%; -2 °C; 5 GB.', 'twenty-five percent; minus two degrees Celsius; five gigabytes.'),
])
def test_only_explicit_case_sensitive_units_are_expanded(locale, source, expected):
    assert prepare_speech(source, spoken(locale, numbers=True, units=True)).text == expected


def test_independent_unit_and_number_choices_do_not_silently_enable_each_other():
    assert prepare_speech('2 kg', spoken(units=True)).text == '2 kilograms'
    assert prepare_speech('2 kg', spoken(numbers=True)).text == 'two kg'
    assert prepare_speech('2 кг', spoken(numbers=True, units=True)).text == '2 кг'
    assert prepare_speech('25%', spoken(symbols=True)).text == '25 percent sign'
    assert prepare_speech('1,5 kg', spoken(numbers=True, units=True)).text == '1,5 kg'


@pytest.mark.parametrize(('locale', 'source', 'format', 'expected'), [
    ('en-US', '2026-11-27', 'iso', 'November twenty-seventh, year two thousand twenty-six'),
    ('uk-UA', '2026-11-27', 'iso', 'двадцять сьомого листопада, рік дві тисячі двадцять шість'),
    ('en-US', '02/29/2024', 'locale', 'February twenty-ninth, year two thousand twenty-four'),
    ('uk-UA', '29.02.2024', 'locale', 'двадцять дев’ятого лютого, рік дві тисячі двадцять чотири'),
])
def test_dates_require_exact_selected_format_and_real_calendar_day(locale, source, format, expected):
    assert prepare_speech(source, spoken(locale, dates=True, date_format=format)).text == expected


@pytest.mark.parametrize('source', ['2023-02-29', '27.11.2026', '2026/11/27', '1/2/2026', '2026-13-01'])
def test_nonselected_or_invalid_date_is_never_partially_read_as_math(source):
    result = prepare_speech(source, spoken(numbers=True, dates=True, math=True))
    assert result.text == source and result.notices


def test_date_recognition_is_not_implicitly_enabled_by_numbers():
    text = '2026-11-27'
    assert prepare_speech(text, spoken(numbers=True, math=True)).text == text


@pytest.mark.parametrize('source', [
    'id007 A12B v1.2.3 127.0.0.1 1e9 a2026-11-27 2foo-12 978-0-12-345678-9',
    'https://example.org/a/12?x=5&y=4 user42@example.org',
    '`x = 12 + 3` Renée Łukasz Іван 😀 e\u0301',
    '1000000000 1.1234567 123456789012345678901234567890',
    '1,234 2,500',
])
def test_uninterpreted_identifiers_names_code_and_ambiguous_numbers_remain_literal(source):
    result = prepare_speech(source, spoken(numbers=True, dates=True, units=True, math=True, symbols=True, abbreviations=True))
    assert result.text == source


def test_decimal_override_is_explicit_and_does_not_guess_from_neighbouring_text():
    assert prepare_speech('1.5', spoken('uk-UA', numbers=True)).text == '1.5'
    assert prepare_speech('1.5', spoken('uk-UA', numbers=True, decimal_mark='.')).text == "одна ціла п'ять десятих"
    assert prepare_speech('1,5', spoken(numbers=True, decimal_mark=',')).text == 'one point five'


@pytest.mark.parametrize(('locale', 'source', 'expected'), [
    ('en-US', '2+3=5; 2--3; 2×4≤9', 'two plus three equals five; two minus minus three; two times four less than or equal to nine'),
    ('uk-UA', '2 + 3 = 5', "два плюс три дорівнює п'ять"),
])
def test_numeric_math_is_spoken_without_evaluation(locale, source, expected):
    assert prepare_speech(source, spoken(locale, numbers=True, math=True)).text == expected
    assert prepare_speech(source, spoken(locale, numbers=True)).text == source


def test_math_and_symbols_do_not_infer_missing_terms_or_compute_values():
    result = prepare_speech('2+3=99; A&B; √ 9; €5', spoken(numbers=True, math=True, symbols=True))
    assert result.text == 'two plus three equals ninety-nine; A ampersand B; square root sign nine; euro sign five'
    assert prepare_speech('x+y=5', spoken(math=True)).text == 'x+y=5'


@pytest.mark.parametrize(('locale', 'source', 'expected'), [
    ('en-US', 'e.g. 2 items, approx. 3 etc.', 'for example two items, approximately three et cetera.'),
    ('uk-UA', 'напр. 2, прибл. 3 і т. д.', 'наприклад два, приблизно три і так далі.'),
])
def test_small_locale_abbreviation_list_has_no_title_or_name_guessing(locale, source, expected):
    assert prepare_speech(source, spoken(locale, numbers=True, abbreviations=True)).text == expected
    assert prepare_speech('Dr. Mr. ст. р. Renée', spoken(locale, abbreviations=True)).text == 'Dr. Mr. ст. р. Renée'


def test_keep_structures_protects_the_whole_block_from_numeric_expansions():
    source = '# Title 12\r\n\r\n| A | B |\r\n| --- | --- |\r\n| 1 | 2 |\r\n\r\n```py\r\nx=12\r\n```\r\n[^a]: 45\r\n    46\r\nText 9[^a].'
    result = prepare_speech(source, spoken(numbers=True, symbols=True))
    assert result.text == source.replace('Text 9', 'Text nine')
    assert len(result.edits) == 1


def test_structural_read_labels_preserve_cell_values_and_code_content():
    source = '# Heading 2\n| Name | Count |\n| --- | --- |\n| A | 12 |\n```py\nx=2+3\n```\nText[^a].\n[^a]: Count 5\n'
    options = spoken(numbers=True, math=True, headings='read', tables='read', code='read', footnotes='read')
    result = prepare_speech(source, options)
    assert result.text == ('Heading level one: Heading two\nTable.\n'
        'Row one. Column one: Name; Column two: Count\n'
        'Row two. Column one: A; Column two: twelve\n'
        'Code.\nx=2+3\nEnd code.\nText Footnote a.\nFootnote a: Count five\n')
    assert {edit.kind for edit in result.edits} == {'heading', 'table', 'code', 'footnote'}


def test_explicit_skip_removes_only_recognized_structure_and_keeps_line_separation():
    source = 'before\r\n# title 2\r\n```\rx=5\r```\r[^a]: note\r\n    extra\r\nText[^a] after'
    result = prepare_speech(source, spoken(headings='skip', code='skip', footnotes='skip'))
    assert result.text == 'before\r\n\r\n\r\r\nText after'
    assert validate_preview(result) is result


@pytest.mark.parametrize(('source', 'choices'), [
    ('```py\nunclosed', {'code': 'skip'}),
    ('| A | B |\n| --- | --- |\n| only |\n', {'tables': 'read'}),
    ('| A | B |\n| --- | --- |\n| a\\|b | c |\n', {'tables': 'skip'}),
    ('| A | B |\n| --- | --- |\n| `x` | c |\n', {'tables': 'read'}),
])
def test_unknown_or_lossy_structural_forms_refuse_the_complete_proposal(source, choices):
    with pytest.raises(ValueError):
        prepare_speech(source, spoken(numbers=True, **choices))
    assert prepare_speech(source, spoken(numbers=True)).text == source


@pytest.mark.parametrize('kwargs', [
    {'mode': 'guess'}, {'mode': 'speech'}, {'mode': 'speech', 'locale': 'ru-RU'},
    {'numbers': 1}, {'numbers': True}, {'headings': 'skip'}, {'decimal_mark': 'automatic'},
    {'number_style': 'scientific'}, {'date_format': 'automatic'}, {'locale': False},
])
def test_invalid_or_hidden_verbatim_options_are_rejected(kwargs):
    with pytest.raises(ValueError):
        SpeechOptions(**kwargs)


@pytest.mark.parametrize('mutation', ['output', 'source', 'span', 'digest', 'overlap'])
def test_in_memory_preview_cannot_be_rebound_or_silently_edited(mutation):
    preview = prepare_speech('12 13', spoken(numbers=True))
    if mutation == 'output':
        changed = replace(preview, text='hidden edit')
    elif mutation == 'source':
        changed = replace(preview, source='13 12')
    elif mutation == 'span':
        changed = replace(preview, edits=(replace(preview.edits[0], start=1),))
    elif mutation == 'digest':
        changed = replace(preview, source_sha256='0' * 64)
    else:
        changed = replace(preview, edits=(preview.edits[0], preview.edits[0]))
    with pytest.raises(ValueError):
        validate_preview(changed)


def test_cancellation_after_real_progress_returns_no_partial_proposal():
    checks = [0]
    def stop():
        checks[0] += 1
        return checks[0] >= 12
    with pytest.raises(InterruptedError):
        prepare_speech(' '.join(str(value) for value in range(100)), spoken(numbers=True), cancelled=stop)
    assert checks[0] == 12


def test_exact_deadline_and_post_transform_deadline_fail_closed(monkeypatch):
    ticks = iter([0, 1_000_000])
    monkeypatch.setattr(module, 'perf_counter_ns', lambda: next(ticks))
    with pytest.raises(TimeoutError):
        prepare_speech('12', spoken(numbers=True), timeout=.001)


def test_edit_output_and_token_allowances_never_return_truncated_success(monkeypatch):
    with pytest.raises(ValueError):
        prepare_speech('x' * (module.MAX_TEXT_CHARACTERS + 1))
    monkeypatch.setattr(module, 'MAX_EDITS', 2)
    with pytest.raises(ValueError, match='5,000'):
        prepare_speech('1 2 3', spoken(numbers=True))
    monkeypatch.setattr(module, 'MAX_EDITS', 5000)
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 9)
    with pytest.raises(ValueError, match='output allowance'):
        prepare_speech('999', spoken(numbers=True))
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 1000000)
    monkeypatch.setattr(module, 'MAX_TOKENS', 2)
    with pytest.raises(ValueError, match='token allowance'):
        prepare_speech('a@example.org b@example.org c@example.org', spoken())


def test_long_uninterpreted_token_does_not_repeat_an_unanchored_email_scan():
    # A single contiguous candidate is checked once; no quadratic suffix scan.
    source = 'a' * 199000
    result = prepare_speech(source, spoken(numbers=True), timeout=10)
    assert result.text == source and not result.edits


def test_forged_shared_replacements_are_bounded_before_reconstruction(monkeypatch):
    preview = prepare_speech('1 2', spoken(numbers=True))
    # The same replacement is reused, so constructing the malicious envelope
    # itself is small. Validation must reject before any oversized join.
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 64)
    replacement = 'x' * 64
    edits = tuple(replace(edit, after=replacement) for edit in preview.edits)
    with pytest.raises(ValueError, match='output allowance'):
        validate_preview(replace(preview, edits=edits))


def test_forged_replacement_invalid_unicode_is_refused_before_publication():
    preview = prepare_speech('12', spoken(numbers=True))
    with pytest.raises(ValueError, match='Unicode'):
        validate_preview(replace(preview, edits=(replace(preview.edits[0], after='\ud800'),)))

@pytest.mark.parametrize(('source', 'choices', 'kind'), [
    ('12', {'numbers': True}, 'number'),
    ('2026-11-27', {'dates': True}, 'date'),
    ('2 kg', {'units': True}, 'unit'),
    ('2 kg', {'numbers': True}, 'unit'),
    ('25%', {'symbols': True}, 'unit'),
    ('e.g. example', {'abbreviations': True}, 'abbreviation'),
    ('2+3', {'math': True}, 'math'),
    ('A&B', {'symbols': True}, 'symbol'),
    ('# Heading 2', {'headings': 'read'}, 'heading'),
    ('| A | B |\n| --- | --- |\n| 1 | 2 |', {'tables': 'read'}, 'table'),
    ('Text[^a]', {'footnotes': 'read'}, 'footnote'),
    ('[^a]: note', {'footnotes': 'skip'}, 'footnote'),
    ('```py\nx=2\n```', {'code': 'read'}, 'code'),
])
def test_reviewed_edit_requires_its_explicit_profile_choice(source, choices, kind):
    preview = prepare_speech(source, spoken(**choices))
    assert preview.changed and preview.edits[0].kind == kind
    assert validate_preview(preview) is preview
    # Source, output, hashes and spans are all valid; only consent changed.
    with pytest.raises(ValueError, match='not enabled'):
        validate_preview(replace(preview, options=spoken()))


def test_symbol_only_does_not_authorize_a_non_percent_quantity_edit():
    preview = prepare_speech('2 kg', spoken(units=True))
    with pytest.raises(ValueError, match='not enabled'):
        validate_preview(replace(preview, options=spoken(symbols=True)))



# Exact finite-number equivalence for the Unicode mathematical minus (U+2212).
@pytest.mark.parametrize('locale', ['uk-UA', 'en-US'])
@pytest.mark.parametrize('source,ascii_source,choices', [
    ('−42', '-42', {}),
    ('−0', '-0', {}),
    ('−3.14', '-3.14', {'decimal_mark': '.'}),
    ('−3,14', '-3,14', {'decimal_mark': ','}),
    ('−007', '-007', {'number_style': 'digits'}),
    ('−42 kg', '-42 kg', {'units': True}),
    ('−1 s', '-1 s', {'units': True}),
    ('−2−3', '-2-3', {'math': True}),
    ('2−−3', '2--3', {'math': True}),
    ('−2+3', '-2+3', {'math': True}),
    ('−42%', '-42%', {'symbols': True}),
])
def test_typographic_sign_matches_ascii_semantics(locale, source, ascii_source, choices):
    options = SpeechOptions(mode='speech', locale=locale, numbers=True, **choices)
    expected = prepare_speech(ascii_source, options)
    preview = prepare_speech(source, options)
    assert expected.changed
    assert preview.source == source
    assert preview.text == expected.text
    assert preview.notices == expected.notices
    validate_preview(preview)


@pytest.mark.parametrize('source', ['−1e−3', '−1e3', '1e−3', '−007', '`−42`', '−9999999999'])
def test_unsupported_or_protected_numeric_text_remains_exact(source):
    options = SpeechOptions(mode='speech', locale='uk-UA', numbers=True, math=True)
    preview = prepare_speech(source, options)
    assert preview.source == preview.text == source
    assert not preview.edits
    validate_preview(preview)


@pytest.mark.parametrize('source', ['−42', '−1 kg', '−2−3', '−1e−3'])
def test_disabled_numeric_rules_preserve_source(source):
    for options in (SpeechOptions(), SpeechOptions(mode='speech', locale='uk-UA')):
        preview = prepare_speech(source, options)
        assert preview.source == preview.text == source
        assert not preview.edits
        validate_preview(preview)


def grouped_preview(source, locale='uk-UA', **kwargs):
    p = prepare_speech(source, SpeechOptions(mode='speech', locale=locale, **kwargs))
    assert p.source == source
    assert p.source_sha256 == sha256(source.encode()).hexdigest()
    assert validate_preview(p) is p
    return p


@pytest.mark.parametrize('sep', ['\u00a0', '\u202f'])
@pytest.mark.parametrize('locale,source,choices,expected', [
    ('uk-UA', '1|234', {}, 'одна тисяча двісті тридцять чотири'),
    ('uk-UA', '−1|234', {}, 'мінус одна тисяча двісті тридцять чотири'),
    ('uk-UA', '2|000|001', {}, 'два мільйони один'),
    ('uk-UA', '1|234,5', {}, "одна тисяча двісті тридцять чотири цілих п'ять десятих"),
    ('uk-UA', '1|002 кг', {'units': True}, 'одна тисяча два кілограми'),
    ('uk-UA', '1|021|кг', {'units': True}, 'одна тисяча двадцять один кілограм'),
    ('uk-UA', '1|000+2', {'math': True}, 'одна тисяча плюс два'),
    ('uk-UA', '1|002', {'number_style': 'digits'}, 'один нуль нуль два'),
    ('en-US', '1|234.05', {}, 'one thousand two hundred thirty-four point zero five'),
    ('en-US', '2|000 kg', {'units': True}, 'two thousand kilograms'),
    ('en-US', '+1|000×2', {'math': True}, 'plus one thousand times two'),
])
def test_grouped_numbers(source, locale, choices, expected, sep):
    source = source.replace('|', sep)
    p = grouped_preview(source, locale, numbers=True, **choices)
    assert p.text == expected
    assert len(p.edits) == 1 and p.edits[0].before == source


@pytest.mark.parametrize('source', [
    '1\u202f23', '1234\u202f567', '1\u202f234\u00a0567', '1\u202f\u202f234',
    '01\u202f234', '1\u202f000\u202f000\u202f000', '1,234\u202f567',
    '1\u202f234.5', '−1\u202f234e−3', '1\u202f234,5e2',
    '`1\u202f234`', 'https://example.org/1%20234',
])
def test_unadmitted_grouped_tokens_stay_literal(source):
    p = grouped_preview(source, numbers=True, units=True, math=True)
    assert p.text == source and not p.edits


def test_disabled_rules_and_separate_ascii_values():
    source = '1\u202f234'
    assert grouped_preview(source).text == source
    assert grouped_preview('1 234', numbers=True).text == 'один двісті тридцять чотири'
    assert grouped_preview('1,234', 'en-US', numbers=True).text == '1,234'
    assert grouped_preview('12 13', numbers=True).text == 'дванадцять тринадцять'


def test_units_only_preserve_number_bytes_and_correct_inflection():
    assert grouped_preview('1\u202f002 кг', units=True).text == '1\u202f002 кілограми'
    assert grouped_preview('1\u202f021 кг', units=True).text == '1\u202f021 кілограм'
    assert grouped_preview('1\u202f021\u00a0кг', units=True).text == '1\u202f021 кілограм'


@pytest.mark.parametrize('source', [
    '1\u202f234abc', 'abc1\u202f234', '1\u202f23foo', 'foo1\u202f234 кг',
    '1\u202f234,56.78', '1.2\u202f345,6', '1\u202f234\u202f567abc', 'A1\u202f234B',
])
def test_grouped_identifier_or_malformed_decimal_is_not_partially_spoken(source):
    p = grouped_preview(source, numbers=True, math=True, units=True)
    assert p.text == source and not p.edits


@pytest.mark.parametrize('source,expected', [
    ('Олена має 1\u202f234 книги.', 'олена має одна тисяча двісті тридцять чотири книги.'),
    ('За́мок 1\u00a0234', 'за́мок одна тисяча двісті тридцять чотири'),
    ('−1\u202f234,5', "мінус одна тисяча двісті тридцять чотири цілих п'ять десятих"),
])
def test_grouped_preparation_composes_with_piper_inventory(source, expected):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_text_inventory
    alphabet = "_^$ !',-.:;?абвгґдеєжзиіїйклмнопрстуфхцчшщьюя\u0301\u0306\u0308—"
    config = {'phoneme_type': 'text', 'phoneme_id_map': {c: [i] for i, c in enumerate(alphabet)}}
    p = grouped_preview(source, numbers=True)
    assert prepare_ukrainian_text_inventory(p.text, config) == expected


@pytest.mark.parametrize('source', [
    '1\u202f234+2\u202f345abc', '1\u202f234+2\u202f345,6.7', '2+1\u202f234abc',
    '1\u202f234+2\u202f345abc+4', '2+1\u202f234e2', 'A-1\u202f234', 'abc-1\u202f234',
])
def test_grouped_math_and_hyphenated_identifiers_are_atomic(source):
    p = grouped_preview(source, numbers=True, math=True, units=True)
    assert p.text == source and not p.edits


@pytest.mark.parametrize('source,expected', [
    ('1-2\u202f345+3', "один мінус дві тисячі триста сорок п'ять плюс три"),
    ('2+3\u202f456-7', "два плюс три тисячі чотириста п'ятдесят шість мінус сім"),
    ('1\u202f234+2\u202f345', "одна тисяча двісті тридцять чотири плюс дві тисячі триста сорок п'ять"),
])
def test_complete_grouped_expressions_use_original_operator_semantics(source, expected):
    assert grouped_preview(source, numbers=True, math=True).text == expected


def test_long_grouped_expression_respects_finite_operator_limit():
    source = '+'.join(['1\u202f234'] * 5000)
    p = grouped_preview(source, numbers=True, math=True)
    assert p.text == source and p.notices and not p.edits


@pytest.mark.parametrize('locale', ['uk-UA', 'en-US'])
@pytest.mark.parametrize('source', [
    '1e2+3', '1e2 + 3', '1e-2-3', '−1e−3+4', '2+1e2', '2+1e−3+4',
    '1e2+2e3', '1e2+2e−3+4', '2×1e2÷3', '1\u202f234e2 + 3',
    '1\u202f234e−3+2', '−1\u202f234e−3+4', '2+1\u202f234e−3',
    '1\u00a0234e2+2\u00a0345', '2+1\u202f234e2+4',
])
def test_scientific_expression_remains_atomic(source, locale):
    p = prepare_speech(source, SpeechOptions(mode='speech', locale=locale, numbers=True, math=True))
    assert p.source == source
    assert p.text == source
    assert not p.edits
    assert validate_preview(p) is p

@pytest.mark.parametrize('locale,source,expected', [
    ('en-US','1+2','one plus two'), ('en-US','1\u202f234+2','one thousand two hundred thirty-four plus two'),
    ('uk-UA','1+2','один плюс два'), ('uk-UA','1\u202f234+2','одна тисяча двісті тридцять чотири плюс два'),
    ('en-US','1e2; 3','1e2; three'), ('uk-UA','1e2; 3','1e2; три'),
    ('en-US','`1e2+3` 4','`1e2+3` four'), ('uk-UA','`1e2+3` 4','`1e2+3` чотири'),
])
def test_ordinary_math_and_independent_numbers(source, locale, expected):
    p = prepare_speech(source, SpeechOptions(mode='speech', locale=locale, numbers=True, math=True))
    assert p.source == source
    assert p.text == expected
    assert validate_preview(p) is p


@pytest.mark.parametrize('source,original,changed', [
    ('42', spoken('en-US', numbers=True), spoken('uk-UA', numbers=True)),
    ('42', spoken('uk-UA', numbers=True), spoken('uk-UA', numbers=True, number_style='digits')),
    ('1.5', spoken('en-US', numbers=True), spoken('en-US', numbers=True, decimal_mark=',')),
    ('2026-11-27', spoken('en-US', dates=True), spoken('en-US', dates=True, date_format='locale')),
    ('# Heading 2\n', spoken(headings='read'), spoken(headings='skip')),
    ('| A | B |\n| --- | --- |\n| 1 | 2 |\n', spoken(tables='read'), spoken(tables='skip')),
    ('Text[^a]', spoken(footnotes='read'), spoken(footnotes='skip')),
    ('```py\nx=2\n```\n', spoken(code='read'), spoken(code='skip')),
])
def test_preview_rejects_rebinding_enabled_rules_with_unchanged_digests(source, original, changed):
    preview = prepare_speech(source, original)
    assert preview.changed
    assert validate_preview(preview) is preview
    with pytest.raises(ValueError, match='selected rules'):
        validate_preview(replace(preview, options=changed))


@pytest.mark.parametrize('source,output,kind', [
    ('Іван', 'Петро', 'number'),
    ('42', 'forty-three', 'number'),
    ('42', 'forty-two ', 'number'),
    ('New York', 'London', 'number'),
])
def test_preview_rejects_forged_rule_output_with_consistent_spans_and_hashes(source, output, kind):
    options = spoken(numbers=True)
    forged = module.SpeechPreview(sha256(source.encode()).hexdigest(),
        sha256(output.encode()).hexdigest(), source, output, options,
        (SpeechEdit(0, len(source), source, output, kind),), ())
    with pytest.raises(ValueError, match='selected rules'):
        validate_preview(forged)


def test_preview_rejects_omitted_enabled_edit_even_with_consistent_hashes():
    source = '12 13'
    complete = prepare_speech(source, spoken(numbers=True))
    output = 'twelve 13'
    forged = replace(complete, text=output, output_sha256=sha256(output.encode()).hexdigest(),
                     edits=complete.edits[:1])
    with pytest.raises(ValueError, match='selected rules'):
        validate_preview(forged)


def test_preview_rejects_removed_ambiguity_notice_even_without_text_change():
    preview = prepare_speech('007', spoken(numbers=True))
    assert preview.notices and not preview.changed
    with pytest.raises(ValueError, match='selected rules'):
        validate_preview(replace(preview, notices=()))


def test_replay_preserves_original_mixed_passage_and_exact_finite_copy():
    source = 'Ім’я, за́мок; New York 42.\r\n`12` 5 kg 😀'
    preview = prepare_speech(source, spoken('uk-UA', numbers=True, units=True))
    assert preview.source == source
    assert preview.text == "Ім’я, за́мок; New York сорок два.\r\n`12` п'ять кілограмів 😀"
    assert validate_preview(preview) is preview



@pytest.mark.parametrize('source', [
    '2 kg/s', '3 м/с²', '4 m^2', '5 kg·m/s^2', '6 km/h/s',
    '7 m³/s', '8 s⁻¹', '9 kg*m', '10 kg/m^−2',
])
@pytest.mark.parametrize('locale', ['uk-UA', 'en-US'])
@pytest.mark.parametrize('choices', [
    {'numbers': True}, {'units': True}, {'math': True},
    {'numbers': True, 'units': True, 'math': True, 'symbols': True},
])
def test_res02_unsupported_contiguous_compound_quantity_is_atomic(source, locale, choices):
    preview = prepare_speech(source, spoken(locale, **choices))
    assert preview.source == source
    assert preview.text == source
    assert not preview.edits
    assert preview.source_sha256 == preview.output_sha256 == sha256(source.encode()).hexdigest()
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('locale, source, expected', [
    ('en-US', '2 kg/s; 3 kg; 4 m²; 5 km/h.',
     '2 kg/s; three kilograms; four square meters; five kilometers per hour.'),
    ('uk-UA', '3 м/с²; 2 кг; 4 м²; 5 км/год.',
     '3 м/с²; два кілограми; чотири квадратні метри; п’ять кілометрів за годину.'.replace('п’ять', "п'ять")),
])
def test_res02_compound_quantity_keeps_neighboring_reviewed_units(locale, source, expected):
    preview = prepare_speech(source, spoken(locale, numbers=True, units=True, math=True))
    assert preview.source == source
    assert preview.text == expected
    assert len(preview.edits) == 3
    assert all(source[edit.start:edit.end] == edit.before for edit in preview.edits)
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('address', [
    'user42@example.org', 'https://example.org/a/12?x=5&y=4',
    'HTTPS://EXAMPLE.ORG/a/12?x=5&y=4', 'WWW.example.org/a/12',
    'Http://example.org/a/12', 'олексій12@приклад.укр', 'user+12@домен.укр',
    'Іван.42@example.org', 'rene\u0301e+42@exemple.fr', 'user42@cafe\u0301.fr',
    'користувач12@xn--e1afmkfd.xn--p1ai', 'test+42@domain.xn--p1ai',
    'name@domain.de\u0301',
    'mailto:user@example.org?subject=42&body=5',
    'MAILTO:tag%2B42@example.org?subject=12',
    'mailto:team@example.org,other@example.org?body=7',
    'tag%42@example.org', 'sales&support@example.org',
    'box#42@example.org', 'price$42@example.org',
    "o'connor@example.org", 'user!test@example.org',
])
@pytest.mark.parametrize('locale,number', [('en-US', 'forty-two'), ('uk-UA', 'сорок два')])
def test_res02_web_and_unicode_mailbox_spans_are_literal(address, locale, number):
    source = 'Contact ' + address + ' 42'
    preview = prepare_speech(source, spoken(locale, numbers=True, dates=True, units=True,
        math=True, symbols=True, abbreviations=True))
    assert preview.source == source
    assert preview.text == source[:-2] + number
    assert len(preview.edits) == 1
    assert (preview.edits[0].start, preview.edits[0].end) == (len(source) - 2, len(source))
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('source', [
    '1\ufe0f\u20e3', '2\u20e3', '#\ufe0f\u20e3', '2\u0301',
    'e\u03012', 'а\u03012', 'ا\u06512', '3 kg\u0301',
    '3 кг\u0301', '2+3\u0301', '2026-12-06\u0301',
    'e.g.\u0301', 'і т. д.\u0301',
])
@pytest.mark.parametrize('locale', ['en-US', 'uk-UA'])
def test_res02_combining_numeric_tokens_are_not_partially_rewritten(source, locale):
    options = spoken(locale, numbers=True, dates=True, units=True,
                     math=True, symbols=True, abbreviations=True)
    preview = prepare_speech(source, options)
    assert preview.source == preview.text == source
    assert preview.source_sha256 == preview.output_sha256 == sha256(source.encode()).hexdigest()
    assert not preview.edits
    assert validate_preview(preview) is preview


@pytest.mark.parametrize('locale,expected', [('en-US', 'forty-two'), ('uk-UA', 'сорок два')])
def test_res02_combining_boundary_preserves_neighboring_number_and_exact_span(locale, expected):
    source = '1\ufe0f\u20e3; e\u03012; #\ufe0f\u20e3; за́мок; 42'
    preview = prepare_speech(source, spoken(locale, numbers=True, symbols=True))
    assert preview.source == source
    assert preview.text == source[:-2] + expected
    assert len(preview.edits) == 1
    edit = preview.edits[0]
    assert (edit.start, edit.end, edit.before) == (len(source) - 2, len(source), '42')
    assert validate_preview(preview) is preview


@pytest.mark.parametrize('marked', [
    'a\u0301e.g.', 'e.g.\u0301', 'а\u0301і т. д.', 'і т. ін.\u0301',
    'ا\u0651i.e.', 'i.e.\u1ab0',
])
def test_res02_abbreviation_ranges_exclude_combining_boundaries(marked):
    source = marked + '; e.g.'
    assert list(module.abbreviation_ranges(source)) == [(len(marked) + 2, len(source))]
    for locale in ('en-US', 'uk-UA'):
        preview = prepare_speech(source, spoken(locale, abbreviations=True))
        assert preview.source == source
        assert preview.text.startswith(marked + '; ')
        assert validate_preview(preview) == preview


@pytest.mark.parametrize('source', [
    'e.g.', 'і т. д.', '«і т. ін.»', 'за́мок; e.g.', 'i.e.', 'напр.',
])
def test_res02_abbreviation_ranges_keep_plain_boundaries(source):
    spans = list(module.abbreviation_ranges(source))
    assert len(spans) == 1
    start, end = spans[0]
    assert source[start:end].casefold() in ('e.g.', 'і т. д.', 'і т. ін.', 'i.e.', 'напр.')


@pytest.mark.parametrize('foreign', ['İ.e.', 'ı.e.', 'İ.E.', 'ı.E.'])
def test_res02_abbreviation_regex_does_not_admit_unmapped_casefold(foreign):
    source = foreign + '; e.g.'
    assert list(module.abbreviation_ranges(source)) == [(len(foreign) + 2, len(source))]
    for locale in ('en-US', 'uk-UA'):
        preview = prepare_speech(foreign, spoken(locale, abbreviations=True))
        assert preview.source == preview.text == foreign
        assert not preview.edits
        assert validate_preview(preview) is preview


@pytest.mark.parametrize('valid', ['i.e.', 'I.E.', 'I.e.', 'І Т. Д.', 'і т. ін.', 'E.G.'])
def test_res02_abbreviation_casefold_keeps_reviewed_forms(valid):
    assert list(module.abbreviation_ranges(valid)) == [(0, len(valid))]


@pytest.mark.parametrize('source', [
    '2 kg/°C', '3 кг/°F', '4 kg·°C', '5 °C/°F',
    '6 kg/°C/s', '7 kg/°F^2', '8 kg*°C', '9 kg⋅°F',
])
@pytest.mark.parametrize('locale,expected', [('en-US', 'forty-two'), ('uk-UA', 'сорок два')])
def test_res02_unsupported_temperature_compound_keeps_exact_source(source, locale, expected):
    original = source + '; 42'
    preview = prepare_speech(original, spoken(locale, numbers=True, units=True,
        math=True, symbols=True))
    assert preview.source == original
    assert preview.text == source + '; ' + expected
    assert len(preview.edits) == 1
    edit = preview.edits[0]
    assert (edit.start, edit.end, edit.before) == (len(original) - 2, len(original), '42')
    assert preview.source_sha256 == sha256(original.encode()).hexdigest()
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('locale,source,expected', [
    ('en-US', '2 °C; 3 kg', 'two degrees Celsius; three kilograms'),
    ('en-US', '1 °F; 2 kg/s', 'one degree Fahrenheit; 2 kg/s'),
    ('uk-UA', '2 °C; 3 кг', 'два градуси Цельсія; три кілограми'),
    ('uk-UA', '1 °F; 2 кг/с', 'один градус Фаренгейта; 2 кг/с'),
])
def test_res02_standalone_temperature_and_existing_compound_semantics(locale, source, expected):
    preview = prepare_speech(source, spoken(locale, numbers=True, units=True, math=True))
    assert preview.source == source
    assert preview.text == expected
    assert all(source[edit.start:edit.end] == edit.before for edit in preview.edits)
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('source', [
    '2 kg/(m·s²)', '3 кг/(м⋅с²)', '4 kg/(m^2)', '5 kg/(m^-2)',
    '6 kg/(°C/s)', '7 kg*(m/s)', '8 kg/(m*s^2)/s', '9 m/s/(s²)',
])
@pytest.mark.parametrize('locale,expected', [('en-US', 'forty-two'), ('uk-UA', 'сорок два')])
def test_res02_unsupported_parenthesized_compound_preserves_exact_source(source, locale, expected):
    original = source + '; 42'
    preview = prepare_speech(original, spoken(locale, numbers=True, units=True,
        math=True, symbols=True))
    assert preview.source == original
    assert preview.text == source + '; ' + expected
    assert len(preview.edits) == 1
    edit = preview.edits[0]
    assert (edit.start, edit.end, edit.before) == (len(original) - 2, len(original), '42')
    assert preview.source_sha256 == sha256(original.encode()).hexdigest()
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('locale,source,expected', [
    ('en-US', '2 kg (sample); 3 m/s', 'two kilograms (sample); three meters per second'),
    ('uk-UA', '2 кг (зразок); 3 м/с', 'два кілограми (зразок); три метри за секунду'),
    ('en-US', '2 kg/s; 3 °C', '2 kg/s; three degrees Celsius'),
    ('uk-UA', '2 кг/с; 3 °C', '2 кг/с; три градуси Цельсія'),
])
def test_res02_parenthesized_compound_does_not_change_finite_units(locale, source, expected):
    preview = prepare_speech(source, spoken(locale, numbers=True, units=True, math=True))
    assert preview.source == source
    assert preview.text == expected
    assert validate_preview(preview) == preview


@pytest.mark.parametrize('quantity', [
    '2 kg^(−2)', '3 кг^(1/2)', '4 m^n', '5 м^α',
    '6 kg^(-2)/s', '7 m^+n',
    '2 kg^(n)', '3 kg^(−n)', '4 m^(0.5)', '5 м^(-1.5)',
    '6 m^(2/−3)', '7 kg^2.5', '8 м^(α+1)', '9 m^−2,5',
    '10 kg^(a*b)/s', '11 м^(x^2)', '12 kg^(n_2)', '13 м^+0,25',
])
@pytest.mark.parametrize('locale,expected', [('en-US', 'forty-two'), ('uk-UA', 'сорок два')])
def test_res02_unsupported_symbolic_and_parenthesized_unit_exponents(quantity, locale, expected):
    original = quantity + '; 42'
    preview = prepare_speech(original, spoken(locale, numbers=True, units=True,
        math=True, symbols=True))
    assert preview.source == original
    assert preview.text == quantity + '; ' + expected
    assert len(preview.edits) == 1
    edit = preview.edits[0]
    assert (edit.start, edit.end, edit.before) == (len(original) - 2, len(original), '42')
    assert preview.source_sha256 == sha256(original.encode()).hexdigest()
    assert validate_preview(preview) == preview
