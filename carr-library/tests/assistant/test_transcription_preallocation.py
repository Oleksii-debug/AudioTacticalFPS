"""Versioned preallocated ASR intents on the retained current service.

The real isolated child is the existing public synthetic protocol fixture.
No model inference, private weights, decoding or language quality is claimed.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pytest

from carr_library.assistant import transcription_tools as tools
from carr_library.assistant.validation import validate_job
from carr_library.audio.jobs import atomic_json
from carr_library.runtime_settings import EngineProfileStore
from carr_library import transcription_service as domain
from tests.assistant.transcription_fixture import make_environment, protocol_interpreter
from tests.assistant.test_transcription_recovery import crash


@pytest.fixture
def environment(tmp_path):
    with protocol_interpreter():
        yield make_environment(tmp_path / 'preallocated')


def forbidden(*args, **kwargs):
    pytest.fail('This retained boundary must not start preparation or inference.')


@pytest.mark.parametrize('phase', ['before-prepare', 'after-unbound-prepare', 'after-bound-prepare'])
def test_preallocated_actual_crash_recovers_only_its_exact_unstarted_job(environment, monkeypatch, phase):
    e = environment
    identity = e.submit()
    value = e.service.store.load(identity)['steps'][0]['intent']['transcription']
    assert value['schema'] == tools.PREALLOCATED_SCHEMA
    reserved = sha256(('carr-assistant-transcription/2:' + value['operation_id']).encode('ascii')).hexdigest()[:32]
    assert value['reserved_job_id'] == reserved
    crashed = crash(e, identity, phase)
    assert crashed['reserved_job_id'] == reserved
    actual_prepare, actual_run = domain.TranscriptionService.prepare, domain.TranscriptionService.run
    prepared, runs = [], []
    def prepare(self, *args, **kwargs):
        prepared.append(kwargs['job_id'])
        return actual_prepare(self, *args, **kwargs)
    def run(self, job_id, manifest, **kwargs):
        definition = self.definition(job_id)
        assert kwargs['expected_definition_sha256'] == tools._hash(definition)
        runs.append(job_id)
        return actual_run(self, job_id, manifest, **kwargs)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', prepare if phase == 'before-prepare' else forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'run', run)
    result = e.service.resume(identity)
    assert result.status == 'complete', result.message
    assert prepared == ([reserved] if phase == 'before-prepare' else [])
    assert runs == [reserved]
    assert [row['id'] for row in domain.TranscriptionService(e.app.root).jobs()] == [reserved]
    assert len(result.results[0]['artifacts']) == 5
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    assert e.service.resume(identity).status == 'complete'


def test_preallocated_unaccepted_inference_dispatch_still_refuses_replay(environment, monkeypatch):
    e = environment
    identity = e.submit()
    saved = crash(e, identity, 'before-run')
    assert saved['schema'] == tools.PREALLOCATED_SCHEMA and saved['run_dispatched']
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    result = e.service.resume(identity)
    assert result.status == 'attention' and 'not be replayed' in result.message
    assert not (e.outputs / 'transcript').exists()


@pytest.mark.parametrize('field', ['title', 'model_sha256', 'runtime_manifest_sha256', 'settings', 'source'])
def test_preallocated_recovery_refuses_shape_valid_foreign_definition(environment, monkeypatch, field):
    e = environment
    identity = e.submit()
    saved = crash(e, identity, 'after-unbound-prepare')
    job = e.app.root / 'transcription-jobs' / saved['reserved_job_id']
    definition = json.loads((job / 'job.json').read_bytes())
    if field == 'title':
        definition['title'] = 'A separate foreground job'
    elif field == 'settings':
        definition['settings']['language'] = 'uk'
    elif field == 'source':
        definition['source_provenance'][0]['path'] = str(e.source.with_name('another.mp3'))
    else:
        definition[field] = 'f' * 64
    atomic_json(job / 'job.json', definition)
    before = (job / 'job.json').read_bytes()
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    result = e.service.resume(identity)
    assert result.status == 'attention', result.message
    assert (job / 'job.json').read_bytes() == before
    assert not (e.outputs / 'transcript').exists()


@pytest.mark.parametrize('marker', ['execution.json', 'logs', 'results', 'unexpected.bin'])
def test_preallocated_recovery_refuses_started_or_foreign_job_inventory(environment, monkeypatch, marker):
    e = environment
    identity = e.submit()
    saved = crash(e, identity, 'after-unbound-prepare')
    job = e.app.root / 'transcription-jobs' / saved['reserved_job_id']
    target = job / marker
    if marker in ('logs', 'results'):
        target.mkdir()
    else:
        target.write_bytes(b'foreign checkpoint bytes are retained')
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    result = e.service.resume(identity)
    assert result.status == 'attention' and target.exists()
    assert not (e.outputs / 'transcript').exists()


def test_preallocated_run_passes_bound_definition_hash_into_current_launch_guard(environment, monkeypatch):
    e = environment
    identity = e.submit()
    actual = domain.TranscriptionService.run
    seen = []
    def changed(self, job_id, manifest, **kwargs):
        definition = self.definition(job_id)
        expected = tools._hash(definition)
        assert kwargs['expected_definition_sha256'] == expected
        seen.append(expected)
        definition['title'] = 'Changed after assistant binding'
        atomic_json(self.root / job_id / 'job.json', definition)
        return actual(self, job_id, manifest, **kwargs)
    monkeypatch.setattr(domain.TranscriptionService, 'run', changed)
    monkeypatch.setattr(domain, '_start_process', forbidden)
    result = e.service.run(identity)
    assert seen and result.status in ('failed', 'attention')
    assert not (e.outputs / 'transcript').exists()
    value = e.service.store.load(identity)['steps'][0]['intent']['transcription']
    job = e.app.root / 'transcription-jobs' / value['reserved_job_id']
    assert not (job / 'execution.json').exists()


def test_preallocated_unbound_checkpoint_verification_is_passive_without_original_or_runtime(environment, monkeypatch):
    e = environment
    identity = e.submit()
    crash(e, identity, 'after-unbound-prepare')
    record = e.service.store.load(identity)
    value = record['steps'][0]['intent']
    step = e.plan().steps[0]
    scope = e.scope.to_dict()
    shutil.rmtree(e.root / 'runtime')
    shutil.rmtree(e.root / 'input')
    shutil.rmtree(e.outputs)
    monkeypatch.setattr(EngineProfileStore, 'admit', forbidden)
    monkeypatch.setattr(domain, 'review_runtime', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'run', forbidden)
    monkeypatch.setattr(domain.TranscriptionService, 'prepare', forbidden)
    before = deepcopy(value)
    tools.validate_retained_checkpoint(e.app.root, step, scope, value)
    assert value == before


@pytest.mark.parametrize('version', [1, 2])
@pytest.mark.parametrize('phase', ['initial', 'prepare-dispatched', 'prepared', 'run-dispatched'])
def test_unstarted_schedule_check_is_pure_and_closed_for_both_intent_versions(environment, monkeypatch, version, phase):
    e = environment
    identity = e.submit()
    record = e.service.store.load(identity)
    intent = deepcopy(record['steps'][0]['intent'])
    value = intent['transcription']
    if version == 1:
        value['schema'] = tools.SCHEMA
        value.pop('reserved_job_id')
    if phase != 'initial':
        value['prepare_dispatched'] = True
    if phase in ('prepared', 'run-dispatched'):
        value['prepared'] = {'job_id': value.get('reserved_job_id', 'a' * 32),
                             'definition_sha256': 'b' * 64}
    if phase == 'run-dispatched':
        value['run_dispatched'] = True
    step, scope = e.plan().steps[0], e.scope.to_dict()
    monkeypatch.setattr(Path, 'open', forbidden)
    monkeypatch.setattr(Path, 'lstat', forbidden)
    monkeypatch.setattr(EngineProfileStore, 'snapshot', forbidden)
    assert tools.is_unstarted_intent(step, intent, scope,
        operation_id=value['operation_id']) is (phase == 'initial')


@pytest.mark.parametrize('variant', ['missing-reservation', 'legacy-extra-reservation', 'unknown-schema',
                                      'wrong-reservation', 'wrong-operation', 'foreign-prepared'])
def test_preallocated_schema_never_guesses_a_variant_from_fields(environment, variant):
    e = environment
    identity = e.submit()
    record = e.service.store.load(identity)
    value = record['steps'][0]['intent']['transcription']
    if variant == 'missing-reservation':
        del value['reserved_job_id']
    elif variant == 'legacy-extra-reservation':
        value['schema'] = tools.SCHEMA
    elif variant == 'unknown-schema':
        value['schema'] = 'carr-assistant-transcription/3'
    elif variant == 'wrong-reservation':
        value['reserved_job_id'] = 'f' * 32
    elif variant == 'wrong-operation':
        value['operation_id'] = 'e' * 32
    else:
        value['prepare_dispatched'] = True
        value['prepared'] = {'job_id': 'd' * 32, 'definition_sha256': 'c' * 64}
    with pytest.raises(ValueError):
        validate_job(record)
