"""Finite, explicitly reviewed local/remote provider plans.

Every input is known before approval. Steps are independent: model output is
never appended to a later request. Each step uses the existing gateway and its
own bounded ledger approval; the outer plan binds their order, total budget,
profiles, request bytes and destinations. Restart never repeats a sent request.
"""
from __future__ import annotations

from base64 import b64decode, b64encode
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
from uuid import uuid4

from .providers import (BudgetLedger, JobApproval, ProfileStore, ProviderError,
                        ProviderGateway, ProviderProfile, ProviderRequest, _digest)
from .provider_history import (DIRECTORY, MAX_RESULT_BYTES, ProviderHistory, identity,
                               now, profile_description, result_names, render_result)
from .security._files import atomic_write, directory, json_bytes, json_value, read_bytes
from .research.export_file import _destination, _filename
from .audio.jobs import publish_noreplace

SCHEMA = 'carr-provider-job/1'
STATE_SCHEMA = 'carr-provider-job-state/1'
MAX_STEPS = 16
MAX_INPUT_BYTES = 25_000_000
MAX_PLAN_BYTES = 36 * 1024 * 1024
MAX_STATE_BYTES = 64 * 1024
MAX_JOBS = 100
MODES = ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')
MISSING_PROGRESS = ('This plan has no progress record. Its reviewed inputs are retained, but its permission is inactive. '
                    'Inspect provider history; do not repeat an uncertain request.')
_JOB = re.compile(r'[0-9a-f]{32}')
_HASH = re.compile(r'[0-9a-f]{64}')


def _job_id(value):
    if type(value) is not str or not _JOB.fullmatch(value):
        raise ProviderError('Invalid saved provider plan.')
    return value


def pack_request(request):
    from .provider_media import OcrRequest
    from .provider_audio import ProviderAudioRequest
    encode = lambda raw: b64encode(raw).decode('ascii')
    if type(request) is ProviderRequest:
        return {'kind': 'prompt', 'value': asdict(request)}
    if type(request) is OcrRequest:
        return {'kind': 'ocr', 'value': {'filename': request.filename, 'media_type': request.media_type,
                                        'data': encode(request.data), 'detail': request.detail}}
    if type(request) is ProviderAudioRequest:
        return {'kind': 'audio', 'value': {'capability': request.capability, 'name': request.name,
            'language': request.language, 'rights_confirmed': request.rights_confirmed,
            'samples': [{'name': s.name, 'data': encode(s.data)} for s in request.samples]}}
    raise ProviderError('This plan supports reviewed text, audio and image tasks. Use the existing translator for translation jobs.')


def unpack_request(value):
    from .provider_media import OcrRequest
    from .provider_audio import AudioSample, ProviderAudioRequest
    try:
        if type(value) is not dict or set(value) != {'kind', 'value'} or type(value['value']) is not dict:
            raise ValueError
        data, kind = value['value'], value['kind']
        def exact(keys):
            if set(data) != set(keys):
                raise ValueError
        def decode(raw):
            if type(raw) is not str or len(raw) > (MAX_INPUT_BYTES + 2) // 3 * 4:
                raise ValueError
            return b64decode(raw, validate=True)
        if kind == 'prompt':
            exact(('capability', 'text', 'voice', 'duration_seconds'))
            return ProviderRequest(**data)
        if kind == 'ocr':
            exact(('filename', 'media_type', 'data', 'detail'))
            return OcrRequest(data['filename'], data['media_type'], decode(data['data']), data['detail'])
        if kind == 'audio':
            exact(('capability', 'name', 'language', 'rights_confirmed', 'samples'))
            if type(data['samples']) is not list or not 1 <= len(data['samples']) <= 5:
                raise ValueError
            samples = []
            for sample in data['samples']:
                if type(sample) is not dict or set(sample) != {'name', 'data'}:
                    raise ValueError
                samples.append(AudioSample(sample['name'], decode(sample['data'])))
            return ProviderAudioRequest(data['capability'], tuple(samples), data['rights_confirmed'],
                                        data['name'], data['language'])
        raise ValueError
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ProviderError('The saved typed provider input is invalid. No request was sent.') from None


def input_size(request):
    from .provider_audio import ProviderAudioRequest
    if type(request) is ProviderRequest:
        return len(request.text.encode('utf-8'))
    if type(request) is ProviderAudioRequest:
        return sum(len(s.data) for s in request.samples)
    return request.size_bytes


