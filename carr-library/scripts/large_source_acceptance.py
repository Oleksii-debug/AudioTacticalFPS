"""Actual, finite large-original qualification; never forge sizes or skip work.

The TXT fixture really crosses the old 128 MiB source and 512 MiB journal/DB
limits. The PDF fixture is a real painted page plus an unused streamed PDF
object. It qualifies original-byte handling, not large scanned-page OCR.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import monotonic

MIB = 1024**2


def make_text(path, mebibytes):
    hashed = sha256()
    with path.open('xb') as output:
        def write(block):
            output.write(block)
            hashed.update(block)
        # Actual short fields also place the last selection beyond position
        # 10,000; no database insertion or synthetic ordinal bypass is used.
        write(b'Largeproofneedle exact original\r\n\f' + b'x\f' * 10001)
        block = b'\\' * MIB
        remaining = mebibytes * MIB
        while remaining:
            current = block[:min(len(block), remaining)]
            write(current)
            remaining -= len(current)
        write('\fTailproofneedle exact source Україна\r\n'.encode('utf-8'))
        output.flush()
        os.fsync(output.fileno())
    return hashed.hexdigest()


def make_pdf(path, mebibytes):
    """Use pypdf for the real page; append one valid unused incremental stream."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    content = DecodedStreamObject()
    content.set_data(b'BT /F1 16 Tf 40 700 Td (Pdfprofileproof exact painted source) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(content)
    with path.open('xb') as output:
        writer.write(output)
    writer.close()
    with path.open('rb') as incoming:
        reader = PdfReader(incoming)
        root = reader.trailer['/Root'].indirect_reference
        root_id, root_generation = root.idnum, root.generation
        new_id = int(reader.trailer['/Size'])
        incoming.seek(max(0, path.stat().st_size - 8192))
        endings = re.findall(rb'startxref\s+(\d+)\s+%%EOF', incoming.read(8192))
        if not endings:
            raise ValueError('The fixture producer did not emit a conventional final cross-reference.')
        previous = int(endings[-1])
        reader.close()
    with path.open('ab') as output:
        output.write(b'\n')
        offset = output.tell()
        length = mebibytes * MIB
        output.write(f'{new_id} 0 obj\n<< /Length {length} >>\nstream\n'.encode('ascii'))
        block, remaining = b'A' * MIB, length
        while remaining:
            amount = min(len(block), remaining)
            output.write(block[:amount])
            remaining -= amount
        output.write(b'\nendstream\nendobj\n')
        cross_reference = output.tell()
        output.write((f'xref\n{new_id} 1\n{offset:010d} 00000 n \n'
            f'trailer\n<< /Size {new_id + 1} /Root {root_id} {root_generation} R /Prev {previous} >>\n'
            f'startxref\n{cross_reference}\n%%EOF\n').encode('ascii'))
        output.flush()
        os.fsync(output.fileno())
    hashed = sha256()
    with path.open('rb') as incoming:
        for block in iter(lambda: incoming.read(MIB), b''):
            hashed.update(block)
    return hashed.hexdigest()


def timed(report, name, operation):
    started = monotonic()
    value = operation()
    report[name + '_seconds'] = monotonic() - started
    return value


def configure_fixture_resources(app, original_bytes):
    """Select this test library's declared disk policy; never alter defaults."""
    from dataclasses import replace
    from carr_library.operations import ResourceBroker
    if type(original_bytes) is not int or not 0 < original_bytes <= 4 * 1024**3:
        raise ValueError('The fixture policy needs the exact bounded original byte count.')
    broker = ResourceBroker.for_app(app.root)
    before = broker.limits
    # The existing worker declares 10x the selected source plus journal/scratch.
    # This test profile also admits the already planned snapshot overlap.
    selected = replace(before, disk_bytes=max(before.disk_bytes,
                                              12 * original_bytes + 2 * 1024**3))
    broker.configure(selected)
    return selected


# This is an acceptance-only observer. It never replaces the product query,
# its progress handler, its cancellation callback, or its 60-second allowance.
_READER_DESCRIPTOR_SQL = (
    'SELECT ordinal,physical,printed,verified,digest FROM page '
    'WHERE revision=? ORDER BY ordinal LIMIT ?')
_READER_DIAGNOSTIC_LIMIT = 16384


def _reader_error(error):
    result = {'type': type(error).__name__[:128]}
    for name in ('sqlite_errorcode', 'sqlite_errorname'):
        value = getattr(error, name, None)
        if type(value) is int or type(value) is str and len(value) <= 128:
            result[name] = value
    return result


def _reader_catalog_identity(library):
    """Metadata only: no database payload is read or held across the attempt."""
    from carr_library.audio.jobs import checked_directory, regular_file, _windows_descriptor
    from carr_library.native_file_metadata import stream_change_time

    root, path = Path(library.root), Path(library.database)
    if checked_directory(root) != root or path.parent != root:
        raise ValueError('The diagnostic requires the exact private library root.')
    root_before = root.lstat()
    before = regular_file(path)
    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if before.st_nlink != 1:
        raise ValueError('The diagnostic catalog has a file alias.')
    descriptor = (_windows_descriptor(path, 0x80, share=0x7) if os.name == 'nt'
                  else os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                               | getattr(os, 'O_CLOEXEC', 0)))
    try:
        incoming = os.fdopen(descriptor, 'rb')
    except BaseException:
        os.close(descriptor)
        raise
    with incoming:
        opened = os.fstat(incoming.fileno())
        if stamp(opened) != stamp(before):
            raise ValueError('The diagnostic catalog changed while opening metadata.')
        changed = stream_change_time(incoming)
        if (stamp(os.fstat(incoming.fileno())) != stamp(opened)
                or stream_change_time(incoming) != changed
                or stamp(regular_file(path)) != stamp(before)):
            raise ValueError('The diagnostic catalog changed during metadata inspection.')
    root_after = root.lstat()
    if (checked_directory(root) != root
            or (root_before.st_dev, root_before.st_ino, root_before.st_mode)
            != (root_after.st_dev, root_after.st_ino, root_after.st_mode)):
        raise ValueError('The diagnostic library root changed.')
    return {'root': [root_after.st_dev, root_after.st_ino, root_after.st_mode],
            'catalog': list(stamp(before)), 'native_change_time': changed}


