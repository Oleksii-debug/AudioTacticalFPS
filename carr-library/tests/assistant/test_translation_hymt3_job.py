"""Real translation jobs, ledger and atomic stores with an explicit inert owner.

Only native model execution and its two transport replies are substituted.
The runtime's real bounded wire fallback, file identities and final adoption
remain in use. The separate runtime module tests ordinary owned processes.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import socket
from uuid import uuid4

import pytest

from carr_library.assistant.models import canonical
from carr_library.assistant import translation as service_module
from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_assets as assets
from carr_library.assistant import translation_hymt3_evidence as evidence
from carr_library.assistant import translation_hymt3_job as owned_job
from carr_library.assistant import translation_hymt3_runtime as runtime
from carr_library.assistant import translation_state as state
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits
from carr_library.providers import (BudgetLedger, ProfileStore, ProviderGateway,
    ProviderProfile, ProviderError, HYMT3_TRANSLATION_PROVIDER)
from carr_library.runtime_settings import EngineProfileStore

SUPPORT = runpy.run_path(str(Path(__file__).with_name('_hymt3_fixture.py')))
IDS = [127958, 90, 91, 127962]


class InertOwner(runtime.RuntimeSession):
    """No process; actual task-owned files, wire retention and adoption."""
    def __init__(self, scene, root, binding, **options):
        super().__init__(root, binding, **options)
        self.scene = scene
        self.entered = False
        scene.owners.append(self)

    def __enter__(self):
        saved = self.scene.service.jobs.load(self.scene.current_id)
        wrapper = saved['runtime_attempts'][-1]
        assert wrapper['originals'] == self.originals
        assert wrapper['originals']['status'] == 'PENDING'
        assert Path(wrapper['originals']['evidence_directory']) == self.planned_folder
        assert len(canonical(wrapper).encode('utf-8')) == 24 * 1024**2
        assert len(saved['wire_reserve']) == state.HYMT3_WIRE_RESERVE
        assert len((canonical(saved) + '\n').encode('utf-8')) <= state.MAX_JOB_BYTES
        self.entered = True
        if self.scene.start_failure is not None:
            failure = self.scene.start_failure
            self.originals = evidence.completed(self.originals,
                metadata={'owned_family_settled': True, 'native_admitted': False,
                          'launch_attempted': False},
                before=dict.fromkeys(evidence.KINDS), final=dict.fromkeys(evidence.KINDS),
                failure=type(failure).__name__)
            raise failure
        self.planned_folder.mkdir(parents=True)
        self.folder, self.folder_identity = assets.directory_identity(self.planned_folder)
        record = SUPPORT['closed_record'](self.root, identity=self.identity, source=self.binding)
        for kind, value in record['streams'].items():
            path = self.folder / ('server.' + kind + '.log')
            path.write_bytes(evidence.bytes_from(value))
            info = assets.plain_file(path)
            self._output_identities[kind] = (info.st_dev, info.st_ino)
        self.settled = False
        self.context = hy.GatewayContext(self.binding, SUPPORT['observation'](), self.checkpoint)
        self.checkpoint()
        return self.context

    def checkpoint(self):
        assets.checkpoint(self.cancelled)
        assets.require_directory(self.root, self.root_identity)
        assert runtime.registered_binding(self.root, self.binding['id']) == self.binding
        if self.folder is not None:
            assets.require_directory(self.folder, self.folder_identity)

    def __exit__(self, kind, failure, trace):
        self.context.invalidate()
        self.settled = True
        self.originals = SUPPORT['closed_record'](self.root, identity=self.identity,
            source=self.binding, failure=None if failure is None else type(failure).__name__)
        return False

    def adopt(self, *, adopted_originals, wire_originals=None):
        saved = self.scene.service.jobs.load(self.scene.current_id)
        actual = next(item['originals'] for item in saved['runtime_attempts']
                      if item['originals']['id'] == self.identity)
        assert canonical(actual) == canonical(adopted_originals) == canonical(self.originals)
        assert self.settled and self.originals['status'] != 'PENDING'
        self.scene.adoption_observations.append(deepcopy(actual))
        self.scene.before_adopt(self, saved)
        return super().adopt(adopted_originals=adopted_originals, wire_originals=wire_originals)


class InertTransport:
    def __init__(self, scene):
        self.scene, self.calls = scene, []
        self.bad_token = None
        self.stop_after_token = False

    def post(self, profile, route, payload, headers, **options):
        assert profile == self.scene.profile and headers == {}
        assert set(options) == {'cancelled', 'observe_body'}
        saved = self.scene.service.jobs.load(self.scene.current_id)
        parts, mask = state.job_parts(saved)
        pending = saved['pending']
        assert pending is not None and mask[pending['index']]
        text = parts[pending['index']]
        assert pending['runtime_attempt'] == self.scene.owners[-1].identity
        assert saved['runtime_attempts'][-1]['originals']['status'] == 'PENDING'
        assert not self.scene.owners[-1].settled
        journal = pending['wire']
        if route == '/tokenize':
            assert journal['phase'] == 'intent'
            assert payload == hy.wire.encode(hy.wire.tokenize_request(text, 'en', 'uk'))
            raw = self.bad_token if self.bad_token is not None else hy.wire.encode({'tokens': IDS})
        else:
            assert route == '/completion'
            assert journal['phase'] == 'completion-intent'
            assert hy.unpack(journal['tokenize_response'], maximum=hy.wire.MAX_RESPONSE) == hy.wire.encode({'tokens': IDS})
            assert hy.unpack(journal['completion_request'], maximum=hy.MAX_REQUEST_BYTES) == payload
            assert payload == hy.wire.encode(hy.wire.request(IDS, journal['metadata']))
            raw = SUPPORT['completion'](text, ids=IDS)
        self.calls.append((route, payload, raw))
        options['observe_body'](raw, True)
        if route == '/tokenize' and self.stop_after_token:
            self.scene.stop = True
        return raw


class Scene:
    def __init__(self, root, monkeypatch):
        self.patch, self.parent = monkeypatch, root.resolve(strict=True)
        self.root = self.parent / 'library'
        self.target = self.parent / 'declared-model'
        self.root.mkdir()
        self.target.mkdir()
        self.broker = ResourceBroker.for_app(self.root, limits=ResourceLimits(
            cpu_slots=2, memory_bytes=assets.MIN_MEMORY_BYTES))
        lock, raw = assets.fixed_lock()
        recipe = assets.read_small(assets.DATA / 'evaluation-recipes.json')
        self.manifest = self.target / 'runtime.json'
        self.manifest.write_bytes((canonical(assets.manifest_value(lock, raw, recipe)) + '\n').encode('utf-8'))
        # Registration still reads the real typed manifest and writes the real
        # registry. Only the expensive input/model inspection is explicitly inert.
        def inspect(manifest, *, library_root, cancelled):
            assert library_root == self.root and manifest.path == self.manifest
            assets.checkpoint(cancelled)
            return {'files': len(manifest.files), 'bytes': 1}
        monkeypatch.setattr(runtime, 'inspect_manifest', inspect)
        self.engines = EngineProfileStore(self.root)
        registered = self.engines.register(self.manifest, name='Explicit machine-draft fixture',
            expected_sha256=sha256(self.manifest.read_bytes()).hexdigest())
        self.profile = ProviderProfile(registered.id, registered.name,
            HYMT3_TRANSLATION_PROVIDER, hy.ORIGIN, hy.MODEL, ('translation',), local=True)
        self.profiles = ProfileStore(self.root / 'api-connections.json')
        self.profiles.save(self.profile)
        self.ledger = BudgetLedger(self.root / 'api-operations.sqlite')
        self.transport = InertTransport(self)
        self.service = service_module.TranslationService(self.root,
            profiles=self.profiles, gateway=ProviderGateway(self.ledger, transport=self.transport))
        self.owners, self.adoption_observations = [], []
        self.stop, self.start_failure = False, None
        self.before_adopt = lambda owner, saved: None
        self.current_id = None
        monkeypatch.setattr(owned_job, 'open_runtime',
            lambda root, binding, **options: InertOwner(self, root, binding, **options))
        monkeypatch.setattr(socket, 'getaddrinfo',
            lambda *args, **kwargs: pytest.fail('No socket or native server in job/store contracts.'))
        self.service.refresh_languages(self.profile,
            approval=service_module.language_approval(self.profile))
        assert self.transport.calls == [] and self.owners == []

    def submit(self, text='Keep A-17.'):
        preview = self.service.preview(self.profile, text, 'en', 'uk')
        approval = service_module.translation_approval(self.profile, text, 'en', 'uk', 0,
            runtime_binding=preview['runtime_binding'])
        self.current_id = self.service.submit(self.profile, text, 'en', 'uk', approval=approval)
        return self.current_id

    def run(self, identity=None, **options):
        self.current_id = identity or self.current_id
        return self.service.resume(self.current_id,
            cancelled=lambda: self.stop, **options)

    def saved(self):
        return self.service.jobs.load(self.current_id)

    def assert_closed(self):
        assert self.broker.snapshot()['leases'] == []
        assert all(owner.settled for owner in self.owners)


@pytest.fixture
def scene(tmp_path, monkeypatch):
    value = Scene(tmp_path, monkeypatch)
    yield value
    value.assert_closed()


def wire_failure(scene, monkeypatch, phase, *, after=False):
    original, first, hits = scene.service.jobs.save, OSError('first wire publication'), []
    def save(value, **options):
        pending = value['pending']
        if (not hits and pending is not None and pending['wire']['phase'] == phase
                and pending['wire']['failure'] is None
                and scene.owners[-1].folder is not None
                and (scene.owners[-1].folder / 'wire-pending.json').is_file()):
            hits.append(deepcopy(pending['wire']))
            if after:
                original(value, **options)
            raise first
        return original(value, **options)
    monkeypatch.setattr(scene.service.jobs, 'save', save)
    return first, hits


def test_complete_real_job_has_one_intent_two_wires_and_portable_runtime_originals(scene):
    identity = scene.submit()
    result = scene.run()
    assert result['status'] == 'complete' and result['completed'] == result['total'] == 1
    saved = scene.saved()
    assert saved['source_text'] == 'Keep A-17.'
    assert [call[0] for call in scene.transport.calls] == ['/tokenize', '/completion']
    receipt, = saved['receipts']
    ledger, = scene.ledger.report(identity)
    assert ledger['state'] == 'complete' and ledger['estimate_micros'] == 0
    assert ledger['output_sha256'] == receipt['response_sha256']
    assert ledger['request_hash'] == receipt['request_hash']
    assert receipt['originals']['phase'] == 'complete'
    assert hy.unpack(receipt['originals']['tokenize_response'], maximum=hy.wire.MAX_RESPONSE) == scene.transport.calls[0][2]
    assert hy.unpack(receipt['originals']['completion_response'], maximum=hy.wire.MAX_RESPONSE) == scene.transport.calls[1][2]
    wrapper, = saved['runtime_attempts']
    assert wrapper['padding'] == saved['wire_reserve'] == ''
    assert wrapper['originals'] == scene.owners[0].originals
    assert wrapper['originals']['status'] == 'COMPLETE'
    evidence.validate_loaded_originals(wrapper['originals'])
    assert scene.owners[0].adopted and not scene.owners[0].planned_folder.exists()
    assert len(scene.adoption_observations) == 1
    raw_before = scene.service.jobs.path(identity).read_bytes()
    # Local review works from portable originals even after registration removal.
    scene.engines.remove(scene.profile.id)
    draft = scene.service.review_draft(identity,
        expected_job_sha256=sha256(canonical(saved).encode('utf-8')).hexdigest())
    assert draft.semantic_approval is False and draft.quotation_authority is False
    assert draft.source_sha256 == saved['source_sha256']
    assert draft.machine_sha256 == state.text_hash(receipt['text'])
    assert scene.service.jobs.path(identity).read_bytes() == raw_before
    assert scene.run()['status'] == 'complete' and len(scene.transport.calls) == 2


def test_stop_between_complete_chunks_resumes_only_remaining_original_chunks(scene):
    scene.submit('First A-17.\n\nSecond B-21.')
    def stop_after_first(done, total, message):
        if done == 1:
            scene.stop = True
    first = scene.run(progress=stop_after_first)
    saved = scene.saved()
    assert first['status'] == 'paused' and first['completed'] == 1
    assert saved['pending'] is None
    receipt = canonical(saved['receipts'][0])
    assert saved['runtime_attempts'][0]['originals']['status'] == 'STOPPED'
    assert len(scene.transport.calls) == 2
    scene.stop = False
    last = scene.run()
    complete = scene.saved()
    assert last['status'] == 'complete'
    assert canonical(complete['receipts'][0]) == receipt
    assert ''.join(row['text'] for row in complete['receipts']) == complete['source_text']
    assert len(scene.transport.calls) == 4 and len(scene.ledger.report(scene.current_id)) == 2
    assert [row['originals']['status'] for row in complete['runtime_attempts']] == ['STOPPED', 'COMPLETE']
    assert all(owner.adopted for owner in scene.owners)


@pytest.mark.parametrize('kind', ['invalid-utf8', 'stop'])
def test_sent_or_partial_original_remains_attention_and_is_never_replayed(scene, kind):
    scene.submit()
    if kind == 'invalid-utf8':
        scene.transport.bad_token = b'\xff\x00exact malformed tokenizer original'
    else:
        scene.transport.stop_after_token = True
    with pytest.raises((ValueError, InterruptedError)):
        scene.run()
    saved = scene.saved()
    assert saved['status'] == 'attention' and saved['pending']['settled'] is True
    assert saved['pending']['wire']['completion_request'] is None
    assert hy.unpack(saved['pending']['wire']['tokenize_response'], maximum=hy.wire.MAX_RESPONSE) == scene.transport.calls[0][2]
    assert scene.ledger.report(scene.current_id)[0]['state'] == 'uncertain'
    assert len(scene.transport.calls) == 1 and scene.owners[0].adopted
    owners = len(scene.owners)
    scene.stop = False
    with pytest.raises(ProviderError, match='not replayed'):
        scene.run()
    assert len(scene.owners) == owners and len(scene.transport.calls) == 1


@pytest.mark.parametrize('phase,after', [
    ('tokenize-observed', False), ('tokenize-observed', True),
    ('completion-intent', False), ('completion-observed', True),
])
def test_atomic_wire_publication_failure_keeps_first_error_and_blocks_next_send(scene, monkeypatch, phase, after):
    scene.submit()
    first, hits = wire_failure(scene, monkeypatch, phase, after=after)
    seen_fallback = []
    def before_adopt(owner, saved):
        path = owner.folder / 'wire-pending.json'
        assert path.is_file()
        retained = assets.decode(path.read_bytes())
        assert retained['phase'] == phase
        assert retained['tokenize_response'] == hits[0]['tokenize_response']
        if phase == 'completion-observed':
            assert retained['completion_response'] == hits[0]['completion_response']
        assert saved['pending']['wire']['failure']['type'] == 'OSError'
        seen_fallback.append(path.read_bytes())
    scene.before_adopt = before_adopt
    with pytest.raises(OSError) as caught:
        scene.run()
    assert caught.value is first and len(hits) == len(seen_fallback) == 1
    expected = 2 if phase == 'completion-observed' else 1
    assert len(scene.transport.calls) == expected
    saved = scene.saved()
    assert saved['status'] == 'attention' and saved['pending']['settled'] is True
    assert saved['pending']['wire']['failure']['type'] == 'OSError'
    assert scene.ledger.report(scene.current_id)[0]['state'] == 'uncertain'
    assert scene.owners[0].adopted and not scene.owners[0].planned_folder.exists()
    count = len(scene.owners)
    with pytest.raises(ProviderError):
        scene.run()
    assert len(scene.owners) == count and len(scene.transport.calls) == expected


def test_actual_wire_readback_failure_retains_original_fallback_until_job_adoption(scene, monkeypatch):
    scene.submit()
    save, load = scene.service.jobs.save, scene.service.jobs.load
    first, armed, hits = OSError('readback after actual wire replace'), [False], []
    def writing(value, **options):
        result = save(value, **options)
        pending = value['pending']
        if not hits and pending and pending['wire']['phase'] == 'tokenize-observed' and pending['wire']['failure'] is None:
            armed[0] = True
        return result
    def reading(identity):
        if armed[0]:
            armed[0] = False
            hits.append(True)
            path = scene.owners[-1].folder / 'wire-pending.json'
            assert path.is_file()
            raise first
        return load(identity)
    monkeypatch.setattr(scene.service.jobs, 'save', writing)
    monkeypatch.setattr(scene.service.jobs, 'load', reading)
    with pytest.raises(OSError) as caught:
        scene.run()
    assert caught.value is first and hits == [True]
    saved = scene.saved()
    assert saved['pending']['wire']['tokenize_response'] is not None
    assert saved['pending']['wire']['completion_request'] is None
    assert len(scene.transport.calls) == 1 and scene.owners[0].adopted


@pytest.mark.parametrize('moment', ['before', 'after', 'readback'])
def test_prelaunch_publication_failure_is_explicit_unsent_and_never_enters_owner(scene, monkeypatch, moment):
    scene.submit()
    save, load = scene.service.jobs.save, scene.service.jobs.load
    first, hits, armed = OSError('first prelaunch publication'), [], [False]
    def writing(value, **options):
        if not hits and value['runtime_attempts'] and value['runtime_attempts'][-1]['originals']['status'] == 'PENDING':
            hits.append(True)
            if moment != 'before':
                save(value, **options)
            if moment == 'readback':
                armed[0] = True
                return
            raise first
        return save(value, **options)
    def reading(identity):
        if armed[0]:
            armed[0] = False
            raise first
        return load(identity)
    monkeypatch.setattr(scene.service.jobs, 'save', writing)
    monkeypatch.setattr(scene.service.jobs, 'load', reading)
    with pytest.raises(OSError) as caught:
        scene.run()
    assert caught.value is first and hits == [True]
    saved = scene.saved()
    record, = [row['originals'] for row in saved['runtime_attempts']]
    assert saved['status'] == 'attention' and saved['pending'] is None
    assert saved['wire_reserve'] == '' and record['status'] == 'FAILED'
    assert record['failure'] == 'OSError'
    assert record['metadata']['native_admitted'] is False
    assert record['metadata']['launch_attempted'] is False
    assert record['metadata']['owned_family_settled'] is True
    assert all(row is None for row in record['streams'].values())
    assert not scene.owners[0].entered and not scene.owners[0].planned_folder.exists()
    assert scene.transport.calls == [] and scene.ledger.report(scene.current_id) == []
    assert scene.run()['status'] == 'complete'  # a separate explicit user action
    assert len(scene.owners) == 2 and len(scene.transport.calls) == 2


def test_prelaunch_first_error_survives_second_publication_failure(scene, monkeypatch):
    scene.submit()
    first, later, hits = OSError('first admission save'), OSError('failure record save'), []
    def writing(value, **options):
        hits.append(value['runtime_attempts'][-1]['originals']['status'])
        raise first if len(hits) == 1 else later
    monkeypatch.setattr(scene.service.jobs, 'save', writing)
    with pytest.raises(OSError) as caught:
        scene.run()
    assert caught.value is first and hits == ['PENDING', 'FAILED']
    assert any('Could not retain the unsent runtime admission failure: OSError' == note
               for note in first.__notes__)
    assert scene.saved()['status'] == 'queued'
    assert not scene.owners[0].entered and scene.transport.calls == []


@pytest.mark.parametrize('failure_moment', ['prelaunch', 'startup', 'stop'])
def test_exact_known_unsent_intent_survives_later_early_failure_then_explicit_resume(scene, monkeypatch, failure_moment):
    scene.submit()
    with monkeypatch.context() as patch:
        first, _ = wire_failure(scene, patch, 'intent')
        with pytest.raises(OSError) as caught:
            scene.run()
        assert caught.value is first
    original = deepcopy(scene.saved()['pending'])
    ledger_before = scene.ledger.report(scene.current_id)
    assert ledger_before[0]['state'] == 'cancelled_before_send'
    assert original['wire']['tokenize_response'] is None
    assert original['wire']['completion_request'] is None
    assert scene.transport.calls == []
    early = OSError('new owner has not sent')
    if failure_moment == 'prelaunch':
        save = scene.service.jobs.save
        hits = []
        def writing(value, **options):
            if not hits and value['runtime_attempts'][-1]['originals']['status'] == 'PENDING':
                hits.append(True)
                raise early
            return save(value, **options)
        with monkeypatch.context() as patch:
            patch.setattr(scene.service.jobs, 'save', writing)
            with pytest.raises(OSError) as caught:
                scene.run()
            assert caught.value is early and hits == [True]
    elif failure_moment == 'startup':
        scene.start_failure = early
        with pytest.raises(OSError) as caught:
            scene.run()
        assert caught.value is early
        scene.start_failure = None
    else:
        scene.stop = True
        assert scene.run()['status'] == 'attention'
        scene.stop = False
    saved = scene.saved()
    assert saved['status'] == 'attention' and saved['pending'] == original
    assert scene.ledger.report(scene.current_id) == ledger_before
    assert scene.transport.calls == []
    assert scene.run()['status'] == 'complete'
    assert len(scene.transport.calls) == 2
    rows = scene.ledger.report(scene.current_id)
    assert len(rows) == 1 and rows[0]['id'] == ledger_before[0]['id'] and rows[0]['state'] == 'complete'


def test_final_runtime_readback_failure_preserves_discoverable_original_files(scene, monkeypatch):
    scene.submit()
    save, load = scene.service.jobs.save, scene.service.jobs.load
    first, armed, hits = OSError('runtime adoption readback'), [False], []
    def writing(value, **options):
        result = save(value, **options)
        if (not hits and value['runtime_attempts']
                and value['runtime_attempts'][-1]['originals']['status'] == 'COMPLETE'):
            armed[0] = True
        return result
    def reading(identity):
        if armed[0]:
            armed[0] = False
            hits.append(True)
            raise first
        return load(identity)
    monkeypatch.setattr(scene.service.jobs, 'save', writing)
    monkeypatch.setattr(scene.service.jobs, 'load', reading)
    with pytest.raises(OSError) as caught:
        scene.run()
    assert caught.value is first and hits == [True]
    saved = scene.saved()
    owner, = scene.owners
    assert saved['status'] == 'attention' and not owner.adopted
    assert scene.adoption_observations == []
    record = saved['runtime_attempts'][0]['originals']
    assert record['evidence_directory'] == str(owner.folder)
    for kind in evidence.KINDS:
        assert (owner.folder / ('server.' + kind + '.log')).read_bytes() == evidence.bytes_from(record['streams'][kind])
    assert len(scene.transport.calls) == 2
    # A read-only copy of an incomplete attention job does not become approved.
    with pytest.raises(ValueError, match='Finish every'):
        scene.service.review_draft(scene.current_id)


def test_final_adoption_reads_exact_published_record_before_each_owned_removal(scene, monkeypatch):
    scene.submit()
    unlink = Path.unlink
    observations = []
    def removing(path, *args, **kwargs):
        owner = scene.owners[-1] if scene.owners else None
        if owner is not None and owner.folder is not None and path.parent == owner.folder:
            saved = scene.saved()
            if path.name == 'wire-pending.json':
                assert not owner.settled and saved['pending'] is not None
                assert path.read_bytes() == hy.encoded_journal(saved['pending']['wire'])
            else:
                assert owner.settled
                adopted = saved['runtime_attempts'][-1]['originals']
                kind = 'stdout' if path.name == 'server.stdout.log' else 'stderr'
                assert adopted == owner.originals
                assert path.read_bytes() == evidence.bytes_from(adopted['streams'][kind])
            observations.append(path.name)
        return unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'unlink', removing)
    assert scene.run()['status'] == 'complete'
    assert observations.count('wire-pending.json') == 5
    assert observations.count('server.stdout.log') == observations.count('server.stderr.log') == 1


def test_same_store_snapshot_capacity_refuses_before_owner_and_keeps_original_jobs(scene):
    occupied = scene.submit('Existing bounded evidence.')
    value = scene.saved()
    large = evidence.original(b'A' * evidence.MAX_LOG_BYTES, complete=True)
    early = evidence.original(b'B' * evidence.MAX_LOG_BYTES, complete=True)
    for _ in range(2):
        identity = uuid4().hex
        record = evidence.initial(identity, value['runtime_binding'],
            str(scene.root / 'runtime/hymt3' / identity))
        closed = evidence.completed(record,
            metadata={'owned_family_settled': True, 'native_admitted': False},
            before=dict.fromkeys(evidence.KINDS, early),
            final=dict.fromkeys(evidence.KINDS, large), failure='OSError')
        value['runtime_attempts'].append({'originals': closed, 'padding': ''})
    value['status'] = 'attention'
    scene.service.jobs.save(value)
    path = scene.service.jobs.path(occupied)
    original_hash, original_size = sha256(path.read_bytes()).hexdigest(), path.stat().st_size
    assert 40 * 1024**2 < original_size < state.MAX_SNAPSHOT_BYTES == 64 * 1024**2
    scene.submit('New A-17.')
    with pytest.raises(ValueError, match='snapshot budget'):
        scene.run()
    assert len(scene.owners) == 1 and not scene.owners[0].entered
    assert scene.transport.calls == [] and scene.ledger.report(scene.current_id) == []
    assert path.stat().st_size == original_size and sha256(path.read_bytes()).hexdigest() == original_hash
    assert scene.saved()['status'] == 'attention'  # compact unsent failure still fits
    assert state.MAX_JOB_BYTES == state.MAX_SNAPSHOT_BYTES == 64 * 1024**2


@pytest.mark.parametrize('changed', ['disabled', 'manifest', 'displayed-job'])
def test_stale_selected_runtime_or_displayed_job_refuses_before_owner(scene, changed):
    scene.submit()
    reviewed = sha256(canonical(scene.saved()).encode('utf-8')).hexdigest()
    if changed == 'disabled':
        scene.engines.set_enabled(scene.profile.id, False)
    elif changed == 'manifest':
        scene.manifest.write_bytes(scene.manifest.read_bytes() + b' ')
    else:
        saved = scene.saved()
        saved['title'] = 'A separately changed saved title'
        scene.service.jobs.save(saved)
    with pytest.raises((ValueError, PermissionError)):
        scene.run(expected_job_sha256=reviewed)
    assert scene.owners == [] and scene.transport.calls == []


def test_archive_validation_is_inert_and_restored_job_does_not_rebind_permission(scene, tmp_path):
    scene.submit()
    job = scene.saved()
    raw = (canonical(job) + '\n').encode('utf-8')
    assert state.validate_translation_job(json.loads(raw))['id'] == job['id']
    restored = tmp_path / 'restored-library'
    restored.mkdir()
    other = service_module.TranslationService(restored)
    target = other.jobs.path(job['id'])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    assert other.jobs.load(job['id'])['library_root'] == str(scene.root)
    with pytest.raises(PermissionError, match='moved/restored'):
        other.resume(job['id'])
    assert scene.owners == [] and scene.transport.calls == []


def test_pure_job_validator_refuses_changed_originals_or_invented_settlement(scene):
    scene.submit()
    scene.run()
    saved = scene.saved()
    changes = []
    changed = deepcopy(saved); changed['receipts'][0]['originals']['tokenize_response']['sha256'] = '0' * 64; changes.append(changed)
    changed = deepcopy(saved); changed['receipts'][0]['runtime_attempt'] = 'f' * 32; changes.append(changed)
    changed = deepcopy(saved); changed['runtime_attempts'][0]['originals']['streams']['stderr']['sha256'] = '0' * 64; changes.append(changed)
    changed = deepcopy(saved); changed['runtime_attempts'][0]['originals']['metadata']['owned_family_settled'] = False; changes.append(changed)
    changed = deepcopy(saved); changed['runtime_attempts'][0]['padding'] = '0'; changes.append(changed)
    changed = deepcopy(saved); changed['wire_reserve'] = '0'; changes.append(changed)
    for changed in changes:
        with pytest.raises(ValueError):
            state.validate_translation_job(changed)
    assert scene.saved() == saved
    assert len(scene.transport.calls) == 2


def test_real_ledger_receipt_loss_or_extra_operation_blocks_resume_without_new_owner(scene):
    scene.submit('First A-17.\n\nSecond B-21.')
    scene.run(progress=lambda done, total, message: setattr(scene, 'stop', done == 1))
    scene.stop = False
    saved = scene.saved()
    operation = saved['receipts'][0]['operation_id']
    before = len(scene.owners), len(scene.transport.calls)
    with scene.ledger._db() as db:
        db.execute('UPDATE operation SET output_sha256=? WHERE id=?', ('0' * 64, operation))
    with pytest.raises(PermissionError, match='disagree'):
        scene.run()
    assert (len(scene.owners), len(scene.transport.calls)) == before
    with scene.ledger._db() as db:
        db.execute('UPDATE operation SET output_sha256=? WHERE id=?',
                   (saved['receipts'][0]['response_sha256'], operation))
        db.execute('INSERT INTO operation VALUES(?,?,?,?,?,?)',
            (scene.current_id + '_untracked', scene.current_id,
             saved['receipts'][0]['request_hash'], 0, 'cancelled_before_send', None))
    with pytest.raises(PermissionError, match='untracked'):
        scene.run()
    assert (len(scene.owners), len(scene.transport.calls)) == before


def test_first_wire_failure_survives_later_job_adoption_failure_without_discard(scene, monkeypatch):
    scene.submit()
    first, _ = wire_failure(scene, monkeypatch, 'tokenize-observed')
    later = OSError('secondary adoption')
    def refuse(owner, saved):
        raise later
    scene.before_adopt = refuse
    with pytest.raises(OSError) as caught:
        scene.run()
    assert caught.value is first
    assert any('Could not adopt the original owned-runtime evidence: OSError' == note
               for note in first.__notes__)
    owner, = scene.owners
    assert owner.settled and not owner.adopted
    saved = scene.saved()
    assert saved['status'] == 'attention' and saved['pending']['wire']['tokenize_response'] is not None
    assert saved['runtime_attempts'][0]['originals']['evidence_directory'] == str(owner.folder)
    assert {p.name for p in owner.folder.iterdir()} == {
        'server.stdout.log', 'server.stderr.log', 'wire-pending.json'}
    assert len(scene.transport.calls) == 1


@pytest.mark.parametrize('moment', ['intent-save', 'checkpoint'])
def test_consumed_unsent_intent_is_not_restored_after_next_chunk_pre_gateway_failure(scene, monkeypatch, moment):
    scene.submit('First A-17.\n\nSecond B-21.')
    with monkeypatch.context() as patch:
        first, _ = wire_failure(scene, patch, 'intent')
        with pytest.raises(OSError) as caught:
            scene.run()
        assert caught.value is first
    parts, mask = state.job_parts(scene.saved())
    second_index = [index for index, remote in enumerate(mask) if remote][1]
    old_pending = deepcopy(scene.saved()['pending'])
    assert old_pending['index'] == 0
    first = OSError('second chunk has not entered its gateway')
    hits = []
    save, checkpoint = scene.service.jobs.save, InertOwner.checkpoint
    def writing(value, **options):
        pending = value['pending']
        if (moment == 'intent-save' and not hits and pending is not None
                and pending['index'] == second_index):
            hits.append(True)
            raise first
        return save(value, **options)
    def checking(owner):
        checkpoint(owner)
        if moment == 'checkpoint' and not hits:
            value = scene.saved()
            pending = value['pending']
            if pending is not None and pending['index'] == second_index:
                hits.append(True)
                raise first
    with monkeypatch.context() as patch:
        patch.setattr(scene.service.jobs, 'save', writing)
        patch.setattr(InertOwner, 'checkpoint', checking)
        with pytest.raises(OSError) as caught:
            scene.run()
        assert caught.value is first and hits == [True]
    paused = scene.saved()
    assert paused['status'] == 'attention'
    assert paused['pending'] is None
    assert len(paused['receipts']) == second_index
    assert paused['receipts'][0]['operation_id'] == old_pending['operation_id']
    assert len(scene.transport.calls) == 2
    before = canonical(paused['receipts'])
    rows = scene.ledger.report(scene.current_id)
    assert len(rows) == 1 and rows[0]['state'] == 'complete'
    assert scene.run()['status'] == 'complete'
    completed = scene.saved()
    assert canonical(completed['receipts'][:second_index]) == before
    assert len(scene.transport.calls) == 4
    assert len(scene.ledger.report(scene.current_id)) == 2
    assert all(owner.adopted for owner in scene.owners)
