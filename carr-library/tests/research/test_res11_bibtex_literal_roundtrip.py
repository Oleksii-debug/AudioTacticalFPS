"""Real text-only bibliography roundtrips through the current metadata schema."""
import sqlite3

import pytest

from carr_library.research.academic_library import AcademicLibrary
from carr_library.storage.academic_schema import ACADEMIC_SCHEMA
from carr_library.storage.revisions import SCHEMA_V3


@pytest.fixture
def libraries(tmp_path):
    path = tmp_path / 'references.sqlite'
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA recursive_triggers=ON')
    db.executescript(SCHEMA_V3 + ACADEMIC_SCHEMA + '\nPRAGMA user_version=4;')
    for workspace in ('original', 'imported'):
        db.execute('INSERT INTO workspace VALUES(?)', (workspace,))
        db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)',
                   (workspace, workspace))
    db.execute('BEGIN')
    try:
        yield path, db, AcademicLibrary(db, 'original'), AcademicLibrary(db, 'imported')
    finally:
        db.close()


@pytest.mark.parametrize('label', (
    '3-тє, доповнене — Final {literal}',
    'Unmatched opening { title',
    'Unmatched closing } title',
    r'Literal \input{never-read.txt} \ and & $ # _ ~ ^',
), ids=('balanced-braces', 'opening-brace', 'closing-brace', 'literal-tex-and-escapes'))
def test_literal_text_survives_export_preview_selected_import_and_reopen(libraries, label):
    path, db, original_library, imported_library = libraries
    fields = dict(title=label, container_title=label, publisher=label, abstract=label)
    original = original_library.create(**fields, notes='PrivateNoteMarker')
    exported = original_library.export((original.id,), format='bibtex')
    assert 'PrivateNoteMarker' not in exported

    preview = imported_library.import_preview(exported.encode('utf-8'), format='bibtex')
    entry, = preview.entries
    assert {name: entry.fields[name] for name in fields} == fields
    assert not any('Unexpanded TeX' in warning or 'Unrecognized TeX syntax' in warning
                   for warning in entry.warnings)
    result = imported_library.import_selected(preview, (0,))
    imported = imported_library.get(result.imported_ids[0])
    assert {name: getattr(imported, name) for name in fields} == fields
    assert {name: getattr(original_library.get(original.id), name) for name in fields} == fields
    assert imported.edition_id is None
    db.commit()

    reopened = sqlite3.connect(path, isolation_level=None)
    try:
        reopened.execute('PRAGMA foreign_keys=ON')
        reopened.execute('BEGIN')
        persisted = AcademicLibrary(reopened, 'imported').get(imported.id)
        assert {name: getattr(persisted, name) for name in fields} == fields
        assert persisted.edition_id is None
    finally:
        reopened.close()
