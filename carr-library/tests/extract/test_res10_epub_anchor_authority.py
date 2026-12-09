"""A visible EPUB fragment must not conceal duplicate IDs in omitted XML."""
from hashlib import sha256
from zipfile import ZipFile

import pytest
from carr_library.extract.epub_ordered import _Budget, _chapter

PATH = 'OPS/розділ ľ.xhtml'
VISIBLE = '<p id="місце">Ґанок і ľalia</p>'


def chapter(tmp_path, body, *, head='', root_attrs=''):
    source = tmp_path / 'книга ľ.epub'
    with ZipFile(source, 'w') as archive:
        archive.writestr(PATH, f'<html xmlns="http://www.w3.org/1999/xhtml" {root_attrs}>'
                               f'<head>{head}</head><body>{body}</body></html>')
    digest = sha256(source.read_bytes()).digest()
    warnings = set()
    budget = _Budget()
    with ZipFile(source) as archive:
        result = _chapter(archive, PATH, budget, warnings)
    assert sha256(source.read_bytes()).digest() == digest
    return result, warnings, budget


@pytest.mark.parametrize('omitted', [
    '<p hidden="" id="місце">приховано</p>',
    '<div hidden=""><span id="місце">приховано</span></div>',
    '<div hidden=""><span xml:id="місце">приховано</span></div>',
    '<script id="місце">omitted</script>',
    '<style id="місце">omitted</style>',
    '<template><p id="місце">приховано</p></template>',
])
@pytest.mark.parametrize('before', [True, False])
def test_omitted_duplicate_is_ambiguous(tmp_path, omitted, before):
    result, _, _ = chapter(tmp_path, omitted + VISIBLE if before else VISIBLE + omitted)
    assert result[0] == 'Ґанок і ľalia'
    assert result[4] == {'місце': None}


@pytest.mark.parametrize('kwargs', [
    {'head': '<title id="місце">Назва</title>'},
    {'root_attrs': 'xml:id="місце"'},
])
def test_non_body_duplicate_is_ambiguous(tmp_path, kwargs):
    result, _, _ = chapter(tmp_path, VISIBLE, **kwargs)
    assert result[0] == 'Ґанок і ľalia'
    assert result[4] == {'місце': None}


def test_unique_visible_unicode_offset_and_omitted_distinct_id(tmp_path):
    result, warnings, budget = chapter(tmp_path,
        '<p>Початок</p><p hidden="" id="інше">приховано</p>' + VISIBLE)
    assert result[0] == 'Початок\nҐанок і ľalia'
    assert result[4] == {'місце': len('Початок\n')}
    assert 'hidden_content_omitted' in warnings
    assert budget.anchors == 1


def test_identical_id_and_xml_id_on_one_node_is_not_duplicate(tmp_path):
    result, _, _ = chapter(tmp_path, VISIBLE.replace('id="місце"',
        'id="місце" xml:id="місце"'))
    assert result[4] == {'місце': 0}


def test_visible_duplicate_stays_ambiguous(tmp_path):
    result, _, _ = chapter(tmp_path, VISIBLE + VISIBLE)
    assert result[4] == {'місце': None}


def test_only_hidden_anchor_has_no_published_offset(tmp_path):
    result, _, _ = chapter(tmp_path,
        '<p>Початок</p><p hidden="" id="місце">приховано</p>')
    assert result[4] == {}
