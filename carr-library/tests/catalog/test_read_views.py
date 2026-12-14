import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from carr_library.catalog import read_views
from carr_library.catalog.membership import Catalog
from carr_library.catalog.read_views import active_collections, browse_editions, get_edition

SCHEMA = Path(__file__).with_name('catalog_membership_candidate.sql').read_text()
MANIFEST = dict(sha256='a'*64, mime='text/plain', size=8)


class CatalogReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = sqlite3.connect(Path(self.tmp.name)/'catalog.db')
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA recursive_triggers=ON')
        self.db.executescript('CREATE TABLE workspace(id TEXT PRIMARY KEY);'+SCHEMA)
        self.db.executemany('INSERT INTO workspace VALUES(?)', [('a',), ('b',)])
        self.db.commit()
        self.db.execute('BEGIN')
        self.a, self.b = Catalog(self.db, 'a'), Catalog(self.db, 'b')
        for catalog, authors, name in [(self.a, ('Олена', 'Žan'), 'Local'),
                                       (self.b, ('Private',), 'Other')]:
            catalog.add_work('w', 'Історія 100%_test', authors)
            catalog.add_edition('e1', 'w', MANIFEST, language='uk', edition='1')
            catalog.create_collection('c', name)
            catalog.assign('c', 'e1')
        self.a.add_edition('e2', 'w', MANIFEST, language='en', edition='2')
        self.a.add_work('unknown')
        self.a.add_edition('e3', 'unknown', MANIFEST)
        self.a.create_collection('old', 'Archived')
        self.a.assign('old', 'e2')
        self.a.archive('old')
        self.b.create_collection('b-only', 'Private')

    def test_callback_scope_and_archive(self):
        self.assertEqual(active_collections(self.a), (('c', 'Local'),))
        self.assertEqual(active_collections(self.b), (('b-only', 'Private'), ('c', 'Other')))
        self.assertEqual([r.edition_id for r in browse_editions(self.a, collection='c')], ['e1'])
        for collection in ('old', 'b-only'):
            with self.assertRaises(ValueError):
                browse_editions(self.a, collection=collection)
        self.assertEqual(len(browse_editions(self.a)), 3)

    def test_author_scope_and_order(self):
        self.assertEqual(browse_editions(self.a, author='Private'), ())
        self.assertEqual(browse_editions(self.b)[0].authors, ('Private',))
        self.assertEqual(browse_editions(self.a, author='Žan')[0].authors, ('Олена', 'Žan'))
        self.assertEqual(browse_editions(self.a)[2].authors, ())

    def test_literal_and_combined_filters(self):
        self.assertEqual([r.edition_id for r in browse_editions(self.a, title='%_')], ['e1', 'e2'])
        self.assertEqual(browse_editions(self.a, title="' OR 1=1 --"), ())
        self.assertEqual(browse_editions(self.a, author='олена'), ())
        self.assertEqual([r.edition_id for r in browse_editions(self.a, title='Історія',
                         author='Олена', language='en', edition='2')], ['e2'])
        self.assertEqual(browse_editions(self.a, language='uk', edition='2'), ())

    def test_bounded_pages_no_split_author_list(self):
        first = browse_editions(self.a, limit=1)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].authors, ('Олена', 'Žan'))
        second = browse_editions(self.a, after=first[0].edition_id, limit=2)
        self.assertEqual([r.edition_id for r in second], ['e2', 'e3'])
        self.assertEqual(browse_editions(self.a, after='e3'), ())

    def test_invalid_input(self):
        for kwargs in ({'limit':True}, {'limit':501}, {'limit':0}, {'after':''},
                       {'title':''}, {'author':'\x00'}, {'edition':'\ud800'}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                browse_editions(self.a, **kwargs)

    def test_read_only_and_transaction_required(self):
        changes = self.db.total_changes
        active_collections(self.a)
        browse_editions(self.a)
        self.assertEqual(self.db.total_changes, changes)
        self.db.commit()
        with self.assertRaises(ValueError):
            active_collections(self.a)
        with self.assertRaises(ValueError):
            browse_editions(self.a)

    def test_real_reopen(self):
        self.db.commit()
        with sqlite3.connect(Path(self.tmp.name)/'catalog.db') as reader:
            reader.execute('PRAGMA foreign_keys=ON')
            reader.execute('BEGIN')
            cat = Catalog(reader, 'a')
            self.assertEqual(len(browse_editions(cat)), 3)
            self.assertEqual(active_collections(cat), (('c', 'Local'),))
        reader.close()

    def test_exact_edition_identity_does_not_cross_workspace_or_reinterpret_id(self):
        changes = self.db.total_changes
        self.assertEqual(get_edition(self.a, 'e1'), browse_editions(self.a, limit=1)[0])
        self.assertEqual(get_edition(self.a, 'e1').authors, ('Олена', 'Žan'))
        self.assertEqual(get_edition(self.b, 'e1').authors, ('Private',))
        self.assertIsNone(get_edition(self.a, 'e3').title)
        for identity in ('missing', "' OR 1=1 --", '1'):
            with self.subTest(identity=identity), self.assertRaisesRegex(ValueError, 'unknown edition'):
                get_edition(self.a, identity)
        self.assertEqual(self.db.total_changes, changes)

    def test_exact_edition_requires_identity_and_snapshot(self):
        for identity in (None, '', 1, '\x00', '\ud800'):
            with self.subTest(identity=repr(identity)), self.assertRaises(ValueError):
                get_edition(self.a, identity)
        self.db.commit()
        with self.assertRaisesRegex(ValueError, 'caller snapshot'):
            get_edition(self.a, 'e1')

    def _assert_failed_read_releases_cursor(self, route, column_count):
        # Ensure the result has multiple rows: a failed row factory must not
        # leave an unfinished statement holding a file-backed read lock.
        self.a.create_collection('z', 'Second')
        self.db.commit()
        self.db.execute('BEGIN')
        expected = route(self.a)
        self.db.rollback()
        self.assertGreaterEqual(len(expected), 2)
        self.db.execute('BEGIN')
        failure = ValueError('synthetic row conversion failure')

        def fail_selected_statement(cursor, row):
            if len(cursor.description) == column_count:
                raise failure
            return row

        self.db.row_factory = fail_selected_statement
        try:
            route(self.a)
        except ValueError as error:
            self.assertIs(error, failure)
            retained = error  # Keep the cursor-owning traceback alive.
        else:
            self.fail('original read failure was lost')
        finally:
            self.db.row_factory = None
            self.db.rollback()
        with closing(sqlite3.connect(Path(self.tmp.name)/'catalog.db', timeout=0)) as writer:
            writer.execute('INSERT INTO workspace VALUES(?)', ('new',))
            writer.commit()
        self.assertIs(retained, failure)
        self.db.execute('BEGIN')
        self.assertEqual(route(self.a), expected)
        self.db.rollback()

    def test_failed_collection_read_releases_cursor(self):
        self._assert_failed_read_releases_cursor(active_collections, 2)

    def test_failed_edition_read_releases_cursor(self):
        self._assert_failed_read_releases_cursor(browse_editions, 8)

    def _assert_cursor_cleanup_failure(self, cleanup):
        expected = active_collections(self.a)
        db, scope = read_views._snapshot(self.a)
        closed = []
        cursors = []

        class CursorProxy:
            def __init__(self, cursor):
                self.cursor = cursor

            def __iter__(self):
                return iter(self.cursor)

            def close(self):
                closed.append(True)
                self.cursor.close()
                raise cleanup

        class DatabaseProxy:
            def execute(self, *args, **kwargs):
                cursor = CursorProxy(db.execute(*args, **kwargs))
                cursors.append(cursor)
                return cursor

        primary = ValueError('synthetic row conversion failure')

        def fail_selected_statement(cursor, row):
            if len(cursor.description) == 2:
                raise primary
            return row

        self.db.row_factory = fail_selected_statement
        expected_error = primary if isinstance(cleanup, Exception) else cleanup
        try:
            with patch.object(read_views, '_snapshot', return_value=(DatabaseProxy(), scope)):
                with self.assertRaises(type(expected_error)) as caught:
                    active_collections(self.a)
        finally:
            self.db.row_factory = None
            self.db.rollback()

        self.assertIs(caught.exception, expected_error)
        self.assertEqual(closed, [True])
        self.assertEqual(len(cursors), 1)

        # A second connection must be able to write; the failed reader no longer
        # owns a live statement even while the original exception is retained.
        with closing(sqlite3.connect(Path(self.tmp.name)/'catalog.db', timeout=0)) as writer:
            writer.execute('INSERT INTO workspace VALUES(?)', ('new',))
            writer.commit()
        self.db.execute('BEGIN')
        self.assertEqual(active_collections(self.a), expected)
        self.db.rollback()
        return caught.exception, primary

    def test_failed_read_preserves_primary_when_cursor_close_raises_oserror(self):
        cleanup = OSError('synthetic cursor close failure')
        error, primary = self._assert_cursor_cleanup_failure(cleanup)
        self.assertIs(error, primary)
        self.assertIn(
            'Catalog read cursor cleanup also failed: OSError',
            error.__notes__,
        )

    def test_keyboard_interrupt_during_cursor_close_is_not_suppressed(self):
        interrupt = KeyboardInterrupt('synthetic cursor close interrupt')
        error, primary = self._assert_cursor_cleanup_failure(interrupt)
        self.assertIs(error, interrupt)
        self.assertIs(error.__context__, primary)
