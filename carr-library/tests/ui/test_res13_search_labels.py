import pytest
from carr_library.ui.search_labels import search_caption, search_accessible_name

BUTTONS = ('&Search', 'Next source &page', 'Build &advanced query', 'Cancel &operation',
           'View source conte&xt', 'Copy &quotation', 'Copy ci&tation',
           'Sa&ve quotation to a topic', '&Close')

@pytest.mark.parametrize('language', ['en', 'uk'])
def test_unique_mnemonics(language):
    captions = [search_caption(text, language) for text in BUTTONS]
    keys = [text.split('&')[1][0].lower() for text in captions]
    assert keys == list('spaoxqtvc')
    assert len(set(keys)) == len(keys)
    for caption in captions:
        name = search_accessible_name(caption)
        assert name and '&' not in name and not name.endswith(')')

@pytest.mark.parametrize('text', ['Exact phrase', 'Whole word', 'All words on one page',
    'Thematic (local keywords)', 'Semantic (local model)', 'Advanced (Boolean and proximity)',
    'Short quotations', 'Thematic excerpts', 'Research Search Center', 'Search Center status',
    'Cancellation requested. Wait for the operation to finish.',
    'Operation cancelled. Search again to load results.', 'Enter a search query.'])
def test_bilingual(text):
    assert search_caption(text, 'en') == text
    assert search_caption(text, 'uk') != text
    assert search_caption(text, 'unknown') == text

@pytest.mark.parametrize('text', ['Ґанок & Олена', 'A && B', 'Library: /tmp/ї', 'E123: raw diagnostic', '50'])
def test_preserve_non_catalogue_text(text):
    assert search_caption(text, 'uk') == text

@pytest.mark.parametrize('caption,expected', [('A && &B','A & B'), ('Шукати (&S)','Шукати'), ('&Close','Close')])
def test_accessible_name(caption, expected):
    assert search_accessible_name(caption) == expected
