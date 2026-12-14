"""A failed saved-query page must release the real SQLite read cursor."""
from contextlib import closing
from hashlib import sha256
import sqlite3

import pytest
from carr_library.application import LibraryApp
from carr_library.research.query_manager import QueryManager


@pytest.mark.parametrize('include_archived', [False, True])
@pytest.mark.parametrize('later_page', [False, True])
def test_invalid_saved_query_page_releases_writer_with_retained_error(tmp_path, include_archived, later_page):
    root = tmp_path / 'Бібліотека'
    old = LibraryApp(root)
    workspace = old.create_workspace('Research')
    topic = old.create_topic(workspace, 'Topic')
    old.add_text(workspace, 'Source', 'Railway history and archives.')
    hit, = old.search(workspace, 'history')
    old.save_hit(workspace, topic, hit.ref, hit.revision, 'Retained note')
    manager = QueryManager(old, workspace, topic)
    first, bad, last = [manager.create(name, 'history') for name in ('A first', 'B bad', 'C last')]
    archived = manager.archive(manager.create('D archived', 'history'))
    other = QueryManager(old, workspace, old.create_topic(workspace, 'Other'))
    untouched = other.create('Other query', 'archives')
    evidence = old.evidence(workspace, topic)
    assets = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in old.assets_dir.rglob('*') if p.is_file()}
    app = LibraryApp(root)
    manager = QueryManager(app, workspace, topic)
    # Model an invalid retained definition after opening, without changing schema or source bytes.
    with closing(sqlite3.connect(old.database, isolation_level=None)) as db:
        assert db.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
        db.execute('UPDATE research_saved_query SET query=? WHERE id=?', ('', bad.id))
    after = (first.name, first.id) if later_page else None
    # Keep the error and its traceback alive, as an error presenter may do.
    with pytest.raises(ValueError, match='invalid saved query') as retained:
        manager.list(include_archived=include_archived, after=after)
    assert retained.value.__traceback__ is not None
    # A separate maintenance connection must be able to repair only that record.
    with closing(sqlite3.connect(app.database, timeout=0)) as writer:
        writer.execute('UPDATE research_saved_query SET query=? WHERE id=?', (bad.query, bad.id))
        writer.commit()
    assert retained.value.__traceback__ is not None
    page = manager.list(include_archived=include_archived, after=after)
    expected = (() if later_page else (first,)) + (bad, last) + ((archived,) if include_archived else ())
    assert page.rows == expected
    assert page.total == 3 + int(include_archived)
    assert page.next_cursor is None
    # Ordinary user actions and the saved evidence remain usable after the repair.
    updated = manager.update(bad, 'B repaired', 'archives')
    reopened = LibraryApp(root)
    recovered = QueryManager(reopened, workspace, topic)
    assert recovered.get(bad.id) == updated
    assert recovered.get(first.id) == first
    assert recovered.get(archived.id) == archived
    assert QueryManager(reopened, workspace, other.topic).get(untouched.id) == untouched
    assert reopened.evidence(workspace, topic) == evidence
    assert {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in reopened.assets_dir.rglob('*') if p.is_file()} == assets
    with closing(sqlite3.connect(reopened.database)) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
