"""Review-sheet integrity only: reference substitutions are not model outputs."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import res09_quality_cases as quality
sys.path.pop(0)


def sections(language):
    field = 1 if language == 'en' else 2
    rows = []
    def add(kind, text, translated=None):
        rows.append(dict(kind=kind, text=text, translated=text if translated is None else translated))
    # Simulate the exact physical-line/literal contract of the Markdown capture
    # without claiming that the unavailable application or model has run.
    for case in quality.CASES:
        add('literal', '```text\n')
        add('literal', quality.marker(case[0]) + '\n')
        add('literal', '```\n')
        source, ref = case[field], case[3-field]
        for original, reference in zip(source.split('\n\n'), ref.split('\n\n'), strict=True):
            add('paragraph', original + '\n', reference + '\n')
            add('literal', '\n')
    assert ''.join(row['text'] for row in rows) == quality.render_cases(language)
    return rows


def first_paragraph(rows, case_id):
    index = next(i for i, row in enumerate(rows) if row['text'] == quality.marker(case_id) + '\n')
    return next(row for row in rows[index+1:] if row['kind'] == 'paragraph')


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case', quality.CASES, ids=[row[0] for row in quality.CASES])
def test_frozen_source_and_derivative_binding(language, case):
    field = 1 if language == 'en' else 2
    report = quality.collect_review(sections(language), language)
    row = next(item for item in report['cases'] if item['id'] == case[0])
    assert row['source'] == case[field]
    assert row['derivative'] == row['reference'] == case[3-field]
    assert row['source_sha256'] == sha256(case[field].encode()).hexdigest()
    assert row['derivative_sha256'] == sha256(case[3-field].encode()).hexdigest()
    assert row['output_present'] and all(row['exact_tokens'].values())
    assert row['derivative_paragraphs'] == row['source_paragraphs']
    assert row['paragraph_count_matches_source'] is True
    assert row['semantic_review'] == row['fluency_review'] == report['linguistic_quality'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case', quality.CASES, ids=[row[0] for row in quality.CASES])
def test_changed_source_refuses_review_sheet(language, case):
    rows = sections(language)
    first_paragraph(rows, case[0])['text'] += '!'
    with pytest.raises(ValueError, match='frozen fixture'):
        quality.collect_review(rows, language)


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case', quality.CASES, ids=[row[0] for row in quality.CASES])
def test_absent_derivative_does_not_pass_quality(language, case):
    rows = sections(language)
    active = False
    for row in rows:
        if row['kind'] == 'literal' and row['text'].startswith('RES09-Q'):
            active = row['text'].strip() == quality.marker(case[0])
        if active and row['kind'] == 'paragraph':
            row['translated'] = ''
    result = quality.collect_review(rows, language)
    item = next(row for row in result['cases'] if row['id'] == case[0])
    assert not item['output_present']
    assert item['semantic_review'] == result['linguistic_quality'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('mutation', ('missing', 'duplicate', 'changed', 'reordered', 'literal'))
def test_quality_markers_fail_closed(language, mutation):
    rows = sections(language)
    a, b = [next(i for i, row in enumerate(rows) if row['text'] == quality.marker(case) + '\n')
            for case in ('Q001', 'Q002')]
    if mutation == 'missing':
        del rows[a]
    elif mutation == 'duplicate':
        rows.insert(a, rows[a].copy())
    elif mutation == 'changed':
        rows[a]['translated'] = 'BAD\n'
    elif mutation == 'reordered':
        rows[a], rows[b] = rows[b], rows[a]
    else:
        rows[a+1]['translated'] = 'changed fence\n'
    with pytest.raises(ValueError):
        quality.collect_review(rows, language)


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id,token', [('Q023', 'QX-17'), ('Q024', 'A_B-09')])
def test_neutral_identifier_loss_is_explicit(language, case_id, token):
    rows = sections(language)
    paragraph = first_paragraph(rows, case_id)
    paragraph['translated'] = paragraph['translated'].replace(token, 'wrong')
    report = quality.collect_review(rows, language)
    item = next(row for row in report['cases'] if row['id'] == case_id)
    assert item['output_present'] and item['exact_tokens'] == {token: False}
    assert item['semantic_review'] == 'NOT_RUN'


def test_corpus_inventory_and_directions():
    assert len(quality.CASES) == 32
    assert len({row[0] for row in quality.CASES}) == 32
    for field in (1, 2):
        assert len({row[field] for row in quality.CASES}) == 32
        assert all(row[field] and 'RES09-Q' not in row[field] for row in quality.CASES)
    for function, args in ((quality.render_cases, ('de',)), (quality.collect_review, ([], 'de'))):
        with pytest.raises(ValueError):
            function(*args)


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id,token', [('Q023', 'QX-17'), ('Q024', 'A_B-09')])
@pytest.mark.parametrize('change', ('duplicate', 'prefix', 'suffix', 'case'))
def test_exact_identifier_requires_token_boundary_and_count(language, case_id, token, change):
    rows = sections(language)
    paragraph = first_paragraph(rows, case_id)
    replacement = {'duplicate': token + ' ' + token, 'prefix': 'X' + token,
                   'suffix': token + '0', 'case': token.lower()}[change]
    paragraph['translated'] = paragraph['translated'].replace(token, replacement)
    result = quality.collect_review(rows, language)
    item = next(row for row in result['cases'] if row['id'] == case_id)
    assert item['exact_tokens'] == {token: False}


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id', ('Q031', 'Q032'))
def test_partial_missing_paragraph_is_visible(language, case_id):
    rows = sections(language)
    first_paragraph(rows, case_id)['translated'] = ''
    report = quality.collect_review(rows, language)
    item = next(row for row in report['cases'] if row['id'] == case_id)
    assert item['source_paragraphs'] == 2
    assert item['nonempty_derivative_paragraphs'] == 1
    assert item['output_present']
    assert item['semantic_review'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
def test_unchanged_source_is_visible_not_qualified(language):
    rows = sections(language)
    paragraph = first_paragraph(rows, 'Q001')
    paragraph['translated'] = paragraph['text']
    result = quality.collect_review(rows, language)
    assert result['cases'][0]['unchanged_source'] is True
    assert result['linguistic_quality'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id,token', [('Q023', 'QX-17'), ('Q024', 'A_B-09')])
@pytest.mark.parametrize('frame', (
    '{}.txt', '/folder/{}', 'https://example.invalid/{}', '{}@example.invalid',
    '{}://example.invalid', '{}\\file', '{}\u0301', '\u0301{}',
    '{}\u200d', '\u200b{}', '{}\u2011rest', '{}.other', 'prefix.{}',
    '{}:suffix', '{}.//rest', '{}$suffix', '{}+suffix',
))
def test_exact_identifier_rejects_embedded_or_mutated_tokens(language, case_id, token, frame):
    rows = sections(language)
    paragraph = first_paragraph(rows, case_id)
    paragraph['translated'] = paragraph['translated'].replace(token, frame.format(token))
    report = quality.collect_review(rows, language)
    item = next(row for row in report['cases'] if row['id'] == case_id)
    assert item['exact_tokens'] == {token: False}
    assert item['semantic_review'] == report['linguistic_quality'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id,token', [('Q023', 'QX-17'), ('Q024', 'A_B-09')])
@pytest.mark.parametrize('frame', ('{}', 'Read {} now.', 'Read ({}).', '«{}»',
    'Read [{}].', '{}: label', 'Read {}.', 'Read {}!', 'Read {}?',
    'Read `{}` now.', 'Read {}\t now.', 'Read {}\n now.'))
def test_standalone_exact_identifier_in_normal_prose(language, case_id, token, frame):
    rows = sections(language)
    paragraph = first_paragraph(rows, case_id)
    paragraph['translated'] = frame.format(token)
    report = quality.collect_review(rows, language)
    item = next(row for row in report['cases'] if row['id'] == case_id)
    assert item['exact_tokens'] == {token: True}
    assert item['semantic_review'] == report['linguistic_quality'] == 'NOT_RUN'

# The Qwen corpus has no preamble; the MADLAD corpus has a trusted preamble.
# Use synthetic sections here; real capture is exercised in quality_capture.
@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('mutation', ('none', 'unexpected', 'missing', 'changed',
                                      'extra', 'changed_literal', 'changed_prose'))
def test_preamble_bound_to_trusted_fixture(language, mutation):
    prefix = [
        dict(kind='paragraph', text='Heading\n', translated='Synthetic heading\n'),
        dict(kind='literal', text='\n', translated='\n'),
        dict(kind='literal', text='```text\n', translated='```text\n'),
        dict(kind='literal', text='KEEP_LITERAL_42 &amp;\n', translated='KEEP_LITERAL_42 &amp;\n'),
        dict(kind='literal', text='```\n', translated='```\n'),
        dict(kind='literal', text='\n', translated='\n'),
    ]
    expected = ''.join(row['text'] for row in prefix)
    if mutation == 'unexpected':
        expected = ''
    elif mutation == 'missing':
        prefix.clear()
    elif mutation == 'changed':
        prefix[0]['text'] += '!'
    elif mutation == 'extra':
        prefix.append(dict(kind='paragraph', text='Unreviewed source\n', translated='Unreviewed output\n'))
    elif mutation == 'changed_literal':
        prefix[3]['translated'] = 'CHANGED\n'
    elif mutation == 'changed_prose':
        # The preamble is not a linguistic reference oracle; translations of its
        # prose may differ. The exact source and literal receipts must not.
        prefix[0]['translated'] = 'Different synthetic rendering\n'
    rows = prefix + sections(language)
    if mutation in ('none', 'changed_prose'):
        report = quality.collect_review(rows, language, expected_prefix=expected)
        assert len(report['cases']) == 32
        assert report['linguistic_quality'] == 'NOT_RUN'
    else:
        with pytest.raises(ValueError, match='preamble'):
            quality.collect_review(rows, language, expected_prefix=expected)


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id', ('Q031', 'Q032'))
@pytest.mark.parametrize('output,expected', (
    ('First\n\nAdded\n', 3),
    ('First\r\n\r\nAdded\r\n', 3),
    ('First\r\n \t\r\nAdded\r\n', 3),
    ('First\r\ncontinued\n', 2),
    ('First\rcontinued\n', 2),
    ('', 1),
))
def test_physical_paragraph_count_is_not_source_slot_coverage(language, case_id, output, expected):
    rows = sections(language)
    first_paragraph(rows, case_id)['translated'] = output
    report = quality.collect_review(rows, language)
    item = next(row for row in report['cases'] if row['id'] == case_id)
    assert item['source_paragraphs'] == 2
    assert item['derivative_paragraphs'] == expected
    assert item['paragraph_count_matches_source'] is (expected == 2)
    assert item['nonempty_derivative_paragraphs'] == (2 if output else 1)
    assert item['derivative_sha256'] == sha256(item['derivative'].encode()).hexdigest()
    assert item['semantic_review'] == report['linguistic_quality'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
def test_equal_paragraph_count_does_not_hide_a_missing_source_slot(language):
    rows = sections(language)
    index = next(i for i, row in enumerate(rows) if row['text'] == 'RES09-Q031\n')
    prose = [row for row in rows[index+2:] if row['kind'] == 'paragraph']
    prose[0]['translated'] = 'First\n\nAdded\n'
    prose[1]['translated'] = ''
    item = next(row for row in quality.collect_review(rows, language)['cases'] if row['id'] == 'Q031')
    assert item['derivative_paragraphs'] == 2
    assert item['paragraph_count_matches_source'] is True
    assert item['nonempty_derivative_paragraphs'] == 1
    assert item['semantic_review'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id,token', [('Q023', 'QX-17'), ('Q024', 'A_B-09')])
@pytest.mark.parametrize('frame', (
    '{}.txt', '/folder/{}', '{}0', 'X{}', '{}\u200d', '{}\u0301',
    '{}:suffix', '{}\\file', '{}.other', '{}@example.invalid', '{}+suffix',
    'lowercase',
))
def test_exact_identifier_rejects_extra_corrupted_copy(language, case_id, token, frame):
    rows = sections(language)
    paragraph = first_paragraph(rows, case_id)
    extra = token.lower() if frame == 'lowercase' else frame.format(token)
    paragraph['translated'] += ' ' + extra
    report = quality.collect_review(rows, language)
    item = next(row for row in report['cases'] if row['id'] == case_id)
    assert item['output_present']
    assert item['exact_tokens'] == {token: False}
    assert item['semantic_review'] == report['linguistic_quality'] == 'NOT_RUN'