def _reader_post_attempt(library, parameters):
    """Explain only after the original context finishes and DB-API is closed.

    This logical connection check does not independently prove native handle
    destruction; SQLite close_v2 may defer it for outstanding statements.

    The five-second limit is cooperative SQLite progress/deadline admission,
    not an independently interruptible bound on connect or filesystem calls.
    No original page rows are selected, counted, scanned, warmed, or copied.
    """
    started = monotonic()
    deadline = started + 5.0
    result = {'status': 'RUNNING', 'position': 'AFTER_CONFIRMED_DBAPI_CONNECTION_CLOSED',
              'deadline_seconds': 5.0, 'deadline_kind': 'COOPERATIVE',
              'plan_scope': 'POST_ATTEMPT_EQP_NOT_CAPTURED_EXECUTION_PLAN'}
    def check():
        if monotonic() >= deadline:
            raise TimeoutError('The post-attempt metadata deadline expired.')
    def rows(db, sql, arguments=(), *, maximum=8, text_limit=256):
        check()
        values = db.execute(sql, arguments).fetchmany(maximum + 1)
        check()
        if len(values) > maximum:
            raise ValueError('The post-attempt metadata row bound was exceeded.')
        for row in values:
            if len(row) > 8 or any(not (value is None or type(value) is int
                    or type(value) is str and len(value) <= text_limit) for value in row):
                raise ValueError('The post-attempt metadata cell bound was exceeded.')
        return [list(row) for row in values]
    try:
        with closing(sqlite3.connect(library.database.as_uri() + '?mode=ro', uri=True,
                                    isolation_level=None, timeout=0)) as db:
            db.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
            try:
                check()
                db.execute('PRAGMA query_only=ON')
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA recursive_triggers=ON')
                db.execute('BEGIN')
                result['sqlite'] = rows(db, 'SELECT sqlite_version(),sqlite_source_id()', maximum=1)
                result['page_size'] = rows(db, 'PRAGMA page_size', maximum=1)
                result['page_count'] = rows(db, 'PRAGMA page_count', maximum=1)
                result['cache_size'] = rows(db, 'PRAGMA cache_size', maximum=1)
                result['page_columns'] = rows(db, 'SELECT cid,name,type,"notnull",dflt_value,pk '
                    'FROM pragma_table_info(?) ORDER BY cid LIMIT 17', ('page',), maximum=16)
                indexes = rows(db, 'SELECT seq,name,"unique",origin,partial '
                    'FROM pragma_index_list(?) ORDER BY seq LIMIT 9', ('page',))
                result['page_indexes'] = indexes
                result['index_columns'] = []
                for index in indexes:
                    if len(index) != 5 or type(index[1]) is not str:
                        raise ValueError('The post-attempt index name is invalid.')
                    result['index_columns'].append({'name': index[1], 'columns': rows(db,
                        'SELECT seqno,cid,name,"desc",coll,"key" FROM pragma_index_xinfo(?) '
                        'ORDER BY seqno LIMIT 17', (index[1],), maximum=16)})
                result['eqp'] = rows(db, 'EXPLAIN QUERY PLAN ' + _READER_DESCRIPTOR_SQL,
                                     parameters, text_limit=1024)
                check()
            finally:
                db.set_progress_handler(None, 0)
                db.rollback()
        result['status'] = 'COMPLETE'
    except Exception as error:
        result.update(status='ERROR', error=_reader_error(error))
    finally:
        result['elapsed_seconds'] = monotonic() - started
    if len(json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')) > 12288:
        return {'status': 'ERROR', 'position': result['position'],
                'deadline_seconds': 5.0, 'deadline_kind': 'COOPERATIVE',
                'plan_scope': result['plan_scope'], 'error': {'type': 'DiagnosticSizeBound'},
                'elapsed_seconds': result['elapsed_seconds']}
    return result


def observed_final_reader(library, workspace, edition, diagnostic):
    """Forward the exact final ReadingDesk call and retain its original error."""
    from carr_library.reader.reading_desk import ReadingDesk

    observer_errors = []
    def observe(operation, *, active_error=None):
        try:
            return True, operation()
        except BaseException as error:
            # Ordinary diagnostic failures never change the real operation.
            # While propagating a real failure, even a secondary interrupt must
            # not replace that exact original exception.
            if active_error is None and not isinstance(error, Exception):
                raise
            try:
                if len(observer_errors) < 8:
                    observer_errors.append({'type': type(error).__name__[:128]})
                diagnostic['observer_errors'] = observer_errors
            except BaseException as reporting_error:
                if active_error is None and not isinstance(reporting_error, Exception):
                    raise
            return False, None
    observe(lambda: diagnostic.update(
        schema='carr-final-reader-observation/1',
        query_sha256=sha256(_READER_DESCRIPTOR_SQL.encode('ascii')).hexdigest(),
        observations=[], contexts=0, target_statements=0,
        original_context_finished=False, original_connection_closed=None,
        closure_check='NOT_OBSERVED', instance_method_restored=None,
        closure_scope='DBAPI_LOGICAL_ONLY_NATIVE_DESTRUCTION_NOT_PROVEN',
        qualifier='Passive timings; post-attempt plan is not an I/O or cold-cache diagnosis.'))
    captured = {'parameters': None, 'connection_closed': False, 'restored': False}
    missing = object()
    namespace = library.__dict__
    previous = namespace.get('_search_read', missing)
    original = library._search_read
    original_error = None
    def identity(label):
        try:
            value = _reader_catalog_identity(library)
            diagnostic[label] = value
            return value
        except Exception as error:
            diagnostic[label] = {'error': _reader_error(error)}
            return None
    _, before = observe(lambda: identity('identity_before'))
    def sample(stage, budget, *, error=None, row_count=None):
        # Read fields only. remaining(), stopped() and check() would invoke the
        # real cancellation callback and alter the operation being observed.
        now = monotonic()
        item = {'stage': stage, 'elapsed_seconds': now - (budget.deadline - budget.timeout),
                'remaining_seconds': budget.deadline - now, 'latched': bool(budget.latched)}
        if error is not None:
            item['error'] = _reader_error(error)
        if row_count is not None:
            item['row_count'] = row_count
        if len(diagnostic['observations']) < 16:
            diagnostic['observations'].append(item)
        else:
            diagnostic['observation_bound_reached'] = True
    class Cursor:
        def __init__(self, cursor, budget):
            self.cursor, self.budget = cursor, budget
        def __getattr__(self, name):
            return getattr(self.cursor, name)
        def __iter__(self):
            return iter(self.cursor)
        def fetchall(self):
            # The original query uses a one-shot temporary C cursor. Do not
            # retain an extra statement through this Python traceback.
            cursor = self.cursor
            self.cursor = None
            try:
                observe(lambda: sample('target_fetch_before', self.budget))
                try:
                    values = cursor.fetchall()
                except BaseException as error:
                    observe(lambda: sample('target_fetch_error', self.budget, error=error),
                            active_error=error)
                    raise
                observe(lambda: sample('target_fetch_return', self.budget, row_count=len(values)))
                return values
            finally:
                cursor = None
    class Connection:
        def __init__(self, db, budget):
            self.db, self.budget = db, budget
        def __getattr__(self, name):
            return getattr(self.db, name)
        def execute(self, statement, *arguments, **keywords):
            if statement != _READER_DESCRIPTOR_SQL:
                return self.db.execute(statement, *arguments, **keywords)
            def capture():
                diagnostic['target_statements'] += 1
                if (len(arguments) == 1 and not keywords and type(arguments[0]) is tuple
                        and len(arguments[0]) == 2 and type(arguments[0][0]) is str
                        and 0 < len(arguments[0][0]) <= 1024
                        and type(arguments[0][1]) is int and 1 <= arguments[0][1] <= 65537):
                    captured['parameters'] = arguments[0]
                    diagnostic['revision_sha256'] = sha256(arguments[0][0].encode('utf-8')).hexdigest()
                    diagnostic['selected_limit'] = arguments[0][1]
            observe(capture)
            observe(lambda: sample('target_execute_before', self.budget))
            try:
                cursor = self.db.execute(statement, *arguments, **keywords)
            except BaseException as error:
                observe(lambda: sample('target_execute_error', self.budget, error=error),
                        active_error=error)
                raise
            try:
                observe(lambda: sample('target_execute_return', self.budget))
                wrapped, value = observe(lambda: Cursor(cursor, self.budget))
                return value if wrapped else cursor
            finally:
                # A new observer interrupt before fetchall must not retain the
                # successfully created temporary cursor in this frame either.
                cursor = None
    @contextmanager
    def observed_read(*arguments, **keywords):
        db = budget = None
        context_error = None
        observe(lambda: diagnostic.__setitem__('contexts', diagnostic.get('contexts', 0) + 1))
        try:
            with original(*arguments, **keywords) as (db, budget):
                observe(lambda: diagnostic.__setitem__('timeout_seconds', budget.timeout))
                observe(lambda: sample('read_ready', budget))
                wrapped, value = observe(lambda: Connection(db, budget))
                yield (value if wrapped else db), budget
            observe(lambda: sample('context_return_after_exit', budget))
        except BaseException as error:
            context_error = error
            if budget is not None:
                observe(lambda: sample('context_error_after_exit', budget, error=error),
                        active_error=error)
            raise
        finally:
            def confirm_closed():
                diagnostic['original_context_finished'] = True
                if type(db) is not sqlite3.Connection:
                    diagnostic['closure_check'] = 'NO_REAL_CONNECTION_OBSERVED'
                    return
                # This DB-API attribute issues no SQL and invokes no progress
                # callback. A real closed connection rejects the access.
                try:
                    db.in_transaction
                except sqlite3.ProgrammingError:
                    captured['connection_closed'] = True
                    diagnostic['original_connection_closed'] = True
                    diagnostic['closure_check'] = 'CLOSED_DBAPI_ATTRIBUTE'
                else:
                    diagnostic['original_connection_closed'] = False
                    diagnostic['closure_check'] = 'STILL_OPEN'
            observe(confirm_closed, active_error=context_error)
    try:
        observe(lambda: namespace.__setitem__('_search_read', observed_read))
        desk = ReadingDesk(library, workspace, edition, timeout=60)
        observe(lambda: diagnostic.__setitem__('outcome', 'RETURNED'))
        return desk
    except BaseException as error:
        original_error = error
        def failure():
            diagnostic['outcome'] = 'RAISED'
            diagnostic['original_error'] = _reader_error(error)
        observe(failure, active_error=error)
        raise
    finally:
        # Restoration is attempted independently of report bookkeeping. Any
        # failure is secondary to an already-active original operation error.
        def restore():
            if previous is missing:
                namespace.pop('_search_read', None)
            else:
                namespace['_search_read'] = previous
            captured['restored'] = namespace.get('_search_read', missing) is previous
        observe(restore, active_error=original_error)
        observe(lambda: diagnostic.__setitem__('instance_method_restored', captured['restored']),
                active_error=original_error)
        def finish():
            after = identity('identity_after_original')
            same = before is not None and before == after
            diagnostic['identity_stable_during_original'] = same
            if (same and captured['connection_closed'] and captured['restored']
                    and diagnostic['contexts'] == diagnostic['target_statements'] == 1
                    and captured['parameters'] is not None):
                diagnostic['post_attempt'] = _reader_post_attempt(library, captured['parameters'])
                last = identity('identity_after_diagnostic')
                diagnostic['post_attempt']['catalog_identity_stable'] = last is not None and last == after
                if last is None or last != after:
                    diagnostic['post_attempt']['status'] = 'STALE'
            else:
                diagnostic['post_attempt'] = {'status': 'NOT_RUN',
                    'reason': 'Requires one unchanged target, confirmed closed connection and restored instance.'}
            if len(json.dumps(diagnostic, ensure_ascii=True, allow_nan=False).encode('ascii')) > _READER_DIAGNOSTIC_LIMIT:
                diagnostic['post_attempt'] = {'status': 'ERROR', 'error': {'type': 'DiagnosticSizeBound'}}
        finished, _ = observe(finish, active_error=original_error)
        if not finished:
            observe(lambda: diagnostic.__setitem__('post_attempt',
                    {'status': 'ERROR', 'error': {'type': 'SecondaryObservationFailure'}}),
                    active_error=original_error)


def text_case(root, mebibytes, timeout, *, reader_diagnostic=None):
    from carr_library.application import LibraryApp, open_existing_library
    from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
    from carr_library.ingest.source_profiles import LargeTextProfile
    from carr_library.ingest.streamed_text import TextProfile, inspect_text
    from carr_library.ingest.worker import load_request
    from carr_library.library_backup import restore_backup, verify_backup
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.book_source import capture_source
    report = {}
    source = root / 'Large original.txt'
    original_digest = timed(report, 'fixture', lambda: make_text(source, mebibytes))
    original_bytes = source.stat().st_size
    assert original_bytes > 128 * MIB
    try:
        inspect_text(source, TextProfile())
    except ValueError:
        pass
    else:
        raise AssertionError('The legacy profile silently admitted a larger source.')
    profile = LargeTextProfile(original_bytes)
    app = LibraryApp(root / 'original library')
    policy = configure_fixture_resources(app, original_bytes)
    report['resource_policy'] = policy.to_dict()
    workspace = app.create_workspace('Measured large original')
    observed = 0
    def cancelled():
        nonlocal observed
        journal = app.root / 'imports.sqlite'
        try:
            with closing(sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True, timeout=0)) as db:
                observed = db.execute('SELECT count(*) FROM checkpoint').fetchone()[0]
        except sqlite3.Error:
            return False
        return observed >= 2
    stopped = timed(report, 'owned_cancel', lambda: app.import_file(workspace, source,
        title='Large original', source_profile=profile, timeout=timeout, cancelled=cancelled))
    assert stopped['state'] == 'cancelled' and observed >= 2, stopped
    request = load_request(app.root, stopped['request_id'])
    assert request['version'] == 3 and request['asset_sha256'] == original_digest
    assert app.browse(workspace) == ()
    pending = root / 'pending backup'
    pending_digest = timed(report, 'pending_backup', lambda: app.backup(
        pending, capacity_profile=LARGE_SOURCE_PROFILE))
    timed(report, 'pending_verify', lambda: verify_backup(pending, pending_digest))
    source.unlink()
    restored_root = timed(report, 'pending_restore', lambda: restore_backup(
        pending, root / 'resumed library', pending_digest))
    resumed = open_existing_library(restored_root)
    from carr_library.operations import ResourceBroker
    assert ResourceBroker.for_app(resumed.root).limits == policy
    # These are exclusively this script's completed private fixture directories.
    # Remove duplicate phases before allocating the next full-size snapshot.
    shutil.rmtree(app.root)
    shutil.rmtree(pending)
    completed = timed(report, 'owned_resume', lambda: resumed.resume_import(
        workspace, stopped['request_id'], timeout=timeout))
    assert completed['state'] == 'complete' and completed['asset'] == original_digest, completed
    journal_bytes = (resumed.root / 'imports.sqlite').stat().st_size
    database_bytes = resumed.database.stat().st_size
    assert journal_bytes > 512 * MIB, journal_bytes
    assert database_bytes > 512 * MIB, database_bytes
    desk = ReadingDesk(resumed, workspace, completed['edition'], timeout=60)
    assert 10000 < len(desk.pages) <= 65536
    tail = desk.page(len(desk.pages))
    assert tail.verified and tail.raw_text == 'Tailproofneedle exact source Україна\r\n'
    capture = capture_source(resumed, workspace, completed['edition'],
        first=tail.ordinal, last=tail.ordinal, timeout=min(3600, timeout))
    assert capture['text'] == tail.raw_text
    assert capture['source_anchor']['positions'][0]['ordinal'] == tail.ordinal
    hit = resumed.search_page(workspace, 'Largeproofneedle exact original', limit=1,
                              timeout=60).results[0]
    assert hit.verified and resumed.copy(workspace, hit.ref, hit.revision, 'quote') == 'Largeproofneedle exact original'
    complete = root / 'complete backup'
    complete_digest = timed(report, 'complete_backup', lambda: resumed.backup(
        complete, capacity_profile=LARGE_SOURCE_PROFILE))
    timed(report, 'complete_verify', lambda: verify_backup(complete, complete_digest))
    shutil.rmtree(resumed.root)
    final_root = timed(report, 'complete_restore', lambda: restore_backup(
        complete, root / 'final library', complete_digest))
    final = open_existing_library(final_root)
    final_desk = (ReadingDesk(final, workspace, completed['edition'], timeout=60)
                  if reader_diagnostic is None else observed_final_reader(
                      final, workspace, completed['edition'], reader_diagnostic))
    assert final_desk.page(tail.ordinal).raw_text == tail.raw_text
    report.update(status='PASS', original_bytes=original_bytes, original_sha256=original_digest,
        database_bytes=database_bytes, journal_bytes=journal_bytes, actual_fragments=len(desk.pages),
        final_ordinal=tail.ordinal, backup_sha256=complete_digest,
        checks=['real source above 128 MiB', 'real journal and catalog above 512 MiB',
                'owned running-child cancellation', 'retained input after external source deletion',
                'pending v4 / complete v6 restore', 'fresh isolated resume', 'late reader and source anchor',
                'independent exact TXT quotation', 'reopened restored reader'],
        scale_claim='Only these measured bytes/fragments and this runtime; the 4 GiB code cap is not a measured claim.')
    return report


