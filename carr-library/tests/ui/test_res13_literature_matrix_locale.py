"""RES-13: translated presentation must not change research data or exact scope."""
from types import SimpleNamespace
import pytest

from carr_library.ui.literature_matrix import (
    _UK, comparison_tags, evidence_text, theme_summary, visible_sources,
)
from carr_library.ui.studio_dialog_language import dialog_translator


def translator(language):
    return dialog_translator(SimpleNamespace(ui_language=language), _UK)


@pytest.fixture
def sample():
    row = SimpleNamespace(topic_id='root', topic_name='Тема {literal}', evidence_id='evidence-1',
        tags=('All themes', 'Мітка {name}'), note='Note {literal}\r\nПримітка',
        quotes=('Quote {number}\r\nЦитата', 'Another exact quote'),
        citations=('Citation {identity}', 'Second citation'))
    source = SimpleNamespace(title='Unknown title', author='Unknown author',
        edition='unknown', volume='2', edition_id='edition-1', revision_id='rev-1',
        evidence=(row,))
    return source, row


@pytest.mark.parametrize('language,caption', [('en', 'Exact quotation:'), ('uk', 'Точна цитата:')])
def test_exact_data_preserved(sample, language, caption):
    source, row = sample
    output = evidence_text(source, row, tr=translator(language))
    assert output.count(caption) == 2
    for value in (source.title, source.author, source.edition, row.topic_name, row.note,
                  *row.tags, *row.quotes, *row.citations, source.edition_id,
                  source.revision_id, row.evidence_id):
        assert value in output


@pytest.mark.parametrize('language,all_label,missing_label', [
    ('en', 'All themes', 'Tag: Missing {tag} (no current matches)'),
    ('uk', 'Усі теми', 'Мітка: Missing {tag} (немає поточних збігів)'),
])
def test_missing_tag_identity_preserved(language, all_label, missing_label):
    matrix = SimpleNamespace(themes=('All themes', 'Мітка {name}'))
    names, labels = comparison_tags(matrix, 'Missing {tag}', tr=translator(language))
    assert names == (None, 'All themes', 'Мітка {name}', 'Missing {tag}')
    assert labels[0] == all_label
    assert labels[-1] == missing_label
    assert labels[0] != labels[1]


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_scope_and_theme_counts(sample, language):
    source, row = sample
    matrix = SimpleNamespace(topic_id='root', sources=(source,))
    assert visible_sources(matrix, tag_filter='missing') == ()
    assert visible_sources(matrix, tag_filter='All themes') == ((source, (row,)),)
    summary = theme_summary(visible_sources(matrix), tr=translator(language))
    assert 'All themes:' in summary
    assert 'Мітка {name}:' in summary
    assert ('версій джерел: 1' if language == 'uk' else '1 source versions') in summary


@pytest.mark.parametrize('language,expected', [('en', 'Unknown title'), ('uk', 'Невідома назва')])
def test_only_missing_metadata_translated(sample, language, expected):
    source, row = sample
    source.title = None
    output = evidence_text(source, row, tr=translator(language))
    assert expected in output
    assert 'Unknown author' in output


def test_empty_summary_in_ukrainian():
    assert theme_summary((), tr=translator('uk')).startswith('У цих збережених матеріалах')