def _mode(mode, local):
    if (mode not in MODES or mode == 'LOCAL_ONLY' and not all(local)
            or mode == 'APPROVED_REMOTE' and any(local)
            or mode == 'HYBRID' and (not any(local) or all(local))):
        raise ProviderError('LOCAL ONLY needs local steps; APPROVED REMOTE needs remote steps; HYBRID needs both.')


def validate_plan(raw, *, expected_id=None):
    try:
        plan = json_value(raw, maximum=MAX_PLAN_BYTES)
        if (type(plan) is not dict or set(plan) != {'schema', 'id', 'created', 'root',
                'root_identity', 'ledger_identity', 'mode', 'budget_micros', 'steps'}
                or plan['schema'] != SCHEMA or type(plan['steps']) is not list
                or not 1 <= len(plan['steps']) <= MAX_STEPS):
            raise ValueError
        _job_id(plan['id'])
        if expected_id is not None and plan['id'] != expected_id:
            raise ValueError
        for key in ('root_identity', 'ledger_identity'):
            if (type(plan[key]) is not list or len(plan[key]) != 2
                    or any(type(n) is not int or n < 0 for n in plan[key])):
                raise ValueError
        if any(type(plan[k]) is not str or not plan[k] or '\x00' in plan[k]
               or len(plan[k]) > 4096 for k in ('root', 'created')):
            raise ValueError
        total, size, outputs, local = 0, 0, set(), []
        for index, step in enumerate(plan['steps']):
            if (type(step) is not dict or set(step) != {'profile', 'request', 'request_hash',
                    'output', 'parent_identity', 'estimate_micros', 'approval', 'operation'}):
                raise ValueError
            p = step['profile']
            if (type(p) is not dict or set(p) != {'id', 'name', 'provider', 'endpoint', 'model',
                    'local', 'fingerprint'} or type(p['local']) is not bool
                    or any(type(p[k]) is not str or not p[k] or len(p[k]) > 2048
                           or '\x00' in p[k] for k in set(p) - {'local'})
                    or not _HASH.fullmatch(p['fingerprint'])
                    or type(step['estimate_micros']) is not int
                    or not 0 <= step['estimate_micros'] <= 10**12
                    or p['local'] and step['estimate_micros'] != 0
                    or type(step['output']) is not str or not step['output']
                    or len(step['output']) > 4096 or '\x00' in step['output']
                    or type(step['parent_identity']) is not list or len(step['parent_identity']) != 2
                    or any(type(n) is not int or n < 0 for n in step['parent_identity'])):
                raise ValueError
            if step['output'].casefold() in outputs:
                raise ValueError
            outputs.add(step['output'].casefold())
            request = unpack_request(step['request'])
            if request.fingerprint(SimpleNamespace(fingerprint=p['fingerprint'])) != step['request_hash']:
                raise ValueError
            expected = asdict(JobApproval(plan['id'] + '_' + str(index), p['fingerprint'],
                (step['request_hash'],), step['estimate_micros'], 1, mode=plan['mode'], allow_loopback=p['local']))
            if json_bytes(expected) != json_bytes(step['approval']) or step['operation'] != expected['job_id']:
                raise ValueError
            local.append(p['local'])
            total += step['estimate_micros']
            size += input_size(request)
        _mode(plan['mode'], local)
        if (type(plan['budget_micros']) is not int or plan['budget_micros'] != total
                or total > 10**12 or size > MAX_INPUT_BYTES):
            raise ValueError
        return plan
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ProviderError('The reviewed provider plan is invalid or exceeds its resource budget.') from None