def pdf_case(root, mebibytes, timeout):
    from carr_library.application import LibraryApp, open_existing_library
    from carr_library.backup_capacity import LARGE_SOURCE_PROFILE
    from carr_library.ingest.source_profiles import PdfProfile
    from carr_library.library_backup import restore_backup, verify_backup
    report = {}
    source = root / 'Large Український original.pdf'
    original_digest = timed(report, 'fixture', lambda: make_pdf(source, mebibytes))
    original_bytes = source.stat().st_size
    assert original_bytes > 128 * MIB
    app = LibraryApp(root / 'pdf library')
    policy = configure_fixture_resources(app, original_bytes)
    report['resource_policy'] = policy.to_dict()
    workspace = app.create_workspace('Measured file-backed PDF')
    result = timed(report, 'owned_import', lambda: app.import_file(workspace, source,
        source_profile=PdfProfile(original_bytes), timeout=timeout))
    assert result['state'] == 'complete' and result['asset'] == original_digest, result
    hit = app.search_page(workspace, 'Pdfprofileproof exact painted source',
                           limit=1, timeout=60).results[0]
    assert not hit.verified
    timed(report, 'explicit_page_review', lambda: app.review_pdf_page(
        workspace, hit.ref, hit.revision, 'Synthetic fixture reviewer', confirmed=True))
    verified = app.search_page(workspace, 'Pdfprofileproof exact painted source',
                                limit=1, timeout=60).results[0]
    assert verified.verified
    assert app.copy(workspace, verified.ref, verified.revision, 'quote') == 'Pdfprofileproof exact painted source'
    backup = root / 'pdf backup'
    digest = timed(report, 'backup', lambda: app.backup(backup, capacity_profile=LARGE_SOURCE_PROFILE))
    timed(report, 'verify', lambda: verify_backup(backup, digest))
    source.unlink()
    shutil.rmtree(app.root)
    restored = timed(report, 'restore', lambda: restore_backup(backup, root / 'restored pdf', digest))
    reopened = open_existing_library(restored)
    from carr_library.operations import ResourceBroker
    assert ResourceBroker.for_app(reopened.root).limits == policy
    hit = reopened.search_page(workspace, 'Pdfprofileproof exact painted source',
                                limit=1, timeout=60).results[0]
    assert hit.verified
    report.update(status='PASS', original_bytes=original_bytes, original_sha256=original_digest,
        actual_physical_pages=1, backup_sha256=digest,
        checks=['real PDF original above 128 MiB', 'current isolated pypdf/PDFium page extraction',
                'explicit independent approval boundary', 'complete original checksum',
                'external original removed', 'typed complete restore and reviewed quotation'],
        ocr_quality='NOT_MEASURED', multi_page_complex_pdf_performance='NOT_MEASURED')
    return report


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workdir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--expected-package', type=Path, required=True,
                        help='Exact installed carr_library/__init__.py; source shadowing is refused')
    parser.add_argument('--txt-mib', type=int, default=257)
    parser.add_argument('--pdf-mib', type=int, default=129)
    parser.add_argument('--timeout', type=float, default=3600)
    args = parser.parse_args(arguments)
    if (not 257 <= args.txt_mib <= 3072 or not 129 <= args.pdf_mib <= 3072
            or not math.isfinite(args.timeout) or not 1 <= args.timeout <= 7200):
        parser.error('Select finite real fixture sizes and a 1–7200 second owned-worker allowance.')
    import carr_library
    if Path(carr_library.__file__).resolve(strict=True) != args.expected_package.resolve(strict=True):
        raise ValueError('The acceptance process did not import the explicitly selected installed package.')
    workdir = args.workdir.resolve(strict=True)
    if not workdir.is_dir():
        raise ValueError('Choose an existing private fixture work directory.')
    # The phases use separate private trees. Cover both the retained snapshot
    # overlap and the unchanged worker's conservative 10x disk reservation,
    # including for a PDF whose large unused stream does not expand in memory.
    required = max(12 * (args.txt_mib * MIB), 12 * (args.pdf_mib * MIB)) + 2 * 1024**3
    available = shutil.disk_usage(workdir).free
    if available < required:
        raise ValueError('Insufficient free space for the declared measured fixture/backup phases.')
    report = dict(status='RUNNING', installed_package_verified=True, peak_ram='NOT_MEASURED',
                  peak_vram='NOT_MEASURED', physical_audio='NOT_APPLICABLE',
                  selected_txt_mib=args.txt_mib, selected_pdf_mib=args.pdf_mib,
                  required_free_bytes=required, observed_initial_free_bytes=available,
                  resource_profile='Explicit per-fixture disk allowance; production defaults unchanged')
    try:
        with TemporaryDirectory(prefix='carr-large-txt-', dir=workdir) as temporary:
            report['reader_diagnostic'] = {}
            report['txt'] = text_case(Path(temporary), args.txt_mib, args.timeout,
                                      reader_diagnostic=report['reader_diagnostic'])
        with TemporaryDirectory(prefix='carr-large-pdf-', dir=workdir) as temporary:
            report['pdf'] = pdf_case(Path(temporary), args.pdf_mib, args.timeout)
        report['status'] = 'PASS'
    except BaseException as exc:
        report.update(status='FAIL', error_type=type(exc).__name__, error_message=str(exc)[:1000])
        raise
    finally:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                               encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
