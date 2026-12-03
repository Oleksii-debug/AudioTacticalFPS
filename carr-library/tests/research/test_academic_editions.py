"""Publication editions survive real reference storage and interchange."""
import csv
import io
import json

import pytest

from carr_library.application import LibraryApp
from carr_library.research.academic_library import AcademicLibrary


@pytest.fixture
def application(tmp_path):
    app = LibraryApp(tmp_path / 'references')
    workspace = app.create_workspace('Reference editions')
    other = app.create_workspace('Roundtrip destination')
    return app, workspace, other


def test_edition_is_durable_searchable_and_never_a_source_link(application):
    app, workspace, other = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        row = library.create(title='Research methods', edition='Друге, виправлене')
        assert row.edition_id is None
        assert library.list(query='виправлене') == (row,)
        updated = library.update(row.id, expected=row, edition='Third, annotated')
        assert library.list(query='виправлене') == ()
        assert library.list(query='annotated') == (updated,)
        assert updated.created_utc == row.created_utc
        assert updated.updated_utc > row.updated_utc
        assert library.update(updated.id, expected=updated, edition=updated.edition) == updated
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 0
    reopened = LibraryApp(app.root)
    with reopened.read(workspace) as db:
        assert AcademicLibrary(db, workspace).get(row.id) == updated
    with reopened.read(other) as db:
        assert AcademicLibrary(db, other).list(query='annotated') == ()


def test_edition_validation_rejects_nontext_controls_and_overflow_without_writes(application):
    app, workspace, _ = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        row = library.create(title='Boundary', edition='я' * 4000)
        for invalid in (None, True, 2, ['second'], 'я' * 4001,
                        'Second\nTY  - BOOK', 'Second\x00', '\u202eSecond'):
            with pytest.raises(ValueError, match='edition'):
                library.create(title='Invalid edition', edition=invalid)
            with pytest.raises(ValueError, match='edition'):
                library.update(row.id, expected=row, edition=invalid)
        assert library.list() == (row,)
        cleared = library.update(row.id, expected=row, edition='')
        assert cleared.edition == '' and cleared.edition_id is None


@pytest.mark.parametrize(('format', 'data'), (
    ('ris', 'TY  - BOOK\nTI  - Methods\nET  - Друге, виправлене\nN1  - PrivateNoteMarker\nER  - \n'),
    ('csl-json', '[{"type":"book","title":"Methods","edition":"Друге, виправлене",'
                 '"note":"PrivateNoteMarker"}]'),
    ('bibtex', '@book{methods,title={Methods},edition={Друге, виправлене},'
               'note={PrivateNoteMarker}}'),
))
def test_real_import_export_roundtrip_retains_edition_without_private_notes(application, format, data):
    app, workspace, other = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        preview = library.import_preview(data.encode('utf-8'), format=format)
        entry, = preview.entries
        assert entry.fields['edition'] == 'Друге, виправлене'
        assert not any('not imported' in warning for warning in entry.warnings)
        result = library.import_selected(preview, (0,))
        saved = library.get(result.imported_ids[0])
        assert saved.edition == entry.fields['edition'] and saved.edition_id is None
        output = library.export((saved.id,), format=format)
        assert 'PrivateNoteMarker' not in output
        assert 'PrivateNoteMarker' in library.export((saved.id,), format=format, include_notes=True)
    with app.write(other) as db:
        library = AcademicLibrary(db, other)
        preview = library.import_preview(output.encode('utf-8'), format=format)
        result = library.import_selected(preview, (0,))
        copied = library.get(result.imported_ids[0])
        assert copied.title == saved.title
        assert copied.edition == saved.edition
        assert copied.edition_id is None
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 0


@pytest.mark.parametrize('label', (
    '3-тє, доповнене — Final {literal}',
    'Unmatched opening { edition',
    'Unmatched closing } edition',
    r'Literal \input{never-read.txt} \ and & $ # _ ~ ^',
), ids=('balanced-braces', 'opening-brace', 'closing-brace', 'literal-tex-and-escapes'))
def test_bibtex_edition_export_roundtrip_preserves_literal_characters(application, label):
    app, workspace, other = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        original = library.create(title='Literal edition transport', edition=label,
                                  notes='PrivateNoteMarker')
        exported = library.export((original.id,), format='bibtex')
        assert 'PrivateNoteMarker' not in exported
    with app.write(other) as db:
        library = AcademicLibrary(db, other)
        preview = library.import_preview(exported.encode('utf-8'), format='bibtex')
        entry, = preview.entries
        assert entry.fields['edition'] == label
        assert not any('TeX in edition' in warning or 'TeX syntax in edition' in warning
                       for warning in entry.warnings)
        result = library.import_selected(preview, (0,))
        copied = library.get(result.imported_ids[0])
        assert copied.edition == label and copied.edition_id is None
        assert db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 0