def validate_state(raw, plan):
    try:
        state = json_value(raw, maximum=MAX_STATE_BYTES)
        if (type(state) is not dict or set(state) != {'schema', 'plan_sha256', 'approved_at',
                'status', 'completed', 'active_index'} or state['schema'] != STATE_SCHEMA
                or state['plan_sha256'] != _digest(plan)
                or type(state['approved_at']) is not str or not state['approved_at']
                or len(state['approved_at']) > 100
                or state['status'] not in {'queued', 'running', 'paused', 'attention', 'complete'}
                or type(state['completed']) is not list or len(state['completed']) > len(plan['steps'])
                or state['active_index'] is not None and (type(state['active_index']) is not int
                    or state['active_index'] != len(state['completed'])
                    or state['active_index'] >= len(plan['steps']))):
            raise ValueError
        for index, row in enumerate(state['completed']):
            if (type(row) is not dict or set(row) != {'operation', 'raw_sha256', 'artifact_sha256'}
                    or row['operation'] != plan['steps'][index]['operation']
                    or any(type(row[k]) is not str or not _HASH.fullmatch(row[k])
                           for k in ('raw_sha256', 'artifact_sha256'))):
                raise ValueError
        if state['status'] == 'complete' and (len(state['completed']) != len(plan['steps'])
                                               or state['active_index'] is not None):
            raise ValueError
        return state
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ProviderError('The saved provider plan progress is invalid. No request was repeated.') from None


@dataclass(frozen=True)
class ProviderStep:
    profile: ProviderProfile
    request: object
    output: Path
    estimate_micros: int


@dataclass(frozen=True)
class ProviderReview:
    data: bytes

    @property
    def fingerprint(self):
        return _digest(validate_plan(self.data))


def publish_artifact(root, output, data, *, parent_identity=None):
    """Publish an already retained result; failure never warrants another call."""
    requested = Path(output).absolute()
    _filename(requested.name)
    target, parent, _ = _destination(requested, root,
        reject_existing=FileExistsError('Choose a new result filename.'))
    if parent_identity is not None and list(parent) != parent_identity:
        raise ProviderError('The approved output folder changed. Export the retained result to a newly reviewed folder.')
    fd, temporary = tempfile.mkstemp(prefix='.provider-export-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        checked, current_parent, _ = _destination(requested, root,
            reject_existing=FileExistsError('The chosen result filename was created while the task ran.'))
        if (checked, current_parent) != (target, parent):
            raise ProviderError('The result folder changed. The retained library copy remains available.')
        publish_noreplace(temporary, target)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return str(target)


