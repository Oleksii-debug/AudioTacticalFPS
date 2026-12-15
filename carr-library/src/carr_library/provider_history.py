"""Durable provider provenance and retained results, separate from authority.

The existing budget ledger remains the only dispatch/reservation authority.
This journal records a non-secret review before dispatch and keeps verified
raw/decoded results in the library. A copied journal is inspectable but never
rebinds execution or billing reconciliation to a restored library.
"""
from __future__ import annotations

from contextlib import closing, contextmanager, nullcontext
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from .providers import BudgetLedger, JobApproval, ProviderError, ProviderProfile, _digest
from .backup_files import optional_present
from .research.export_file import _destination
from .security._files import (atomic_write, directory, file_info, json_bytes,
                              json_value, locked, read_bytes)

DIRECTORY = 'state/provider-jobs'
HISTORY = 'history.json'
SCHEMA = 'carr-provider-history/1'
MAX_HISTORY_BYTES = 8 * 1024 * 1024
MAX_OPERATIONS = 2000
MAX_RESULT_BYTES = 128 * 1024 * 1024
_ID = re.compile(r'[A-Za-z0-9_-]{1,100}')
_HASH = re.compile(r'[0-9a-f]{64}')
STATES = {'prepared', 'reserved', 'uncertain', 'cancelled_before_send',
          'complete', 'reconciled_no_charge'}


@dataclass(frozen=True)
class ProviderResponse:
    raw: bytes = field(repr=False)
    retention_warning: str | None = None
    recovery_path: str | None = None


def now():
    return datetime.now(timezone.utc).isoformat()


def identity(path, *, folder=False):
    info = directory(path).stat() if folder else file_info(path)
    return [info.st_dev, info.st_ino]


