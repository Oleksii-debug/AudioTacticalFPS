"""BibTeX resource identifiers do not acquire text-typography substitutions."""
import json

import pytest

from carr_library.research.academic_library import _parse_import, normalize_doi
from carr_library.research.bibtex_import import parse_bibtex


@pytest.mark.parametrize(('field', 'literal'), [
    ('doi', '10.1234/a--b'),
    ('doi', '10.1234/a---b'),
    ('doi', '10.1234/with~tilde'),
    ('doi', "10.1234/two''quotes"),
    ('doi', '10.1234/two``quotes'),
    ('doi', '10.1234/what?`really'),
    ('doi', '10.1234/look!`here'),
    ('doi', '10.1234/research&development'),
    ('doi', '10.1234/Ä--Ї'),
    ('url', 'https://example.org/a--b'),
    ('url', 'https://example.org/a---b'),
    ('url', 'https://example.org/~research'),
    ('url', "https://example.org/two''quotes"),
    ('url', 'https://example.org/two``quotes'),
    ('url', 'https://example.org/look!`here'),
    ('url', 'https://example.org/?first=1&second=2'),
    ('url', 'https://example.org/Дослідження--štúdia'),
])
def test_plain_identifier_punctuation_survives_import(field, literal):
    source = '@article{paper,title={Study},' + field + '={' + literal + '}}'
    [(raw, _)] = parse_bibtex(source)
    assert raw[field] == literal
    [(fields, _)], _ = _parse_import(source.encode('utf-8'), 'bibtex')
    assert fields[field] == (normalize_doi(literal) if field == 'doi' else literal)


@pytest.mark.parametrize(('field', 'expression', 'expected'), [
    ('doi', r'{10.1234/a\_b\%25\#part\&other\$value--end}',
     '10.1234/a_b%25#part&other$value--end'),
    ('url', r'{https://example.org/a\_b\%25\#part\&other\$value--end}',
     'https://example.org/a_b%25#part&other$value--end'),
    ('url', r'{\url{https://example.org/~research?a=1\&b=2}}',
     'https://example.org/~research?a=1&b=2'),
    ('doi', r'{10.1234/{\textasciitilde}item{\textasciicircum}x--y}',
     '10.1234/~item^x--y'),
    ('url', r'{https://example.org/{\textbraceleft}item{\textbraceright}--x}',
     'https://example.org/{item}--x'),
    ('doi', 'prefix # {a--b}', '10.1234/a--b'),
    ('url', 'site # {~research?a=1&b=2}',
     'https://example.org/~research?a=1&b=2'),
])
def test_identifier_decoding_reuses_escapes_wrappers_and_strings(field, expression, expected):
    source = ('@string{prefix={10.1234/}}\n@string{site={https://example.org/}}\n'
              '@book{paper,title={Study},' + field + '=' + expression + '}')
    [(fields, _)], _ = _parse_import(source.encode('utf-8'), 'bibtex')
    assert fields[field] == expected
    assert source.splitlines()[-1] in fields['notes']


def test_identifiers_keep_literal_characters_while_prose_keeps_tex_typography():
    source = r'''@book{paper,
        title={M{\"u}ller -- {NASA} and \v{S}t\'{u}dia},
        pages={12--30}, author={Garc\'{i}a, Mar\'{i}a},
        doi={10.1234/a--b}, url={https://example.org/~research?a=1&b=2}}
    '''
    [(fields, _)], _ = _parse_import(source.encode('utf-8'), 'bibtex')
    assert fields['title'] == 'Müller – NASA and Štúdia'
    assert fields['pages'] == '12–30'
    assert fields['authors'] == ('García, María',)
    assert fields['doi'] == '10.1234/a--b'
    assert fields['url'] == 'https://example.org/~research?a=1&b=2'


@pytest.mark.parametrize('bad_url', [
    r'https://example.org/a\ b', r'https://example.org/{\textbackslash}bad',
    'file:///local/notes', 'https://user:password@example.org/private',
])
def test_literal_url_decoding_keeps_existing_url_refusals(bad_url):
    source = ('@book{good,title={Good}}\n'
              '@book{bad,title={Bad},url={' + bad_url + '}}')
    with pytest.raises(ValueError, match='public HTTP or HTTPS URL'):
        _parse_import(source.encode('utf-8'), 'bibtex')


def test_bibtex_import_does_not_conflate_typographic_and_literal_dois(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.ui.academic_library_dialog import AcademicController

    app = LibraryApp(tmp_path / 'library')
    controller = AcademicController(app, app.create_workspace('Research'))
    original = controller.create(dict(title='Other article', doi='10.1234/a–b'))
    data = b'@article{incoming,title={New article},doi={10.1234/a--b}}'
    preview = controller.preview(data, 'bibtex')
    assert preview.entries[0].fields['doi'] == '10.1234/a--b'
    assert preview.entries[0].duplicate_ids == ()
    result = controller.import_selected(preview, (0,))
    assert len(result.imported_ids) == 1
    imported = controller.get(result.imported_ids[0])
    reopened = AcademicController(LibraryApp(app.root), controller.workspace)
    assert reopened.get(imported.id).doi == '10.1234/a--b'
    assert reopened.get(original.id) == original


@pytest.mark.parametrize(('doi', 'url'), [
    ('10.1234/A--B', 'https://example.org/~research?a=1&b=2#part'),
    ('10.1234/Ä---Ї', 'https://example.org/Дослідження--štúdia'),
    ('10.1234/_%#&$~^{}', 'https://example.org/_%25#&$~^{}'),
])
def test_export_import_reopen_preserves_identifier_and_scope(tmp_path, doi, url):
    from carr_library.application import LibraryApp
    from carr_library.ui.academic_library_dialog import AcademicController

    app = LibraryApp(tmp_path / 'library')
    source = AcademicController(app, app.create_workspace('Source'))
    target = AcademicController(app, app.create_workspace('Target'))
    original = source.create(dict(title='Праця – Study – Štúdia', doi=doi, url=url,
                                  notes='PRIVATE-NOTE', tags=('PRIVATE-TAG',)))
    exported = source.export(identity=original.id, format='bibtex', include_notes=False)
    assert 'PRIVATE-NOTE' not in exported and 'PRIVATE-TAG' not in exported
    assert target.list() == ()
    preview = target.preview(exported.encode('utf-8'), 'bibtex')
    assert preview.entries[0].fields['doi'] == original.doi
    assert preview.entries[0].fields['url'] == original.url
    result = target.import_selected(preview, (0,))
    assert len(result.imported_ids) == 1
    reopened = AcademicController(LibraryApp(app.root), target.workspace)
    imported = reopened.get(result.imported_ids[0])
    assert (imported.doi, imported.url) == (original.doi, original.url)
    assert source.get(original.id) == original
    assert imported.edition_id is None
    csl = json.loads(reopened.export(identity=imported.id, format='csl-json'))
    assert csl[0]['DOI'] == original.doi and csl[0]['URL'] == original.url
    repeat = reopened.preview(exported.encode('utf-8'), 'bibtex')
    assert repeat.entries[0].duplicate_ids == (imported.id,)
