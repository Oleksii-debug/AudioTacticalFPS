"""Reviewed optional STT using the current gateway, ledger and file primitives.

Preparing retains selected bytes without sending them. A separate exact
JobApproval admits one request. Completed data is passive; an interrupted or
uncertain provider operation is never a reason to dispatch again automatically.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from .audio import jobs
from .audio.model_manifest import local_path
from .backup_files import optional_present
from .ingest.writer_guard import exclusive_writer
from .operations import ResourceBroker, ResourceRequest
from .provider_stt import (RETENTION, SpeechToTextRequest, canonical, read_audio,
                           require_profile, response, MAX_INPUT_BYTES, MAX_RESPONSE_BYTES)
from .providers import BudgetLedger, JobApproval, ProfileStore, ProviderError, ProviderGateway
from . import remote_transcription_state as state


def _now():
    return datetime.now(timezone.utc).isoformat()


def _identity(path):
    info = jobs.checked_directory(path).stat()
    return info.st_dev, info.st_ino


def _write_new(path, raw):
    with Path(path).open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


class PublishedRemoteResultError(OSError):
    """The result is visible; retain and verify it instead of sending again."""
    def __init__(self, path):
        self.path = Path(path)
        super().__init__('The transcript was published but durability needs review. '
                         'Keep the retained result; do not send the recording again.')


@dataclass(frozen=True)
class RemoteReview:
    job_id: str
    definition_sha256: str
    profile_id: str
    profile_name: str
    profile_fingerprint: str
    request_hash: str
    source_name: str
    audio_sha256: str
    audio_bytes: int
    language: str
    model: str
    endpoint: str
    title: str
    estimate_micros: int
    budget_micros: int
    currency: str
    mode: str

    def approval(self, *, confirmed=False):
        if confirmed is not True:
            raise PermissionError('Explicit confirmation of this recording, provider and cost is required.')
        return JobApproval(self.job_id, self.profile_fingerprint, (self.request_hash,),
                           self.budget_micros, 1, self.currency, self.mode, False)


class RemoteTranscriptionService:
    def __init__(self, root, *, profiles=None, gateway=None):
        self.library_root = jobs.checked_directory(local_path(root))
        self.root_identity = _identity(self.library_root)
        self.profiles = profiles or ProfileStore(self.library_root / 'api-connections.json')
        if Path(self.profiles.path).absolute() != self.library_root / 'api-connections.json':
            raise ValueError('Transcription profiles must belong to the selected library.')
        self.gateway = gateway

    def _current(self, cancelled=lambda: False):
        state.stopped(cancelled)
        if _identity(self.library_root) != self.root_identity:
            raise InterruptedError('The selected library changed; no transcription was authorized.')

    def _profile(self, identity, fingerprint):
        selected = next((p for p in self.profiles.profiles() if p.id == identity), None)
        if selected is None or selected.fingerprint != fingerprint:
            raise PermissionError('The reviewed provider changed or was removed. Prepare a new review.')
        require_profile(selected)
        return selected

    def _job(self, identity):
        if type(identity) is not str or not state._ID.fullmatch(identity):
            raise ValueError('Invalid remote transcription identity.')
        return jobs.checked_directory(self.library_root / state.DIRECTORY / identity)

    def _status(self, job, definition_sha, value, reason='none'):
        record = {'schema': state.STATE_SCHEMA, 'id': job.name, 'job_sha256': definition_sha,
                  'state': value, 'updated': _now(), 'reason': reason}
        state.validate_status(record, job.name, definition_sha)
        jobs.atomic_json(job / 'status.json', record, limit=state.MAX_METADATA)

    def _review(self, value, request, digest):
        profile = value['profile']
        return RemoteReview(value['id'], digest, profile['id'], profile['name'],
            value['profile_fingerprint'], sha256(canonical({'profile': value['profile_fingerprint'],
                'request': request.metadata()})).hexdigest(),
            Path(value['source_provenance']['path']).name, value['request']['audio']['sha256'],
            value['request']['audio']['size_bytes'], request.language, profile['model'],
            profile['endpoint'], value['title'], value['estimate_micros'], value['budget_micros'],
            value['currency'], value['mode'])

    def prepare(self, source, *, profile, language='auto', title='Remote transcription',
                estimate_micros, budget_micros, currency='USD', mode='LOCAL_ONLY',
                cancelled=lambda: False):
        self._current(cancelled)
        require_profile(profile)
        namespace = self.library_root / state.DIRECTORY
        stage = None
        with exclusive_writer(self.library_root, timeout=0), jobs.project_lock(namespace):
            self._profile(profile.id, profile.fingerprint)
            if len([p for p in state._children(namespace, state.MAX_JOBS + 1)
                    if state._ID.fullmatch(p.name)]) >= state.MAX_JOBS:
                raise ValueError('The library reached its remote transcription job allowance.')
            broker = ResourceBroker.for_app(self.library_root, cancelled=cancelled)
            allowance = ResourceRequest(cpu_slots=1, memory_bytes=128 * 1024**2,
                disk_path=namespace, disk_bytes=state.MAX_JOB_BYTES + MAX_INPUT_BYTES)
            with broker.reserve(allowance, operation_id='document:' + uuid4().hex,
                                cancelled=cancelled, timeout=60) as lease:
                def stopping():
                    self._current(cancelled)
                    lease.checkpoint()
                    return False
                stopping()
                original, audio, raw = read_audio(source, cancelled=stopping)
                request = SpeechToTextRequest(raw, audio['suffix'], language)
                identity = uuid4().hex
                value = {'schema': state.JOB_SCHEMA, 'id': identity, 'created': _now(),
                    'title': title, 'origin_root': str(self.library_root),
                    'profile': {name: getattr(profile, name) for name in
                                ('id', 'name', 'provider', 'endpoint', 'model')},
                    'profile_fingerprint': profile.fingerprint, 'request': request.metadata(),
                    'source_provenance': {'path': str(original), 'audio': audio},
                    'estimate_micros': estimate_micros, 'budget_micros': budget_micros,
                    'currency': currency, 'mode': mode}
                value['profile']['capabilities'] = list(profile.capabilities)
                state.validate_definition(value, identity)
                digest = sha256(canonical(value)).hexdigest()
                stage = Path(tempfile.mkdtemp(prefix='.stt-job-', dir=namespace))
                stage_identity = _identity(stage)
                job = jobs.checked_directory(stage / identity, create=True)
                try:
                    _write_new(job / ('source' + audio['suffix']), raw)
                    jobs.atomic_json(job / 'job.json', value, limit=state.MAX_METADATA, create_only=True)
                    self._status(job, digest, 'prepared')
                    def admit():
                        stopping()
                        if _identity(stage) != stage_identity:
                            raise ValueError('The owned transcript stage changed.')
                        saved, retained, checksum = state.read_definition(job, cancelled=stopping)
                        if checksum != digest or saved != value or retained.metadata() != request.metadata():
                            raise ValueError('The retained transcription review changed before publication.')
                        self._profile(profile.id, profile.fingerprint)
                        return stopping()
                    admit()
                    jobs.publish_noreplace(job, namespace / identity, cancelled=admit)
                    return self._review(value, request, digest)
                finally:
                    if stage is not None and optional_present(stage) and _identity(stage) == stage_identity:
                        shutil.rmtree(stage)

    def review(self, identity, *, cancelled=lambda: False):
        self._current(cancelled)
        value, request, digest = state.read_definition(self._job(identity), cancelled=cancelled)
        return self._review(value, request, digest)

    def jobs(self, *, cancelled=lambda: False):
        self._current(cancelled)
        namespace = self.library_root / state.DIRECTORY
        if not optional_present(namespace):
            return ()
        result = []
        for path in state._children(namespace, state.MAX_JOBS + 1):
            self._current(cancelled)
            if not state._ID.fullmatch(path.name):
                continue
            value = jobs.decode_json_bytes(state.read_bytes(path / 'job.json', state.MAX_METADATA, cancelled=cancelled))
            state.validate_definition(value, path.name)
            digest = sha256(canonical(value)).hexdigest()
            status = jobs.decode_json_bytes(state.read_bytes(path / 'status.json', state.MAX_METADATA, cancelled=cancelled))
            state.validate_status(status, path.name, digest)
            result.append({'id': path.name, 'title': value['title'], 'state': status['state'],
                           'created': value['created'], 'historical': value['origin_root'] != str(self.library_root)})
        return tuple(sorted(result, key=lambda row: (row['created'], row['id']), reverse=True))

    def _gateway(self):
        if self.gateway is None:
            self.gateway = ProviderGateway(BudgetLedger(self.library_root / 'api-operations.sqlite'),
                                           vault=self.profiles.vault)
        if Path(self.gateway.ledger.path).absolute() != self.library_root / 'api-operations.sqlite':
            raise ValueError('Remote transcription requires this library\'s durable provider ledger.')
        return self.gateway

    def run(self, review, *, approval, task_policy=None, preference_store=None,
            cancelled=lambda: False):
        if type(review) is not RemoteReview or type(approval) is not JobApproval:
            raise PermissionError('An exact reviewed recording and explicit approval are required.')
        self._current(cancelled)
        namespace, job = self.library_root / state.DIRECTORY, self._job(review.job_id)
        # Match the canonical snapshot order. Keep profile removal/replacement
        # outside this admitted operation through the same application writer.
        with exclusive_writer(self.library_root, timeout=0), jobs.project_lock(namespace), jobs.project_lock(job):
            value, request, digest = state.read_definition(job, cancelled=cancelled)
            if value['origin_root'] != str(self.library_root):
                raise PermissionError('A moved or restored recording needs a new review and job before any remote send.')
            if self._review(value, request, digest) != review or approval != review.approval(confirmed=True):
                raise PermissionError('The reviewed recording, settings or budget changed before dispatch.')
            profile = self._profile(review.profile_id, review.profile_fingerprint)
            if (task_policy is None) != (preference_store is None):
                raise PermissionError('A selected task policy requires its current preference store.')
            if task_policy is not None:
                task_policy.check(preference_store, profile)
                if task_policy.mode != review.mode:
                    raise PermissionError('The reviewed network mode changed before dispatch.')
            if approval.mode == 'LOCAL_ONLY':
                raise PermissionError('LOCAL ONLY blocks remote transcription. No recording was sent.')
            if optional_present(job / 'result'):
                return self.completed(review.job_id, cancelled=cancelled)
            saved_status = jobs.decode_json_bytes(state.read_bytes(job / 'status.json', state.MAX_METADATA,
                                                                   cancelled=cancelled))
            state.validate_status(saved_status, review.job_id, digest)
            if (saved_status['state'] != 'prepared'
                    and not (saved_status['state'] == 'attention'
                             and saved_status['reason'] == 'stopped_before_send')):
                raise PermissionError('This job already began dispatch. Retain it and reconcile its result; '
                                      'a missing ledger must not authorize another send.')
            gateway = self._gateway()
            prior = gateway.ledger.report(review.job_id)
            if any(row['state'] != 'cancelled_before_send' for row in prior):
                raise PermissionError('The request is already recorded; reconcile its result and billing before preparing another send.')
            broker = ResourceBroker.for_app(self.library_root, cancelled=cancelled)
            allowance = ResourceRequest(cpu_slots=1, memory_bytes=128 * 1024**2,
                disk_path=job, disk_bytes=32 * 1024**2)
            with broker.reserve(allowance, operation_id='document:' + uuid4().hex,
                                cancelled=cancelled, timeout=60) as lease:
                def stopping():
                    self._current(cancelled)
                    lease.checkpoint()
                    return False
                stopping()
                if task_policy is not None:
                    task_policy.check(preference_store, profile)
                self._profile(review.profile_id, review.profile_fingerprint)
                self._status(job, digest, 'dispatching')
                stage = None
                published = False
                try:
                    raw = gateway.perform(profile, request, approval=approval,
                        operation_id=review.job_id, estimated_micros=review.estimate_micros,
                        cancelled=stopping)
                    # Preserve a received accepted response even when Stop was
                    # requested after transmission. Publication adds no call.
                    transcript = response(raw)
                    stage = Path(tempfile.mkdtemp(prefix='.stt-result-', dir=job))
                    stage_identity = _identity(stage)
                    encoded, text = canonical(transcript) + b'\n', transcript['text'].encode('utf-8')
                    _write_new(stage / 'provider-response.json', raw)
                    _write_new(stage / 'transcript.json', encoded)
                    _write_new(stage / 'transcript.txt', text)
                    payload = {'job_sha256': digest, 'profile_fingerprint': review.profile_fingerprint,
                        'request_sha256': review.request_hash, 'raw_response_sha256': sha256(raw).hexdigest(),
                        'transcript_sha256': sha256(encoded).hexdigest(), 'text_sha256': sha256(text).hexdigest(),
                        'input': value['request']['audio'], 'estimated_micros': review.estimate_micros,
                        'currency': review.currency, 'provider_charge': 'unknown; estimate is not an actual bill',
                        'completed': _now()}
                    receipt = {'schema': state.RECEIPT_SCHEMA, 'payload': payload,
                               'sha256': sha256(canonical(payload)).hexdigest()}
                    jobs.atomic_json(stage / 'receipt.json', receipt, limit=state.MAX_METADATA, create_only=True)
                    expected = {'provider-response.json': sha256(raw).hexdigest(),
                                'transcript.json': sha256(encoded).hexdigest(),
                                'transcript.txt': sha256(text).hexdigest()}
                    receipt_raw = state.read_bytes(stage / 'receipt.json', state.MAX_METADATA)
                    if jobs.decode_json_bytes(receipt_raw) != receipt:
                        raise ValueError('The receipt changed before transcript publication.')
                    expected['receipt.json'] = sha256(receipt_raw).hexdigest()
                    def admit_result():
                        self._current()
                        saved, retained, checksum = state.read_definition(job)
                        if saved != value or checksum != digest or retained.metadata() != request.metadata():
                            raise ValueError('The retained transcription definition changed before result publication.')
                        if _identity(stage) != stage_identity or {p.name for p in stage.iterdir()} != set(state.RESULT_FILES):
                            raise ValueError('The received transcription stage changed before publication.')
                        for name, checksum in expected.items():
                            if sha256(state.read_bytes(stage / name,
                                    state.state_limit(f'{state.DIRECTORY}/{review.job_id}/result/{name}'))).hexdigest() != checksum:
                                raise ValueError('The received transcription changed before publication.')
                        return False
                    try:
                        jobs.publish_noreplace(stage, job / 'result', cancelled=admit_result)
                    except BaseException as error:
                        if not optional_present(stage) and optional_present(job / 'result') and _identity(job / 'result') == stage_identity:
                            published = True
                            raise PublishedRemoteResultError(job / 'result') from error
                        raise
                    published = True
                    self._status(job, digest, 'complete', 'retained_result')
                    return self.completed(review.job_id)
                except BaseException:
                    try:
                        rows = gateway.ledger.report(review.job_id)
                    except Exception:
                        rows = [{'state': 'uncertain'}]
                    reason = ('retained_result' if published else 'stopped_before_send'
                              if rows and all(row['state'] == 'cancelled_before_send' for row in rows)
                              else 'uncertain_charge' if rows else 'none')
                    try:
                        self._status(job, digest, 'attention', reason)
                    except (OSError, ValueError, RuntimeError):
                        pass
                    raise
                finally:
                    if stage is not None and optional_present(stage) and _identity(stage) == stage_identity:
                        shutil.rmtree(stage)

    def completed(self, identity, *, cancelled=lambda: False):
        self._current(cancelled)
        return state.verify_result(self._job(identity), cancelled=cancelled)

    def export(self, identity, destination, *, cancelled=lambda: False):
        self._current(cancelled)
        destination = local_path(destination, must_exist=False)
        parent = jobs.checked_directory(destination.parent)
        if (destination.is_relative_to(self.library_root) or self.library_root.is_relative_to(destination)
                or optional_present(destination)):
            raise ValueError('Choose a new export directory outside the private library.')
        parent_identity = _identity(parent)
        job = self._job(identity)
        with jobs.project_lock(self.library_root / state.DIRECTORY), jobs.project_lock(job):
            result = self.completed(identity, cancelled=cancelled)
            source = Path(result['result_root'])
            stage = Path(tempfile.mkdtemp(prefix='.remote-transcript-export-', dir=parent))
            stage_identity = _identity(stage)
            try:
                expected = {}
                for name in state.RESULT_FILES:
                    self._current(cancelled)
                    raw = state.read_bytes(source / name,
                        state.state_limit(f'{state.DIRECTORY}/{identity}/result/{name}'), cancelled=cancelled)
                    _write_new(stage / name, raw)
                    expected[name] = sha256(raw).hexdigest()
                def admit():
                    self._current(cancelled)
                    if _identity(parent) != parent_identity or _identity(stage) != stage_identity:
                        raise ValueError('The selected transcript export destination changed.')
                    if {p.name for p in stage.iterdir()} != set(state.RESULT_FILES):
                        raise ValueError('The staged transcript export inventory changed.')
                    self.completed(identity, cancelled=cancelled)
                    for name, checksum in expected.items():
                        if sha256(state.read_bytes(stage / name,
                                state.state_limit(f'{state.DIRECTORY}/{identity}/result/{name}'), cancelled=cancelled)).hexdigest() != checksum:
                            raise ValueError('A staged transcript export changed.')
                    return False
                admit()
                try:
                    jobs.publish_noreplace(stage, destination, cancelled=admit)
                except BaseException as error:
                    if not optional_present(stage) and optional_present(destination) and _identity(destination) == stage_identity:
                        raise PublishedRemoteResultError(destination) from error
                    raise
                return {'status': 'complete', 'destination': str(destination), 'job_id': identity,
                        'receipt_sha256': result['receipt']['sha256'], 'files': len(expected)}
            finally:
                if optional_present(stage) and _identity(stage) == stage_identity:
                    shutil.rmtree(stage)
