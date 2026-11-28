"""Observe the unchanged Windows 2 GiB TXT recovery/reader acceptance.

This is a diagnostic only. The real case keeps every import, restore, source
and 60-second reader oracle. Observers forward native SQL arguments/results and
the existing progress callback; they do not grant selections or change budgets.
A failed real case remains failed after separately labelled read-only diagnosis.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
from time import monotonic
import traceback

QUERY = ('SELECT ordinal,physical,printed,verified,digest FROM page '
         'WHERE revision=? ORDER BY ordinal LIMIT ?')
NO_DIGEST = ('SELECT ordinal,physical,printed,verified FROM page '
             'WHERE revision=? ORDER BY ordinal LIMIT ?')
MAX_REPORT = 512 * 1024
_REAL_CONNECT = sqlite3.connect


class IOCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        'read_operations', 'write_operations', 'other_operations',
        'read_bytes', 'write_bytes', 'other_bytes')]


def process_io():
    """This Python process only: cumulative OS I/O, not a process-family peak."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.argtypes = ()
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessIoCounters.argtypes = (wintypes.HANDLE, ctypes.POINTER(IOCounters))
    kernel.GetProcessIoCounters.restype = wintypes.BOOL
    result = IOCounters()
    if not kernel.GetProcessIoCounters(kernel.GetCurrentProcess(), ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {name: int(getattr(result, name)) for name, _ in result._fields_}


def observed_io():
    try:
        return dict(status='PASS', counters=process_io())
    except Exception as error:
        return dict(status='NOT_RUN', error_type=type(error).__name__, error=str(error)[:200])


def difference(before, after):
    if before.get('status') != 'PASS' or after.get('status') != 'PASS':
        return dict(status='NOT_RUN', before=before, after=after)
    value = {name: after['counters'][name] - before['counters'][name]
             for name in before['counters']}
    if any(number < 0 for number in value.values()):
        return dict(status='NOT_RUN', error='The process I/O counters regressed.')
    return dict(status='PASS', counters=value)


def emit(kind, value):
    text = json.dumps(dict(kind=kind, **value), ensure_ascii=True, sort_keys=True)
    if len(text.encode('ascii')) > MAX_REPORT:
        raise AssertionError('The bounded diagnostic record is too large.')
    print('CARR_READER_DIAGNOSTIC ' + text, flush=True)


class MeasuredCursor:
    def __init__(self, cursor, connection, record, start, before):
        self.cursor, self.connection, self.record = cursor, connection, record
        self.start, self.before = start, before

    def fetchall(self):
        try:
            result = self.cursor.fetchall()
            self.record.update(status='PASS', rows=len(result))
            if result:
                self.record.update(first_ordinal=result[0]['ordinal'],
                                   last_ordinal=result[-1]['ordinal'])
            return result
        except BaseException as error:
            self.record.update(status='FAILED', error_type=type(error).__name__,
                               error=str(error)[:1000])
            raise
        finally:
            self.record.update(elapsed_seconds=monotonic() - self.start,
                               process_io=difference(self.before, observed_io()))
            self.connection.observed_active = None
            emit('actual_descriptor_query', self.record)

    def __getattr__(self, name):
        return getattr(self.cursor, name)


class ObservedConnection(sqlite3.Connection):
    observation = None
    observed_active = None

    def set_progress_handler(self, callback, n):
        if callback is None:
            return super().set_progress_handler(None, n)

        def observed():
            self.observation['progress_callbacks'] += 1
            active = self.observed_active
            if active is not None:
                active['progress_callbacks'] += 1
            return callback()

        self.observation['progress_quantum'] = n
        return super().set_progress_handler(observed, n)

    def execute(self, sql, parameters=()):
        if sql != QUERY:
            return super().execute(sql, parameters)
        if self.observed_active is not None or self.observation.get('query') is not None:
            raise AssertionError('The actual reader issued an unexpected second descriptor query.')
        record = dict(status='RUNNING', parameters=list(parameters),
                      progress_callbacks=0, progress_quantum=1000)
        self.observation['query'] = record
        self.observed_active = record
        start, before = monotonic(), observed_io()
        try:
            cursor = super().execute(sql, parameters)
        except BaseException as error:
            record.update(status='FAILED', error_type=type(error).__name__,
                          error=str(error)[:1000], elapsed_seconds=monotonic() - start,
                          process_io=difference(before, observed_io()))
            self.observed_active = None
            emit('actual_descriptor_query', record)
            raise
        return MeasuredCursor(cursor, self, record, start, before)


def plans(library, workspace, parameters):
    # No query is pre-warmed. EXPLAIN runs only after the actual constructor
    # returned or failed and uses a new guarded read-only snapshot.
    with library._search_read(workspace, 10, lambda: False) as (db, budget):
        result = dict(sqlite_version=sqlite3.sqlite_version,
                      page_size=db.execute('PRAGMA page_size').fetchone()[0],
                      page_count=db.execute('PRAGMA page_count').fetchone()[0],
                      cache_size=db.execute('PRAGMA cache_size').fetchone()[0],
                      auto_vacuum=db.execute('PRAGMA auto_vacuum').fetchone()[0])
        result['query_plan'] = [list(row) for row in db.execute(
            'EXPLAIN QUERY PLAN ' + QUERY, parameters).fetchmany(65)]
        result['opcodes'] = [list(row) for row in db.execute(
            'EXPLAIN ' + QUERY, parameters).fetchmany(257)]
        result['without_digest_plan'] = [list(row) for row in db.execute(
            'EXPLAIN QUERY PLAN ' + NO_DIGEST, parameters).fetchmany(65)]
        if len(result['query_plan']) > 64 or len(result['without_digest_plan']) > 64 or len(result['opcodes']) > 256:
            raise AssertionError('The native SQL plan exceeded the diagnostic bound.')
        budget.check()
        return result


def compare_without_digest(library, workspace, parameters):
    record = dict(status='RUNNING', scope='post-failure read-only metadata without digest',
                  timeout_seconds=60, progress_callbacks=0, progress_quantum=1000,
                  caveat='A later separate snapshot; filesystem cache state is not controlled.')
    start, before = monotonic(), observed_io()
    try:
        with library._search_read(workspace, 60, lambda: False) as (db, budget):
            def progress():
                record['progress_callbacks'] += 1
                return int(budget.stopped())
            db.set_progress_handler(progress, 1000)
            rows = db.execute(NO_DIGEST, parameters).fetchall()
            if len(rows) > parameters[1]:
                raise AssertionError('The diagnostic SELECT exceeded its original row limit.')
            record.update(status='PASS', rows=len(rows))
            if rows:
                record.update(first_ordinal=rows[0]['ordinal'], last_ordinal=rows[-1]['ordinal'])
            budget.check()
    except (Exception, KeyboardInterrupt) as error:
        record.update(status='FAILED', error_type=type(error).__name__, error=str(error)[:1000])
    finally:
        record.update(elapsed_seconds=monotonic() - start,
                      process_io=difference(before, observed_io()))
    emit('separate_no_digest_comparison', record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workdir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if os.name != 'nt':
        raise RuntimeError('This fixed observation requires actual Windows.')
    from carr_library.reader.reading_desk import ReadingDesk
    import carr_library
    installed = Path(carr_library.__file__).resolve(strict=True)
    if 'site-packages' not in {part.casefold() for part in installed.parts}:
        raise AssertionError('The actual production package must be installed.')
    script = Path(__file__).resolve()
    scenario_path = script.parents[2] / 'carr-library' / 'scripts' / 'large_source_acceptance.py'
    scenario_before = scenario_path.read_bytes()
    observer_before = script.read_bytes()
    spec = importlib.util.spec_from_file_location('_actual_large_source_acceptance', scenario_path)
    scenario = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scenario)
    args.workdir.mkdir(mode=0o700, parents=False, exist_ok=False)
    report = dict(schema='carr-reading-desk-sql-diagnostic/1', status='RUNNING',
                  source_bytes=2 * 1024**3, txt_mib=2048, worker_timeout_seconds=7200,
                  actual_reading_desk_timeout_seconds=60, pdf='NOT_RUN',
                  installed_package=str(installed), stages=[], readers=[],
                  process_io_scope='this diagnostic Python process only',
                  progress_scope='existing native progress callback counts; not exact VM-step totals')
    real_timed, real_init = scenario.timed, ReadingDesk.__init__
    owned_apps = []
    original_failure = None

    def timed(target, name, operation):
        if len(report['stages']) >= 32:
            raise AssertionError('The actual scenario exceeded its bounded stage inventory.')
        stage = dict(name=name, status='RUNNING')
        report['stages'].append(stage)
        start, before = monotonic(), observed_io()
        emit('stage_begin', stage)
        try:
            result = real_timed(target, name, operation)
            stage['status'] = 'PASS'
            return result
        except BaseException as error:
            stage.update(status='FAILED', error_type=type(error).__name__, error=str(error)[:1000])
            raise
        finally:
            stage.update(elapsed_seconds=monotonic() - start,
                         process_io=difference(before, observed_io()))
            emit('stage_end', stage)

    def observed_init(self, library, workspace, edition, *arguments, **options):
        if len(report['readers']) >= 8:
            raise AssertionError('The fixed TXT case exceeded its reader-construction bound.')
        record = dict(number=len(report['readers']) + 1, library_name=library.root.name,
                      status='RUNNING', timeout=options.get('timeout', 60.0),
                      progress_callbacks=0)
        report['readers'].append(record)
        if all(app is not library for app in owned_apps):
            owned_apps.append(library)
        target_uri = library.database.as_uri() + '?mode=ro'

        def connect(database, *connect_args, **connect_options):
            if database == target_uri:
                if 'factory' in connect_options:
                    raise AssertionError('An unexpected connection factory cannot be replaced.')
                connection = _REAL_CONNECT(database, *connect_args,
                    **dict(connect_options, factory=ObservedConnection))
                connection.observation = record
                return connection
            return _REAL_CONNECT(database, *connect_args, **connect_options)

        start, before = monotonic(), observed_io()
        failed = False
        sqlite3.connect = connect
        try:
            result = real_init(self, library, workspace, edition, *arguments, **options)
            record['status'] = 'PASS'
            return result
        except BaseException as error:
            failed = True
            record.update(status='FAILED', error_type=type(error).__name__, error=str(error)[:1000])
            raise
        finally:
            sqlite3.connect = _REAL_CONNECT
            record.update(elapsed_seconds=monotonic() - start,
                          process_io=difference(before, observed_io()))
            parameters = record.get('query', {}).get('parameters')
            if parameters is not None:
                try:
                    record['native_plan'] = plans(library, workspace, parameters)
                    if failed:
                        record['separate_no_digest_comparison'] = compare_without_digest(
                            library, workspace, parameters)
                except (Exception, KeyboardInterrupt) as diagnostic_error:
                    record['diagnostic_error'] = dict(type=type(diagnostic_error).__name__,
                                                    message=str(diagnostic_error)[:1000])
            emit('actual_reader', record)

    scenario.timed, ReadingDesk.__init__ = timed, observed_init
    try:
        report['actual_txt_result'] = scenario.text_case(args.workdir, 2048, 7200)
        report['status'] = 'PASS'
    except BaseException as error:
        original_failure = error
        report.update(status='FAILED', error_type=type(error).__name__, error=str(error)[:1000])
        traceback.print_exc()
    finally:
        scenario.timed, ReadingDesk.__init__, sqlite3.connect = real_timed, real_init, _REAL_CONNECT
        cleanup = []
        for app in owned_apps:
            try:
                cleanup.append(dict(library_name=app.root.name, close_search=app.close_search() is True))
            except BaseException as error:
                cleanup.append(dict(library_name=app.root.name, error=type(error).__name__))
        report['retained_search_cleanup'] = cleanup
        diagnostic_failures = []
        if scenario_path.read_bytes() != scenario_before or script.read_bytes() != observer_before:
            diagnostic_failures.append('The exact scenario or observer source changed.')
        if any(item.get('close_search') is not True for item in cleanup):
            diagnostic_failures.append('An observed search owner did not confirm closure.')
        report['diagnostic_failures'] = diagnostic_failures
        if diagnostic_failures:
            report['status'] = 'FAILED'
        report['scenario_sha256'] = sha256(scenario_before).hexdigest()
        report['observer_sha256'] = sha256(observer_before).hexdigest()
        raw = (json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + '\n').encode('ascii')
        if len(raw) > MAX_REPORT:
            raise AssertionError('The final diagnostic report exceeded its byte bound.')
        with args.output.open('xb') as output:
            output.write(raw)
        emit('final', dict(status=report['status'], report=str(args.output),
                           pdf='NOT_RUN', original_failure_preserved=original_failure is not None))
    return 1 if report['status'] != 'PASS' else 0


if __name__ == '__main__':
    raise SystemExit(main())
