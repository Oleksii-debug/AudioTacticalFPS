"""Real immutable translation receipts handed to the existing reading editor model.

Only an inert local transport supplies text. These cases execute real job files,
ledger/checkpoint validation and reading-project saves; no model or GUI is run.
"""
from dataclasses import FrozenInstanceError
from hashlib import sha256
import json
import shutil
import socket
from threading import Event

import pytest

from carr_library.assistant.models import canonical
from carr_library.assistant.translation import (
    TranslationService, language_approval, translation_approval)
from carr_library.assistant.translation_review import job_digest, reading_draft
from carr_library.providers import (
    BudgetLedger, LOCAL_TRANSLATION_PROVIDER, ProfileStore, ProviderGateway,
    ProviderProfile)
from carr_library.reader.narration import (
    NarrationStore, encode_project, revise, text_digest)


SOURCE = 'Exact source {item} — Ångström.\r\n\r\nДругий абзац; item-42.'
TITLE = 'Оригінальна назва — review'


class Transport:
    def __init__(self):
        self.calls = []
        self.closed = False
        self.translate = lambda value: 'Машинна чернетка: ' + value

    def get(self, profile, route, headers, **options):
        assert not self.closed, 'Reading a saved draft must not contact a provider.'
        assert route == '/languages' and headers == {}
        self.calls.append(('languages', profile.id))
        return json.dumps([
            {'code': 'en', 'name': 'English', 'targets': ['uk']},
            {'code': 'uk', 'name': 'Українська', 'targets': ['en']},
        ], ensure_ascii=False).encode('utf-8')

    def post(self, profile, route, payload, headers, **options):
        assert not self.closed, 'Reading a saved draft must not contact a provider.'
        assert route == '/translate' and headers == {}
        request = json.loads(payload)
        self.calls.append(('translation', request))
        return json.dumps({'translatedText': self.translate(request['q'])},
                          ensure_ascii=False).encode('utf-8')


@pytest.fixture
def ready(tmp_path, monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo',
                        lambda *args, **kwargs: pytest.fail('No network in this source contract.'))
    root = tmp_path / 'library'
    root.mkdir()
    profiles = ProfileStore(root / 'api-connections.json')
    profile = profiles.save(ProviderProfile(
        'local-review', 'Synthetic local translator', LOCAL_TRANSLATION_PROVIDER,
        'http://127.0.0.1:5000', 'Synthetic source contract', ('translation',),
        local=True))
    transport = Transport()
    gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'),
                              transport=transport)
    service = TranslationService(root, profiles=profiles, gateway=gateway)
    service.refresh_languages(profile, approval=language_approval(profile))
    return service, profile, transport


def submit(ready, value=SOURCE, *, title=TITLE):
    service, profile, _ = ready
    approval = translation_approval(profile, value, 'en', 'uk', 0)
    return service.submit(profile, value, 'en', 'uk', approval=approval, title=title)


def complete(ready, value=SOURCE, *, title=TITLE):
    identity = submit(ready, value, title=title)
    assert ready[0].resume(identity)['status'] == 'complete'
    return identity


def test_complete_handoff_preserves_exact_source_machine_receipts_and_no_network(ready):
    service, _, transport = ready
    identity = complete(ready)
    path = service.jobs.path(identity)
    before = path.read_bytes()
    job = service.jobs.load(identity)
    expected = sha256(canonical(job).encode('utf-8')).hexdigest()
    calls = list(transport.calls)
    transport.closed = True

    draft = service.review_draft(identity, expected_job_sha256=expected)

    machine = ''.join(row['text'] for row in job['receipts'])
    assert draft.job_id == identity and draft.job_sha256 == expected
    assert draft.source_sha256 == text_digest(SOURCE)
    assert draft.machine_sha256 == text_digest(machine)
    assert draft.project.original_text == SOURCE
    assert draft.project.current_text == machine
    assert draft.project.revisions[0].text == SOURCE
    assert draft.project.revisions[1].text == machine
    assert identity in draft.project.revisions[1].label
    assert expected in draft.project.revisions[1].label
    assert draft.project.source_location is None and draft.project.original_path is None
    assert draft.semantic_approval is False and draft.quotation_authority is False
    assert path.read_bytes() == before and transport.calls == calls
    assert not (service.root / 'narration-projects').exists()