def test_csl_numeric_edition_is_preserved_and_nontext_values_are_rejected(application):
    app, workspace, _ = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        preview = library.import_preview(b'[{"title":"Methods","edition":2}]', format='csl-json')
        assert preview.entries[0].fields['edition'] == '2'
        imported = library.import_selected(preview, (0,))
        assert json.loads(library.export(imported.imported_ids, format='csl-json'))[0]['edition'] == '2'
        for invalid in (True, None, {}, [], 2.5):
            data = json.dumps([dict(title='Invalid edition', edition=invalid)]).encode('utf-8')
            with pytest.raises(ValueError, match='edition'):
                library.import_preview(data, format='csl-json')
        assert len(library.list()) == 1


def test_repeated_ris_edition_agrees_or_fails_explicitly(application):
    app, workspace, _ = application
    with app.read(workspace) as db:
        library = AcademicLibrary(db, workspace)
        repeated = b'TY  - BOOK\nTI  - Methods\nET  - Second\nET  - Second\nER  - \n'
        assert library.import_preview(repeated, format='ris').entries[0].fields['edition'] == 'Second'
        conflict = repeated.replace(b'ET  - Second\nER', b'ET  - Third\nER')
        with pytest.raises(ValueError, match='Conflicting'):
            library.import_preview(conflict, format='ris')
        assert library.list() == ()


def test_bibtex_local_crossref_inherits_edition_and_keeps_child_override(application):
    app, workspace, _ = application
    data = b'''@string{ed = {Second, revised}}
        @book{parent,title={Collected methods},edition=ed}
        @inbook{child,title={A chapter},crossref={parent}}
        @inbook{override,title={Other chapter},crossref={parent},edition={Third}}'''
    with app.read(workspace) as db:
        preview = AcademicLibrary(db, workspace).import_preview(data, format='bibtex')
        parent, child, override = preview.entries
        assert parent.fields['edition'] == child.fields['edition'] == 'Second, revised'
        assert override.fields['edition'] == 'Third'
        assert any('inherited' in warning and 'edition' in warning for warning in child.warnings)
        assert child.fields['edition_id'] is None


def test_csv_and_text_keep_edition_as_metadata_and_csv_remains_inert(application):
    app, workspace, _ = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        row = library.create(title='Methods', edition='=SUM(1,2)', notes='PrivateNoteMarker')
        exported = library.export((row.id,), format='csv')
        record, = csv.DictReader(io.StringIO(exported))
        assert record['text_encoding'] == 'json-value-v1'
        assert record['edition_json'].startswith('"')
        assert json.loads(record['edition_json']) == row.edition
        assert 'notes_json' not in record and 'PrivateNoteMarker' not in exported
        text = library.export((row.id,), format='text')
        assert 'Edition: =SUM(1,2)' in text and 'PrivateNoteMarker' not in text


def test_edition_preserves_duplicate_suggestions_without_inventing_matches(application):
    app, workspace, _ = application
    with app.write(workspace) as db:
        library = AcademicLibrary(db, workspace)
        first = library.create(title='Methods', authors=('Author',), year='2020', edition='First')
        second = library.create(title='Methods', authors=('Author',), year='2020', edition='Second')
        unrelated = library.create(title='Other publication', edition='Second')
        groups = library.duplicates()
        assert len(groups) == 1
        assert groups[0].exact is False
        assert set(groups[0].reference_ids) == {first.id, second.id}
        assert 'review editions' in groups[0].reason
        preview = library.import_preview(b'[{"type":"book","title":"Methods","author":[{"literal":"Author"}],'
            b'"issued":{"date-parts":[[2020]]},"edition":"Third"}]', format='csl-json')
        assert set(preview.entries[0].duplicate_ids) == {first.id, second.id}
        imported = library.import_selected(preview, (0,))
        assert library.get(imported.imported_ids[0]).edition == 'Third'
        assert library.get(unrelated.id) == unrelated
        one = library.create(title='Identifier one', doi='10.5555/edition', edition='First')
        two = library.create(title='Identifier two', doi='10.5555/edition', edition='Second')
        assert any(group.exact and set(group.reference_ids) == {one.id, two.id}
                   for group in library.duplicates())
