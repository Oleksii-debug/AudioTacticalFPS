"""Frozen review corpus must admit exact literal IDs, not literal-only fake output."""
import pytest
from tests.assistant.test_res09_quality_cases import quality, sections


def split_identifier(rows, case_id, token, *, outputs=('translated left', 'translated right')):
    index = next(i for i, row in enumerate(rows) if row['text'] == quality.marker(case_id) + '\n')
    index = next(i for i in range(index + 1, len(rows)) if rows[i]['kind'] == 'paragraph')
    original = rows[index]['text']
    left, right = original.split(' ' + token + ' ')
    literal = ' ' + token + ' '
    rows[index:index+1] = [dict(kind='paragraph', text=left, translated=outputs[0]),
                          dict(kind='literal', text=literal, translated=literal),
                          dict(kind='paragraph', text=right, translated=outputs[1])]
    return index


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('case_id,token', [('Q023', 'QX-17'), ('Q024', 'A_B-09')])
@pytest.mark.parametrize('outputs,complete,present', [
    (('left', 'right'), 1, True), (('', 'right'), 0, True),
    (('left', ''), 0, True), (('', ''), 0, False),
])
def test_protected_identifier_review(language, case_id, token, outputs, complete, present):
    rows = sections(language)
    split_identifier(rows, case_id, token, outputs=outputs)
    item = next(row for row in quality.collect_review(rows, language)['cases'] if row['id'] == case_id)
    assert item['source_paragraphs'] == 1
    assert item['nonempty_derivative_paragraphs'] == complete
    assert item['output_present'] is present
    assert item['exact_tokens'] == {token: True}
    assert item['semantic_review'] == 'NOT_RUN'


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('mutation', ('missing_open', 'missing_close', 'marker_spacing', 'extra_newline', 'hidden_fence'))
def test_exact_frozen_frames_and_body(language, mutation):
    rows = sections(language)
    index = next(i for i, row in enumerate(rows) if row['text'] == 'RES09-Q001\n')
    if mutation == 'missing_open':
        del rows[index-1]
    elif mutation == 'missing_close':
        del rows[index+1]
    elif mutation == 'marker_spacing':
        rows[index]['text'] = rows[index]['translated'] = ' RES09-Q001\n'
    elif mutation == 'extra_newline':
        rows.insert(index+3, dict(kind='literal', text='\n', translated='\n'))
    else:
        rows.insert(index+3, dict(kind='literal', text='```\n', translated='```\n'))
    with pytest.raises(ValueError):
        quality.collect_review(rows, language)


@pytest.mark.parametrize('language', ('en', 'uk'))
@pytest.mark.parametrize('mutation', ('changed_literal', 'prose_as_literal', 'wrong_token'))
def test_protected_literal_is_not_a_license_to_hide_prose(language, mutation):
    rows = sections(language)
    index = split_identifier(rows, 'Q024', 'A_B-09')
    if mutation == 'changed_literal':
        rows[index+1]['translated'] = ' A B-09 '
    elif mutation == 'prose_as_literal':
        rows[index]['kind'] = 'literal'
        rows[index]['translated'] = rows[index]['text']
    else:
        rows[index+1]['text'] = rows[index+1]['translated'] = ' QX-17 '
    with pytest.raises(ValueError):
        quality.collect_review(rows, language)