def _identifier(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ProviderError('Invalid provider operation identity.')
    return value


def result_names(operation):
    stem = 'response-' + sha256(_identifier(operation).encode('ascii')).hexdigest()
    return stem + '.raw', stem + '.result'


def profile_description(profile):
    """Never include a key, vault reference, or arbitrary request text."""
    if type(profile) is not ProviderProfile:
        raise ProviderError('Choose an exact provider profile.')
    return {key: getattr(profile, key) for key in
            ('id', 'name', 'provider', 'endpoint', 'model', 'local')} | {
                'fingerprint': profile.fingerprint}


def request_description(request):
    from .provider_ocr import OcrRequest
    from .provider_audio import ProviderAudioRequest
    if type(request) is ProviderAudioRequest:
        return {'capability': request.capability, 'size_bytes': sum(len(s.data) for s in request.samples),
                'data_sha256': _digest(request.inventory), 'rights_confirmed': request.rights_confirmed}
    if type(request) is OcrRequest:
        return {'capability': request.capability, 'size_bytes': request.size_bytes,
                'data_sha256': request.image_sha256, 'rights_confirmed': None}
    raw = request.text.encode('utf-8', errors='strict')
    return {'capability': request.capability, 'size_bytes': len(raw),
            'data_sha256': sha256(raw).hexdigest(), 'rights_confirmed': None}


def render_result(profile, request, raw):
    """Decode the gateway-validated response without another provider call."""
    if request.capability == 'llm':
        return json.loads(raw)['choices'][0]['message']['content'].encode('utf-8')
    if request.capability == 'ocr':
        from .provider_ocr import decode_ocr_response
        return decode_ocr_response(raw)['text'].encode('utf-8')
    if request.capability in ('transcription', 'voice_cloning'):
        from .provider_audio import decode_audio_response
        decode_audio_response(request, raw)
        return raw  # Preserve the qualified audio route's full JSON receipt.
    if request.capability == 'translation':
        from .providers import decode_translation_response
        return decode_translation_response(request, raw, profile=profile)['text'].encode('utf-8')
    return raw


def reported_usage(raw):
    """Only bounded numeric counters; these are not independently verified bills."""
    try:
        value = json.loads(raw)
        usage = value.get('usage') if type(value) is dict else None
        if type(usage) is not dict:
            return None
        result = {key: value for key, value in usage.items()
                  if key in {'prompt_tokens', 'completion_tokens', 'total_tokens',
                             'input_tokens', 'output_tokens', 'seconds'}
                  and type(value) in (int, float) and 0 <= value <= 10**12}
        return result or None
    except (ValueError, UnicodeError, RecursionError):
        return None


def validate_history(raw):
    """Pure bounded validation also used by full backup/restore."""
    try:
        value = json_value(raw, maximum=MAX_HISTORY_BYTES)
        if (type(value) is not dict or set(value) != {'schema', 'operations'}
                or value['schema'] != SCHEMA or type(value['operations']) is not list
                or len(value['operations']) > MAX_OPERATIONS):
            raise ValueError
        seen = set()
        for row in value['operations']:
            if (type(row) is not dict or set(row) != {'context', 'context_sha256',
                    'recorded_state', 'receipt', 'published', 'reconciled_at'}):
                raise ValueError
            c = row['context']
            if (type(c) is not dict or set(c) != {'operation', 'plan', 'created',
                    'root', 'root_identity', 'ledger_identity', 'profile', 'request',
                    'approval', 'request_hash', 'estimate_micros', 'output', 'output_parent_identity'}
                    or row['context_sha256'] != _digest(c)
                    or len(json_bytes(c)) > 16 * 1024):
                raise ValueError
            _identifier(c['operation'])
            if c['operation'] in seen:
                raise ValueError
            seen.add(c['operation'])
            if c['plan'] is not None:
                _identifier(c['plan'])
            for binding in (c['root_identity'], c['ledger_identity'], c['output_parent_identity']):
                if (type(binding) is not list or len(binding) != 2
                        or any(type(n) is not int or n < 0 for n in binding)):
                    raise ValueError
            if any(type(c[key]) is not str or not c[key] or len(c[key]) > 4096
                   or '\x00' in c[key] for key in ('root', 'output', 'created')):
                raise ValueError
            p, request = c['profile'], c['request']
            if (type(p) is not dict or set(p) != {'id', 'name', 'provider', 'endpoint',
                    'model', 'local', 'fingerprint'} or type(p['local']) is not bool
                    or any(type(p[key]) is not str or not p[key] or len(p[key]) > 2048
                           or '\x00' in p[key] for key in set(p) - {'local'})
                    or not _HASH.fullmatch(p['fingerprint'])
                    or type(request) is not dict or set(request) != {'capability',
                        'size_bytes', 'data_sha256', 'rights_confirmed'}
                    or request['capability'] not in {'llm', 'tts', 'music', 'sound_effects',
                        'transcription', 'ocr', 'voice_cloning', 'translation'}
                    or type(request['size_bytes']) is not int or not 0 <= request['size_bytes'] <= 25_000_000
                    or type(request['data_sha256']) is not str or not _HASH.fullmatch(request['data_sha256'])
                    or request['rights_confirmed'] not in (None, True)
                    or request['rights_confirmed'] is not None and type(request['rights_confirmed']) is not bool):
                raise ValueError
            a = dict(c['approval'])
            if type(a.get('request_hashes')) is not list:
                raise ValueError
            a['request_hashes'] = tuple(a['request_hashes'])
            approval = JobApproval(**a)
            if (approval.profile_fingerprint != p['fingerprint']
                    or c['request_hash'] not in approval.request_hashes
                    or type(c['estimate_micros']) is not int
                    or not 0 <= c['estimate_micros'] <= approval.budget_micros
                    or row['recorded_state'] not in STATES):
                raise ValueError
            receipt = row['receipt']
            if receipt is not None:
                if (type(receipt) is not dict or set(receipt) != {'raw_sha256', 'artifact_sha256',
                        'raw_size', 'artifact_size', 'reported_usage', 'billed_cost'}
                        or any(type(receipt[key]) is not str or not _HASH.fullmatch(receipt[key])
                               for key in ('raw_sha256', 'artifact_sha256'))
                        or any(type(receipt[key]) is not int or not 0 <= receipt[key] <= MAX_RESULT_BYTES
                               for key in ('raw_size', 'artifact_size'))
                        or not receipt['raw_size'] or receipt['billed_cost'] != 'unknown'
                        or receipt['reported_usage'] is not None and (
                            type(receipt['reported_usage']) is not dict
                            or len(receipt['reported_usage']) > 6
                            or reported_usage(json_bytes({'usage': receipt['reported_usage']})) != receipt['reported_usage'])):
                    raise ValueError
            for key in ('published', 'reconciled_at'):
                if row[key] is not None and (type(row[key]) is not str or not row[key]
                                           or len(row[key]) > 4096 or '\x00' in row[key]):
                    raise ValueError
        return value
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ProviderError('Provider history is invalid or exceeds its resource budget.') from None


def capture_ledger_states(root, *, cancelled=lambda: False):
    """Refresh passive history under the caller's jobs/history snapshot locks.

    A process can die after the durable reservation but before observe().
    Read one bounded, consistent snapshot of that original ledger without
    constructing BudgetLedger, creating a database, or restoring authority.
    Copied rows keep their historical states and bindings byte for byte.
    """
    import sqlite3

    root = directory(root)
    path = root / DIRECTORY / HISTORY
    if not optional_present(path):
        return
    original = read_bytes(path, MAX_HISTORY_BYTES)
    value = validate_history(original)
    root_identity = identity(root, folder=True)
    candidates = [row for row in value['operations']
                  if row['context']['root'] == str(root)
                  and row['context']['root_identity'] == root_identity]
    ledger = root / 'api-operations.sqlite'
    if not candidates or not optional_present(ledger):
        return
    ledger_identity = identity(ledger)
    candidates = [row for row in candidates
                  if row['context']['ledger_identity'] == ledger_identity]
    if not candidates:
        return
    changed = False
    connection = sqlite3.connect(ledger.as_uri() + '?mode=ro', uri=True, timeout=5)
    try:
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')
        for row in candidates:
            if cancelled():
                raise InterruptedError('Provider history backup cancelled.')
            context = row['context']
            current = connection.execute(
                'SELECT o.job,o.request_hash,o.estimate_micros,o.state,o.output_sha256,a.digest '
                'FROM operation o LEFT JOIN approval a ON a.id=o.job WHERE o.id=?',
                (context['operation'],)).fetchone()
            if current is None:
                continue
            job, request_hash, estimate, state, output_hash, approval_hash = current
            if ((job, request_hash, estimate, approval_hash) != (
                    context['approval']['job_id'], context['request_hash'],
                    context['estimate_micros'], _digest(context['approval']))
                    or state not in STATES - {'prepared'}
                    or row['receipt'] is not None and (
                        state != 'complete' or output_hash != row['receipt']['raw_sha256'])):
                raise ProviderError('Provider history differs from its original reviewed ledger operation.')
            changed |= row['recorded_state'] != state
            row['recorded_state'] = state
    finally:
        connection.close()
    if (identity(root, folder=True) != root_identity or identity(ledger) != ledger_identity
            or read_bytes(path, MAX_HISTORY_BYTES) != original):
        raise ProviderError('Provider history or its original ledger changed during backup.')
    if changed:
        raw = json_bytes(value)
        validate_history(raw)
        atomic_write(path, raw, prefix='.provider-history-')


class ProviderHistory:
    def __init__(self, root, *, ledger=None):
        self.root = directory(root)
        self.folder = self.root / DIRECTORY
        self.path = self.folder / HISTORY
        self.ledger_path = self.root / 'api-operations.sqlite'
        self.ledger = ledger
        if ledger is not None and Path(ledger.path).absolute() != self.ledger_path:
            raise ProviderError('Use this library\'s original provider ledger.')

    def _write_ledger(self, *, initialize=False):
        # Passive history never constructs or migrates a budget ledger. New
        # authority is created only while explicitly preparing a reviewed task.
        if self.ledger is None:
            self.ledger = BudgetLedger(self.ledger_path, initialize=initialize)
        if Path(self.ledger.path).absolute() != self.ledger_path:
            raise ProviderError('Use this library\'s original provider ledger.')
        return self.ledger

    def _value(self):
        if not optional_present(self.path):
            return {'schema': SCHEMA, 'operations': []}
        return validate_history(read_bytes(self.path, MAX_HISTORY_BYTES))

    def _write(self, value):
        raw = json_bytes(value)
        validate_history(raw)
        atomic_write(self.path, raw, prefix='.provider-history-')

    @contextmanager
    def execution_guard(self):
        with locked(directory(self.folder, create=True), '.jobs.lock'):
            yield

    def _binding(self, context):
        return (context['root'] == str(self.root)
                and context['root_identity'] == identity(self.root, folder=True)
                and optional_present(self.ledger_path)
                and context['ledger_identity'] == identity(self.ledger_path))

    def _operation(self, operation):
        if not optional_present(self.ledger_path):
            return None
        before = identity(self.ledger_path)
        with closing(sqlite3.connect(self.ledger_path.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            db.row_factory = sqlite3.Row
            row = db.execute('SELECT o.*,a.digest AS approval_digest FROM operation o '
                'LEFT JOIN approval a ON a.id=o.job WHERE o.id=?', (operation,)).fetchone()
        if identity(self.ledger_path) != before:
            raise ProviderError('The original provider ledger changed during history inspection.')
        return dict(row) if row is not None else None

    def prepare(self, profile, request, approval, operation, estimate, output, *, plan=None):
        if (type(approval) is not JobApproval or approval.profile_fingerprint != profile.fingerprint
                or request.fingerprint(profile) not in approval.request_hashes):
            raise ProviderError('History requires the exact reviewed profile and request.')
        requested = Path(output).absolute()
        checked, parent, _ = _destination(requested, self.root,
            reject_existing=FileExistsError('Choose a new provider result filename.'))
        self._write_ledger(initialize=True)
        context = {'operation': _identifier(operation), 'plan': plan, 'created': now(),
            'root': str(self.root), 'root_identity': identity(self.root, folder=True),
            'ledger_identity': identity(self.ledger_path), 'profile': profile_description(profile),
            'request': request_description(request), 'approval': asdict(approval),
            'request_hash': request.fingerprint(profile), 'estimate_micros': estimate,
            'output': str(checked), 'output_parent_identity': list(parent)}
        context = json.loads(json_bytes(context))
        with locked(directory(self.folder, create=True), '.history.lock'):
            value = self._value()
            previous = next((r for r in value['operations'] if r['context']['operation'] == operation), None)
            if previous is not None:
                context['created'] = previous['context']['created']
                if previous['context'] != context:
                    raise ProviderError('The saved provider review changed. Review a new task.')
                return previous['context_sha256']
            value['operations'].append({'context': context, 'context_sha256': _digest(context),
                'recorded_state': 'prepared', 'receipt': None, 'published': None, 'reconciled_at': None})
            self._write(value)
        return _digest(context)

    def _update(self, operation, callback):
        with locked(directory(self.folder, create=True), '.history.lock'):
            value = self._value()
            row = next((r for r in value['operations'] if r['context']['operation'] == operation), None)
            if row is None:
                raise ProviderError('The original provider review is missing.')
            if not self._binding(row['context']):
                raise ProviderError('This copied history is read-only. Original permissions were not restored.')
            callback(row)
            self._write(value)

    def observe(self, operation):
        current = self._operation(operation)
        if current is not None:
            self._update(operation, lambda row: row.update(recorded_state=current['state']))

    def retain_response(self, operation, profile, request, raw):
        current = self._operation(operation)
        digest = sha256(raw).hexdigest()
        if (current is None or current['state'] != 'complete'
                or current['request_hash'] != request.fingerprint(profile)
                or current['output_sha256'] != digest):
            raise ProviderError('The retained response does not match the completed provider ledger.')
        artifact = render_result(profile, request, raw)
        if len(raw) > MAX_RESULT_BYTES or len(artifact) > MAX_RESULT_BYTES:
            raise ProviderError('The completed provider result exceeds its retention budget. Do not repeat the request.')
        raw_name, result_name = result_names(operation)
        receipt = {'raw_sha256': digest, 'artifact_sha256': sha256(artifact).hexdigest(),
            'raw_size': len(raw), 'artifact_size': len(artifact),
            'reported_usage': reported_usage(raw), 'billed_cost': 'unknown'}
        def finish(row):
            if row['receipt'] is not None and row['receipt'] != receipt:
                raise ProviderError('The completed result receipt changed. No request was repeated.')
            for name, data in ((raw_name, raw), (result_name, artifact)):
                path = self.folder / name
                try:
                    existing = read_bytes(path, MAX_RESULT_BYTES)
                except FileNotFoundError:
                    atomic_write(path, data, prefix='.provider-result-')
                else:
                    if existing != data:
                        raise ProviderError('A retained provider result changed. No request was repeated.')
            row.update(recorded_state='complete', receipt=receipt)
        self._update(operation, finish)
        return artifact

    def perform(self, gateway, profile, request, *, approval, operation_id, estimated_micros,
                output, plan=None, cancelled=lambda: False, _guarded=False):
        if Path(gateway.ledger.path).absolute() != self.ledger_path:
            raise ProviderError('The provider gateway changed ledgers.')
        if self.ledger is None:
            self.ledger = gateway.ledger
        with nullcontext() if _guarded else self.execution_guard():
            self.prepare(profile, request, approval, operation_id, estimated_micros, output, plan=plan)
            context = next(row['context'] for row in self._value()['operations']
                           if row['context']['operation'] == operation_id)
            try:
                raw = gateway.perform(profile, request, approval=approval, operation_id=operation_id,
                                      estimated_micros=estimated_micros, cancelled=cancelled)
            except BaseException as exc:
                try:
                    self.observe(operation_id)
                except Exception:
                    exc.add_note('Provider history could not be updated; the durable budget ledger remains authoritative.')
                raise
            try:
                self.retain_response(operation_id, profile, request, raw)
            except Exception:
                # The caller still receives the validated response. Losing the
                # private journal must not discard a successful paid result
                # when the independently chosen output volume is writable.
                warning = ('The provider completed, but its private result history could not be saved. '
                           'Do not repeat the paid request.')
                recovery = None
                try:
                    recovery = self._recovery_copy(operation_id, raw, context)
                except Exception:
                    warning += ' The raw recovery copy could not be confirmed; preserve the returned result.'
                return ProviderResponse(raw, warning, recovery)
            return ProviderResponse(raw)

    def _recovery_copy(self, operation, raw, context):
        # Keep the predispatch output binding in memory: a failed private
        # volume must not prevent recovery to the still-available user volume.
        if context['operation'] != operation or context['root'] != str(self.root):
            raise ProviderError('The original provider output binding changed.')
        requested = Path(context['output'])
        _, parent, _ = _destination(requested, self.root)
        if list(parent) != context['output_parent_identity']:
            raise ProviderError('The approved provider output folder changed.')
        prefix = '.provider-recovery-' + sha256(operation.encode('ascii')).hexdigest()[:16] + '-'
        fd, path = tempfile.mkstemp(prefix=prefix, suffix='.response', dir=requested.parent)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if (identity(requested.parent, folder=True) != context['output_parent_identity']
                or sha256(read_bytes(path, MAX_RESULT_BYTES)).hexdigest() != sha256(raw).hexdigest()):
            raise ProviderError('The raw provider recovery copy could not be verified.')
        return path

    def artifact(self, operation):
        row = next((r for r in self._value()['operations'] if r['context']['operation'] == operation), None)
        if row is None or row['receipt'] is None:
            raise ProviderError('No verified retained output is available for this operation.')
        raw_name, result_name = result_names(operation)
        raw = read_bytes(self.folder / raw_name, MAX_RESULT_BYTES)
        artifact = read_bytes(self.folder / result_name, MAX_RESULT_BYTES)
        if (sha256(raw).hexdigest() != row['receipt']['raw_sha256']
                or sha256(artifact).hexdigest() != row['receipt']['artifact_sha256']
                or len(raw) != row['receipt']['raw_size'] or len(artifact) != row['receipt']['artifact_size']):
            raise ProviderError('Retained provider output no longer matches its saved receipt.')
        return artifact

    def mark_published(self, operation, output):
        self._update(operation, lambda row: row.update(published=str(Path(output).absolute())))

    def records(self):
        rows = self._value()['operations']
        for row in rows:
            bound = self._binding(row['context'])
            current = self._operation(row['context']['operation']) if bound else None
            if current is not None:
                context = row['context']
                bound = self._binding(context) and (
                    current['job'], current['request_hash'], current['estimate_micros'], current['approval_digest']) == (
                    context['approval']['job_id'], context['request_hash'],
                    context['estimate_micros'], _digest(context['approval']))
                if not bound:
                    current = None
            row['state'] = current['state'] if current is not None else row['recorded_state']
            row['original_ledger'] = bound
            row['can_reconcile'] = bool(bound and current and current['state'] in {'reserved', 'uncertain'})
        return rows

    def reconcile_no_charge(self, operation, *, confirmed=False, expected_context_sha256=None):
        if confirmed is not True:
            raise ProviderError('Confirm the provider account shows no charge before reconciling this operation.')
        def reconcile(row):
            if expected_context_sha256 != row['context_sha256']:
                raise ProviderError('The reviewed provider history changed. Inspect it again.')
            context = row['context']
            self._write_ledger().reconcile_no_charge(operation, confirmed=True,
                expected_binding=(context['approval']['job_id'], context['request_hash'],
                                  context['estimate_micros'], _digest(context['approval'])),
                expected_ledger_identity=tuple(context['ledger_identity']))
            row.update(recorded_state='reconciled_no_charge', reconciled_at=now())
        self._update(_identifier(operation), reconcile)