def test_actual_saved_user_edits_survive_repeated_distinct_handoff(ready):
    service, _, transport = ready
    identity = complete(ready)
    job_before = service.jobs.path(identity).read_bytes()
    original = service.review_draft(identity)
    store = NarrationStore(service.root)
    saved = store.save(original.project)
    edited = revise(original.project, 'Виправлена людиною чернетка.', label='Manual review edit')
    edited_digest = store.save(edited, expected_digest=saved)
    original_path = service.root / 'narration-projects' / (edited.id + '.json')
    edited_bytes = original_path.read_bytes()
    transport.closed = True

    another = service.review_draft(identity, expected_job_sha256=original.job_sha256)

    assert another.project.id != edited.id
    assert another.project.current_text == original.project.current_text
    assert another.project.original_text == edited.original_text == SOURCE
    loaded, digest = store.load(edited.id)
    assert digest == edited_digest and loaded == edited
    assert original_path.read_bytes() == edited_bytes
    assert service.jobs.path(identity).read_bytes() == job_before
    store.save(another.project)
    assert original_path.read_bytes() == edited_bytes
    assert len(tuple((service.root / 'narration-projects').glob('*.json'))) == 2


def test_restored_complete_job_can_be_reviewed_without_rebinding_old_permission(ready, tmp_path, monkeypatch):
    service, _, transport = ready
    identity = complete(ready)
    old_job = service.jobs.path(identity).read_bytes()
    restored_root = tmp_path / 'restored-library'
    shutil.copytree(service.root, restored_root)
    restored = TranslationService(restored_root)
    monkeypatch.setattr(restored, '_binding',
                        lambda job: pytest.fail('Review must not rebind request authority.'))
    monkeypatch.setattr(restored.gateway, 'perform',
                        lambda *args, **kwargs: pytest.fail('No provider operation during review.'))
    transport.closed = True

    draft = restored.review_draft(identity)

    assert draft.project.original_text == SOURCE
    assert restored.jobs.path(identity).read_bytes() == old_job
    assert json.loads(old_job)['library_root'] == str(service.root)
    assert draft.semantic_approval is False


@pytest.mark.parametrize('status', ['queued', 'running', 'paused', 'attention'])
def test_incomplete_job_refuses_without_creating_or_changing_a_project(ready, status):
    service, _, transport = ready
    identity = submit(ready)
    job = service.jobs.load(identity)
    job['status'] = status
    service.jobs.save(job)
    before = service.jobs.path(identity).read_bytes()
    transport.closed = True

    with pytest.raises(ValueError, match='Finish every translation chunk'):
        service.review_draft(identity)

    assert service.jobs.path(identity).read_bytes() == before
    assert not (service.root / 'narration-projects').exists()


def test_forged_complete_job_with_pending_work_is_not_a_reviewable_result(ready):
    service, _, transport = ready
    identity = submit(ready)
    job = service.jobs.load(identity)
    job['status'] = 'complete'
    job['pending'] = {'index': 0, 'operation_id': identity + '_0'}
    path = service.jobs.path(identity)
    path.write_text(canonical(job) + '\n', encoding='utf-8')
    before = path.read_bytes()
    transport.closed = True

    with pytest.raises(ValueError, match='complete translation'):
        service.review_draft(identity)

    assert path.read_bytes() == before
    assert not (service.root / 'narration-projects').exists()


@pytest.mark.parametrize('field', ['source', 'receipt_text', 'receipt_hash'])
def test_corrupted_saved_source_or_machine_receipt_is_preserved_and_refused(ready, field):
    service, _, transport = ready
    identity = complete(ready)
    job = service.jobs.load(identity)
    if field == 'source':
        job['source_text'] += ' changed'
    elif field == 'receipt_text':
        job['receipts'][0]['text'] += ' changed'
    else:
        job['receipts'][0]['response_sha256'] = 'not-a-digest'
    path = service.jobs.path(identity)
    path.write_text(canonical(job) + '\n', encoding='utf-8')
    damaged = path.read_bytes()
    transport.closed = True

    with pytest.raises(ValueError):
        service.review_draft(identity)

    assert path.read_bytes() == damaged
    assert not (service.root / 'narration-projects').exists()


def test_displayed_digest_refuses_a_later_valid_job_revision(ready):
    service, _, transport = ready
    identity = complete(ready)
    job = service.jobs.load(identity)
    displayed = job_digest(job)
    job['title'] = 'A later independently saved title'
    service.jobs.save(job)
    changed = service.jobs.path(identity).read_bytes()
    transport.closed = True

    with pytest.raises(PermissionError, match='displayed translation job changed'):
        service.review_draft(identity, expected_job_sha256=displayed)

    assert service.jobs.path(identity).read_bytes() == changed
    assert not (service.root / 'narration-projects').exists()


