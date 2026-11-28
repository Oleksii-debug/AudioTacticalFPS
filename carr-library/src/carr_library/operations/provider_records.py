"""Read-only observations of the existing provider budget ledger.

No ledger, provider, credential vault, database table or output directory is
created. The row digest is explicitly distinct from a hash of the SQLite file.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from ._state import local_path, regular
from .models import ResourceStateError

_ID = re.compile(r'[a-zA-Z0-9_-]{1,100}\Z')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_FIELDS = ('id', 'job', 'request_hash', 'estimate_micros', 'state', 'output_sha256')
_STATES = {'reserved', 'cancelled_before_send', 'complete', 'uncertain', 'reconciled_no_charge'}
_MAX_BYTES = 256 * 1024**2
_MAX_ROWS = 10000
_MAX_SECONDS = 2.0


def identity(value):
    if type(value) is not str or _ID.fullmatch(value) is None:
        raise ValueError('Choose an existing bounded provider operation identity.')
    return value


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Loading saved provider operation identities was cancelled.')


def _validate(value):
    if type(value) is not dict or set(value) != set(_FIELDS):
        raise ValueError('Invalid saved provider operation row.')
    identity(value['id'])
    identity(value['job'])
    if (type(value['request_hash']) is not str or _HASH.fullmatch(value['request_hash']) is None
            or type(value['estimate_micros']) is not int or not 0 <= value['estimate_micros'] <= 10**12
            or type(value['state']) is not str or value['state'] not in _STATES):
        raise ValueError('Invalid saved provider request, allowance or state.')
    output = value['output_sha256']
    if value['state'] == 'complete':
        if type(output) is not str or _HASH.fullmatch(output) is None:
            raise ValueError('A completed provider ledger row needs its saved response hash.')
    elif output is not None:
        raise ValueError('An unsettled provider ledger row cannot claim a completed response.')
    return value


def read_rows(root, *, selected=None, maximum=_MAX_ROWS, cancelled=lambda: False):
    if type(maximum) is not int or not 1 <= maximum <= _MAX_ROWS:
        raise ValueError('Provider operation discovery needs a finite positive row allowance.')
    if selected is not None:
        identity(selected)
    _check(cancelled)
    path = local_path(Path(root) / 'api-operations.sqlite', root=root)
    if not os.path.lexists(path):
        if selected is not None:
            raise ValueError('The selected provider operation has no saved ledger.')
        return ()
    before = regular(path)
    if before.st_size > _MAX_BYTES:
        raise ResourceStateError('The provider ledger exceeds the operation-view byte allowance.')
    deadline = time.monotonic() + _MAX_SECONDS
    aborted = [False]

    def progress():
        if cancelled() or time.monotonic() >= deadline:
            aborted[0] = True
            return 1
        return 0

    def authorize(action, first, second, database, trigger):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_TRANSACTION):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and (
                first == 'operation' and second in _FIELDS
                or first == 'sqlite_master' and second in ('name', 'type')):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    connection = None
    try:
        connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.1)
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4096)
        connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16384)
        connection.execute('PRAGMA query_only=ON')
        connection.execute('PRAGMA trusted_schema=OFF')
        connection.set_progress_handler(progress, 1000)
        connection.set_authorizer(authorize)
        connection.execute('BEGIN')
        kind = connection.execute("SELECT type FROM sqlite_master WHERE name='operation'").fetchall()
        if kind != [('table',)]:
            raise ValueError('The saved provider ledger has no current operation table.')
        columns = ','.join(_FIELDS)
        query = 'SELECT ' + columns + ' FROM operation'
        parameters = []
        if selected is not None:
            query += ' WHERE id=?'
            parameters.append(selected)
        query += ' LIMIT ?'
        parameters.append(maximum + 1)
        cursor = connection.execute(query, tuple(parameters))
        rows = []
        for raw in cursor:
            _check(cancelled)
            if time.monotonic() >= deadline:
                raise ResourceStateError('Provider operation discovery exceeded its bounded read time.')
            if len(rows) >= maximum:
                raise ResourceStateError('Provider operation inventory exceeds its bounded discovery limit.')
            rows.append(_validate(dict(zip(_FIELDS, raw))))
        connection.execute('ROLLBACK')
    except sqlite3.Error:
        _check(cancelled)
        if aborted[0]:
            raise ResourceStateError('Provider operation discovery exceeded its bounded read time.') from None
        raise ValueError('The saved provider ledger cannot be inspected in read-only mode.') from None
    finally:
        if connection is not None:
            connection.close()
    after = regular(local_path(path, root=root))
    if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
        raise ResourceStateError('The provider ledger changed identity during inspection.')
    _check(cancelled)
    if selected is not None and len(rows) != 1:
        raise ValueError('The selected provider operation is not in the saved ledger.')
    if len({row['id'] for row in rows}) != len(rows):
        raise ValueError('The saved provider operation identities are ambiguous.')
    return tuple(rows)


def view(row):
    from .facade import OperationView
    _validate(row)
    return OperationView('provider', row['id'], None, row['state'],
        1 if row['state'] == 'complete' else 0, 1,
        'Stored provider charge state; review or reconcile in API connections.', '', (),
        'api-operations.sqlite#operation/' + row['id'], unit='requests')


def record(row):
    from .records import AdapterSelection, ContentIdentity, OperationRecord
    _validate(row)
    snapshot = json.dumps(row, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')
    artifacts = (() if row['output_sha256'] is None else
                 (ContentIdentity('response-000001', row['output_sha256']),))
    return OperationRecord(kind='provider', id=row['id'], parent_job_id='provider-job:' + row['job'],
        workspace_id=None, project_id=None, state=row['state'], source_revision=None,
        input_selection_sha256=None, sources=(), source_identity_count=0, source_identities_omitted=0,
        adapter=AdapterSelection('carr-provider-gateway'), settings_sha256=None,
        budget=(('reserved_estimate_micros', row['estimate_micros']),), artifacts=artifacts,
        artifact_identity_count=len(artifacts), artifact_identities_omitted=0,
        checkpoint='api-operations.sqlite#operation/' + row['id'],
        checkpoint_sha256=sha256(snapshot).hexdigest(), supporting_checkpoints=(),
        supporting_checkpoint_count=0, supporting_checkpoints_omitted=0,
        created=None, updated=None, error_category='review_required' if row['state'] == 'uncertain' else None,
        unavailable_fields=('workspace_id', 'project_id', 'source_revision', 'source_identities',
            'model_id', 'model_sha256', 'runtime_sha256', 'settings_sha256',
            'approved_total_budget', 'created', 'updated') + (() if artifacts else ('artifact_identities',)),
        checkpoint_encoding='canonical_owner_row', request_sha256=row['request_hash'])