class ProviderJobs:
    def __init__(self, root, *, store=None, gateway=None):
        self.root = directory(root)
        self.folder = self.root / DIRECTORY
        self.store = store or ProfileStore(self.root / 'api-connections.json')
        if Path(self.store.path).absolute() != self.root / 'api-connections.json':
            raise ProviderError('Use this library\'s connection profiles.')
        self.gateway = gateway or ProviderGateway(BudgetLedger(self.root / 'api-operations.sqlite'),
                                                  vault=self.store.vault)
        self.history = ProviderHistory(self.root, ledger=self.gateway.ledger)

    def _current(self, description, capability):
        profile = next((p for p in self.store.profiles() if p.id == description['id']), None)
        if (profile is None or profile_description(profile) != description
                or capability not in profile.capabilities or not profile.local and not profile.credential_ref):
            raise ProviderError('A reviewed account changed or was disconnected. Review a new plan; no fallback was selected.')
        return profile

    def review(self, steps, *, mode='LOCAL_ONLY'):
        if type(steps) is not tuple or not 1 <= len(steps) <= MAX_STEPS:
            raise ProviderError('Choose 1 to 16 exact provider steps before reviewing a plan.')
        plan = {'schema': SCHEMA, 'id': uuid4().hex, 'created': now(), 'root': str(self.root),
            'root_identity': identity(self.root, folder=True), 'ledger_identity': identity(self.gateway.ledger.path),
            'mode': mode, 'budget_micros': 0, 'steps': []}
        for index, step in enumerate(steps):
            if type(step) is not ProviderStep:
                raise ProviderError('Choose an exact provider step.')
            profile = self._current(profile_description(step.profile), step.request.capability)
            packed = pack_request(step.request)
            requested = Path(step.output).absolute()
            _filename(requested.name)
            output, parent, _ = _destination(requested, self.root,
                reject_existing=FileExistsError('Each step needs a new result filename.'))
            digest = step.request.fingerprint(profile)
            approval = JobApproval(plan['id'] + '_' + str(index), profile.fingerprint, (digest,),
                step.estimate_micros, 1, mode=mode, allow_loopback=profile.local)
            plan['steps'].append({'profile': profile_description(profile), 'request': packed,
                'request_hash': digest, 'output': str(output), 'parent_identity': list(parent),
                'estimate_micros': step.estimate_micros, 'approval': asdict(approval),
                'operation': approval.job_id})
            plan['budget_micros'] += step.estimate_micros
        raw = json_bytes(plan)
        validate_plan(raw)
        return ProviderReview(raw)

    def _binding(self, plan):
        if (plan['root'] != str(self.root) or plan['root_identity'] != identity(self.root, folder=True)
                or plan['ledger_identity'] != identity(self.gateway.ledger.path)):
            raise ProviderError('This plan was moved or restored. Its saved outputs are available, but its permission is inactive.')

    def _state_path(self, job):
        return self.folder / (_job_id(job) + '.state.json')

    def _save_state(self, plan, state):
        raw = json_bytes(state)
        validate_state(raw, plan)
        atomic_write(self._state_path(plan['id']), raw, prefix='.provider-progress-')

    def submit(self, review, *, approved=False):
        if approved is not True or type(review) is not ProviderReview:
            raise ProviderError('Review and approve the complete provider plan before saving permission.')
        plan = validate_plan(review.data)
        with self.history.execution_guard():
            self._binding(plan)
            if len(list(self.folder.glob('*.plan.json'))) >= MAX_JOBS:
                raise ProviderError('The saved provider-plan limit has been reached.')
            for step in plan['steps']:
                request = unpack_request(step['request'])
                self._current(step['profile'], request.capability)
                _, parent, _ = _destination(Path(step['output']), self.root,
                    reject_existing=FileExistsError('A reviewed result filename already exists. Review the plan again.'))
                if list(parent) != step['parent_identity']:
                    raise ProviderError('A reviewed output folder changed. Review the plan again.')
            path = self.folder / (plan['id'] + '.plan.json')
            if path.exists() or self._state_path(plan['id']).exists():
                raise ProviderError('This provider plan was already saved. Open its existing progress.')
            atomic_write(path, json_bytes(plan), prefix='.provider-plan-')
            self._save_state(plan, {'schema': STATE_SCHEMA, 'plan_sha256': _digest(plan),
                'approved_at': now(), 'status': 'queued', 'completed': [], 'active_index': None})
        return plan['id']

    def load(self, job, *, allow_missing_state=False):
        plan = validate_plan(read_bytes(self.folder / (_job_id(job) + '.plan.json'), MAX_PLAN_BYTES),
                             expected_id=job)
        try:
            raw = read_bytes(self._state_path(job), MAX_STATE_BYTES)
        except FileNotFoundError:
            # A preparation crash may publish a plan before its first state.
            # Missing progress cannot prove that no call ever happened. Keep
            # the review visible, without manufacturing progress or authority.
            if not allow_missing_state:
                raise ProviderError(MISSING_PROGRESS) from None
            return plan, None
        state = validate_state(raw, plan)
        return plan, state

    def summaries(self):
        if not self.folder.exists():
            return []
        paths = sorted(self.folder.glob('*.plan.json'))
        if len(paths) > MAX_JOBS:
            raise ProviderError('Too many saved provider plans.')
        rows = []
        for path in paths:
            plan, state = self.load(path.name.removesuffix('.plan.json'), allow_missing_state=True)
            rows.append(self._summary(plan, state))
        return rows

    def _summary(self, plan, state):
        if state is None:
            return {'id': plan['id'], 'mode': plan['mode'], 'created': plan['created'],
                'status': 'attention', 'completed': None, 'total': len(plan['steps']),
                'estimate_micros': plan['budget_micros'], 'plan_sha256': _digest(plan),
                'outputs': [], 'billed_cost': 'unknown', 'state_available': False,
                'inactive_reason': MISSING_PROGRESS}
        return {'id': plan['id'], 'mode': plan['mode'], 'created': plan['created'],
            'status': state['status'], 'completed': len(state['completed']), 'total': len(plan['steps']),
            'estimate_micros': plan['budget_micros'], 'plan_sha256': _digest(plan),
            'outputs': [s['output'] for s in plan['steps'][:len(state['completed'])]], 'billed_cost': 'unknown'}

    def _operation(self, step):
        row = self.history._operation(step['operation'])
        if row is not None and (row['job'] != step['approval']['job_id']
                or row['request_hash'] != step['request_hash'] or row['estimate_micros'] != step['estimate_micros']):
            raise ProviderError('The saved plan disagrees with the original budget ledger. No request was repeated.')
        return row

    def run(self, job, *, approved=False, expected_plan_sha256=None, cancelled=lambda: False,
            progress=lambda *args: None):
        if approved is not True:
            raise ProviderError('Inspect this plan and explicitly choose to run its remaining steps.')
        with self.history.execution_guard():
            plan, state = self.load(job)
            if expected_plan_sha256 != _digest(plan):
                raise ProviderError('The reviewed provider plan changed. Inspect it again.')
            self._binding(plan)
            for index, receipt in enumerate(state['completed']):
                row = self._operation(plan['steps'][index])
                artifact = self.history.artifact(receipt['operation'])
                if (row is None or row['state'] != 'complete' or row['output_sha256'] != receipt['raw_sha256']
                        or sha256(artifact).hexdigest() != receipt['artifact_sha256']):
                    raise ProviderError('A completed provider result is missing or changed. It was not repeated.')
            if state['status'] == 'complete':
                return self._summary(plan, state)
            try:
                for index in range(len(state['completed']), len(plan['steps'])):
                    if cancelled():
                        state.update(status='paused', active_index=None)
                        self._save_state(plan, state)
                        return self._summary(plan, state)
                    step = plan['steps'][index]
                    request = unpack_request(step['request'])
                    profile = self._current(step['profile'], request.capability)
                    current = self._operation(step)
                    if current is not None and current['state'] not in {'complete', 'cancelled_before_send'}:
                        raise ProviderError('A previous step has an unresolved or reconciled request. Review its history; no request was repeated.')
                    state.update(status='running', active_index=index)
                    self._save_state(plan, state)
                    progress(index, len(plan['steps']), profile.name)
                    if current is not None and current['state'] == 'complete':
                        raw_name, _ = result_names(step['operation'])
                        try:
                            raw = read_bytes(self.folder / raw_name, MAX_RESULT_BYTES)
                            self.history.retain_response(step['operation'], profile, request, raw)
                        except Exception:
                            raise ProviderError('The provider already completed this step, but its retained result is unavailable. '
                                                'Review history; do not repeat the paid request.') from None
                    else:
                        _, parent, _ = _destination(Path(step['output']), self.root,
                            reject_existing=FileExistsError('The reviewed result filename is no longer free.'))
                        if list(parent) != step['parent_identity']:
                            raise ProviderError('The reviewed output folder changed before dispatch.')
                        fd, probe = tempfile.mkstemp(prefix='.provider-access-', dir=Path(step['output']).parent)
                        os.close(fd)
                        os.unlink(probe)
                        data = dict(step['approval'])
                        data['request_hashes'] = tuple(data['request_hashes'])
                        response = self.history.perform(self.gateway, profile, request, approval=JobApproval(**data),
                            operation_id=step['operation'], estimated_micros=step['estimate_micros'],
                            output=step['output'], plan=plan['id'], cancelled=cancelled, _guarded=True)
                        if response.retention_warning:
                            # Publish the already completed response on the
                            # independently reviewed user volume even if the
                            # private journal volume failed. This step stays
                            # attention; it is never counted/replayed as unsent.
                            saved = publish_artifact(self.root, step['output'],
                                render_result(profile, request, response.raw), parent_identity=step['parent_identity'])
                            raise ProviderError(response.retention_warning + ' Completed output: ' + saved
                                + (' Raw recovery response: ' + response.recovery_path if response.recovery_path else ''))
                    artifact = self.history.artifact(step['operation'])
                    output = Path(step['output'])
                    if output.exists():
                        checked, parent, _ = _destination(output, self.root)
                        if (list(parent) != step['parent_identity']
                                or read_bytes(checked, MAX_RESULT_BYTES) != artifact):
                            raise ProviderError('The result destination changed. Use the retained output; no request was repeated.')
                    else:
                        publish_artifact(self.root, output, artifact, parent_identity=step['parent_identity'])
                    self.history.mark_published(step['operation'], output)
                    row = self._operation(step)
                    state['completed'].append({'operation': step['operation'], 'raw_sha256': row['output_sha256'],
                                                'artifact_sha256': sha256(artifact).hexdigest()})
                    state.update(active_index=None, status='complete' if index + 1 == len(plan['steps']) else 'running')
                    self._save_state(plan, state)
            except BaseException as exc:
                state['status'] = 'attention'
                try:
                    self._save_state(plan, state)
                except Exception:
                    exc.add_note('Provider plan progress could not be saved; its budget ledger still prevents replay.')
                raise
            return self._summary(plan, state)

