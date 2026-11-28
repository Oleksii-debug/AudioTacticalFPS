"""One current ProviderGateway invocation owned by TranscriptionService.

The temporary request contains no credential. The current ProfileStore and
Windows vault supply the key only after exact audio/profile/approval checks.
The parent retains the existing native process family through actual cleanup.
"""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic

from .audio.jobs import checked_directory, publish_noreplace, verified_reader
from .providers import BudgetLedger, JobApproval, ProviderGateway, _unique_json
from .transcription_state import read_definition, regular
from . import transcription_remote as remote


def execute(message, *, request_path, gateway_factory=ProviderGateway):
    remote._fields(message, ('schema', 'library_root', 'library_identity',
        'namespace_identity', 'job_identity', 'job_id', 'definition_sha256',
        'attempt_sha256', 'approval', 'review_expires_at'), 'remote child request')
    if message['schema'] != 'carr-remote-transcription-call/1':
        raise ValueError('Unsupported remote transcription child protocol.')
    remote._id(message['job_id'])
    remote._hash(message['definition_sha256'])
    remote._hash(message['attempt_sha256'])
    remote.review_current(message['review_expires_at'])
    if type(message['library_root']) is not str or not Path(message['library_root']).is_absolute():
        raise ValueError('The remote child requires its exact absolute library directory.')
    root = checked_directory(Path(message['library_root']))
    namespace = checked_directory(root / 'transcription-jobs')
    job = checked_directory(namespace / message['job_id'])
    work = checked_directory(Path(request_path).parent)
    if (work.parent != job or not work.name.startswith('.remote-call-')
            or Path(request_path).name != 'request.json'):
        raise ValueError('The private request must belong to this exact retained job.')
    for name in ('library_identity', 'namespace_identity', 'job_identity'):
        identity = message[name]
        if type(identity) is not list or len(identity) != 2 or any(type(n) is not int or n < 0 for n in identity):
            raise ValueError('Invalid remote child directory identity.')
    work_identity = remote.directory_identity(work)
    started = monotonic()
    definition = read_definition(job)
    if definition['schema'] != remote.JOB_SCHEMA or remote.fingerprint(definition) != message['definition_sha256']:
        raise ValueError('The reviewed remote definition changed before execution.')
    profile, request = remote.definition_binding(definition)
    attempt = remote.validate_attempt(remote.read_record(job / 'remote-attempt.json', maximum=65536), definition)
    if (remote.fingerprint(attempt) != message['attempt_sha256']
            or attempt['review_expires_at'] != message['review_expires_at']):
        raise ValueError('The live request differs from its retained exact attempt.')
    approval_value = remote._fields(message['approval'], JobApproval.__dataclass_fields__, 'ephemeral approval')
    if type(approval_value['request_hashes']) is not list:
        raise ValueError('Invalid ephemeral approval request inventory.')
    approval = JobApproval(**{**approval_value, 'request_hashes': tuple(approval_value['request_hashes'])})
    if (remote.fingerprint(asdict(approval)) != attempt['approval_sha256']
            or approval.job_id != definition['id'] or approval.max_calls != 1
            or approval.request_hashes != (request.fingerprint(profile),)):
        raise ValueError('The ephemeral approval does not authorize this exact single request.')

    def scope():
        if (remote.directory_identity(root) != tuple(message['library_identity'])
                or remote.directory_identity(namespace) != tuple(message['namespace_identity'])
                or remote.directory_identity(job) != tuple(message['job_identity'])
                or remote.directory_identity(work) != work_identity):
            raise ValueError('The original remote transcription directory scope changed.')
        if monotonic() - started >= remote.MAX_CALL_SECONDS:
            raise InterruptedError('The remote transcription exceeded its finite child allowance.')
        current = remote.read_record(job / 'job.json', maximum=16 * 1024**2)
        if (remote.fingerprint(current) != message['definition_sha256']
                or remote.fingerprint(remote.read_record(job / 'remote-attempt.json', maximum=65536))
                    != message['attempt_sha256']
                or remote.current_profile(root, profile.id).fingerprint != profile.fingerprint):
            raise ValueError('The exact retained request or current provider profile changed.')
        stop = job / 'stop.flag'
        if os.path.lexists(stop):
            if regular(stop).st_size != 0:
                raise ValueError('The remote stop control is malformed.')
            raise InterruptedError('The remote transcription stop was requested.')
        return False

    scope()
    if os.path.lexists(job / 'remote-call'):
        raise FileExistsError('A retained response already exists; this request must not be repeated.')

    class ScopedLedger(BudgetLedger):
        def reserve(self, *args, **kwargs):
            scope()
            result = super().reserve(*args, **kwargs)
            scope()
            return result

        def finish(self, *args, **kwargs):
            scope()
            result = super().finish(*args, **kwargs)
            scope()
            return result

    ledger = ScopedLedger(root / 'api-operations.sqlite')
    gateway = gateway_factory(ledger)
    scope()
    raw = gateway.perform(profile, request, approval=approval, operation_id=attempt['operation_id'],
        estimated_micros=attempt['estimate_micros'], cancelled=scope,
        upload=remote.AudioUpload(job.joinpath(*Path(definition['inputs'][0]['path']).parts)),
        review_expires_at=message['review_expires_at'])
    # Retain returned paid data before any further cancellable verification.
    # If publication fails, the parent preserves this passive stage for review.
    stage = work / 'call-data'
    checked_directory(stage, create=True)
    remote.write_new(stage / 'response.json', raw)
    rows = ledger.report(definition['id'])
    if len(rows) != 1:
        raise ValueError('The current ledger did not record exactly one reviewed operation.')
    usage = dict(schema=remote.USAGE_SCHEMA, operation=rows[0], billing='actual provider charge unknown')
    remote.validate_usage(usage, attempt, sha256(raw).hexdigest())
    remote.write_new(stage / 'usage.json', remote.canonical(usage) + b'\n')
    scope()
    publish_noreplace(stage, job / 'remote-call', cancelled=scope)
    return dict(schema='carr-remote-transcription-return/1',
                operation_id=attempt['operation_id'], response_sha256=sha256(raw).hexdigest())


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 2:
        raise ValueError('The private remote worker requires an exact request path and digest.')
    path, expected = Path(arguments[0]), remote._hash(arguments[1])
    info = regular(path)
    if not 0 < info.st_size <= 131072:
        raise ValueError('The remote worker request exceeds its finite byte allowance.')
    with verified_reader(path) as stream:
        raw = stream.read(131073)
    regular(path)
    if len(raw) != info.st_size or sha256(raw).hexdigest() != expected:
        raise ValueError('The remote worker request changed before decoding.')
    message = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
        parse_constant=lambda token: (_ for _ in ()).throw(ValueError('Nonfinite request value.')))
    result = execute(message, request_path=path)
    print(json.dumps(result, ensure_ascii=True, sort_keys=True), flush=True)
    return 0


def cli():
    try:
        return main()
    except Exception as error:
        # Never retain a credential, request body, transcript or provider body in diagnostics.
        print('Remote transcription worker failed: ' + type(error).__name__, file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(cli())