@pytest.mark.parametrize('expected', [True, 123, '', 'A' * 64, '0' * 63])
def test_expected_job_digest_has_an_exact_typed_shape(ready, expected):
    service, _, transport = ready
    identity = complete(ready)
    before = service.jobs.path(identity).read_bytes()
    transport.closed = True

    with pytest.raises(ValueError, match='exact reviewed translation job digest'):
        service.review_draft(identity, expected_job_sha256=expected)

    assert service.jobs.path(identity).read_bytes() == before


def test_another_complete_job_cannot_supply_the_displayed_digest(ready):
    service, _, transport = ready
    first = complete(ready)
    second = complete(ready)
    digest = job_digest(service.jobs.load(first))
    transport.closed = True

    with pytest.raises(PermissionError, match='displayed translation job changed'):
        service.review_draft(second, expected_job_sha256=digest)

    assert service.jobs.load(first)['status'] == service.jobs.load(second)['status'] == 'complete'


def test_cancel_before_read_never_enters_the_job_reader(ready, monkeypatch):
    service, _, transport = ready
    identity = complete(ready)
    before = service.jobs.path(identity).read_bytes()
    transport.closed = True
    monkeypatch.setattr(service.jobs, 'load',
                        lambda identity: pytest.fail('Stopped review must not load the job.'))

    with pytest.raises(InterruptedError, match='preparation cancelled'):
        service.review_draft(identity, cancelled=lambda: True)

    assert service.jobs.path(identity).read_bytes() == before


def test_cancel_arriving_during_real_job_read_retains_the_complete_original(ready, monkeypatch):
    service, _, transport = ready
    identity = complete(ready)
    before = service.jobs.path(identity).read_bytes()
    cancelled = Event()
    original_load = service.jobs.load

    def load_then_stop(identity):
        value = original_load(identity)
        cancelled.set()
        return value

    monkeypatch.setattr(service.jobs, 'load', load_then_stop)
    transport.closed = True
    with pytest.raises(InterruptedError, match='preparation cancelled'):
        service.review_draft(identity, cancelled=cancelled.is_set)

    assert service.jobs.path(identity).read_bytes() == before
    assert not (service.root / 'narration-projects').exists()


def test_editing_budget_refusal_keeps_the_larger_valid_translation_job(ready):
    service, _, transport = ready
    # Each ordinary response is below 1 MiB and 200,000 characters. Twelve
    # complete receipts fit translation state but exceed the editor's real
    # unchanged 8 MiB text limit; no patched default is used.
    transport.translate = lambda value: '\U00010400' * 180_000
    identity = complete(ready, '\n\n'.join('part ' + str(i) for i in range(12)))
    path = service.jobs.path(identity)
    before = path.read_bytes()
    calls = list(transport.calls)
    transport.closed = True

    with pytest.raises(ValueError, match='8 MiB editing budget'):
        service.review_draft(identity)

    assert path.read_bytes() == before and transport.calls == calls
    assert service.jobs.load(identity)['status'] == 'complete'
    assert not (service.root / 'narration-projects').exists()


def test_same_language_text_output_does_not_turn_review_into_semantic_approval(ready):
    service, _, transport = ready
    transport.translate = lambda value: value
    identity = complete(ready, 'The provider returned these exact source words.')
    transport.closed = True

    draft = service.review_draft(identity)

    assert draft.project.original_text == draft.project.current_text
    assert draft.semantic_approval is False and draft.quotation_authority is False
    assert draft.project.source_location is None
    with pytest.raises(FrozenInstanceError):
        draft.job_id = 'b' * 32


def test_handoff_is_a_snapshot_not_an_alias_to_mutable_job_receipts(ready):
    service, _, transport = ready
    identity = complete(ready, title='Назва ' * 70)
    job = service.jobs.load(identity)
    draft = reading_draft(job, expected_job_sha256=job_digest(job))
    original_project = encode_project(draft.project)
    machine_hash = draft.machine_sha256
    job['source_text'] = 'not the source any more'
    job['receipts'][0]['text'] = 'not the raw machine output'
    transport.closed = True

    assert encode_project(draft.project) == original_project
    assert draft.machine_sha256 == machine_hash
    assert len(draft.project.title) == 200
    assert service.jobs.load(identity)['source_text'] == SOURCE


def test_missing_saved_job_is_not_recreated_for_review(ready):
    service, _, transport = ready
    transport.closed = True
    missing = 'f' * 32

    with pytest.raises(FileNotFoundError):
        service.review_draft(missing)

    assert not service.jobs.path(missing).exists()
    assert not (service.root / 'narration-projects').exists()
