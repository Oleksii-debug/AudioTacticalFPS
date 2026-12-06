"""Preserve artificial chunk separators without changing accepted provider text.

Real jobs, ledger, restart and exports use valid synthetic trimmed responses.
These are client assembly checks, not a model or linguistic qualification.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from threading import Event

import pytest

from carr_library.assistant import translation_state as state
from carr_library.assistant import translation_structure as structure
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile, translation_request
from carr_library.reader.narration_text import NarrationDraft
from tests.assistant.test_translation import ready, text_calls
from tests.assistant.test_translation_advanced import ready as advanced_ready
from tests.ui.test_res15_translation_lifecycle import ui as ui_controls


LONG_TEXT = 'Hello ' * 1000 + 'world'


class LocalTransport:
    def __init__(self):
        self.calls = []

    def get(self, *args, **kwargs):
        self.calls.append(('languages',))
        return json.dumps([
            {'code': 'en', 'name': 'English', 'targets': ['uk']},
            {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']},
        ]).encode()

    def post(self, profile, route, payload, headers, **kwargs):
        body = json.loads(payload)
        self.calls.append(('text', body))
        return json.dumps({'translatedText': body['q'].strip()}).encode()


@pytest.fixture
def local_ready(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    profiles = ProfileStore(root / 'api-connections.json')
    profile = profiles.save(ProviderProfile('local-test', 'Synthetic local translator',
        'libretranslate-local', 'http://127.0.0.1:55123', 'synthetic', ('translation',), local=True))
    transport = LocalTransport()
    service = TranslationService(root, profiles=profiles,
        gateway=ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), transport=transport))
    service.refresh_languages(profile, approval=language_approval(profile))
    return service, profile, None, transport


@pytest.fixture(params=['ready', 'advanced_ready', 'local_ready'], ids=['basic-v2', 'advanced-v3', 'local'])
def trimmed(request, monkeypatch):
    values = request.getfixturevalue(request.param)
    service, profile, _, transport = values[1:5] if request.param == 'advanced_ready' else values
    if request.param != 'local_ready':
        original = transport.post

        def post(selected, route, payload, headers, **kwargs):
            body = json.loads(payload)
            response = json.loads(original(selected, route, payload, headers, **kwargs))
            if selected.provider == 'google-translation-v2':
                response['data']['translations'][0]['translatedText'] = body['q'].strip()
            else:
                response['translations'][0]['translatedText'] = body['contents'][0].strip()
            return json.dumps(response).encode()

        monkeypatch.setattr(transport, 'post', post)
    return service, profile, transport


def submit(service, profile, value, *, document=None):
    budget = 0 if profile.local else 100
    approval = translation_approval(profile, value, 'en', 'uk', budget, structure=document)
    return service.submit(profile, value, 'en', 'uk', approval=approval, structure=document)


def assert_export(service, identity, destination, expected):
    before = service.jobs.path(identity).read_bytes()
    service.export(identity, destination)
    assert (destination / 'translated.txt').read_bytes() == expected.encode()
    job = service.jobs.load(identity)
    narration = NarrationDraft.from_dict(json.loads((destination / 'translation.narration.json').read_bytes()),
        source_text=job['source_text'], source_id='translation-source:' + job['source_sha256'])
    assert narration.text == expected
    report = json.loads((destination / 'translation-provenance.json').read_bytes())
    assert report['chunk_join_policy'] == (
        'restore missing source whitespace at artificial chunk seams; stored receipts unchanged')
    assert all(sha256((destination / name).read_bytes()).hexdigest() == digest
               for name, digest in report['files'].items())
    if job.get('structure') is not None:
        documents = json.loads((destination / 'structured-translation.json').read_bytes())['documents']
        joined = '\n\n'.join(''.join(section['translated'] for section in item['sections']) for item in documents)
        assert joined == expected
    assert service.jobs.path(identity).read_bytes() == before
    return job


def test_complete_saved_job_exports_missing_separator_without_rewriting_receipts(trimmed, tmp_path):
    service, profile, transport = trimmed
    identity = submit(service, profile, LONG_TEXT)
    assert service.resume(identity)['status'] == 'complete'
    saved = service.jobs.load(identity)
    parts, mask = state.job_parts(saved)
    assert sum(mask) == 2 and 'HelloHello' in ''.join(row['text'] for row in saved['receipts'])
    assert [row['text'] for row in saved['receipts']] == [part.strip() for part in parts]
    calls = len(text_calls(transport))
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    exported = assert_export(reopened, identity, tmp_path / 'complete-export', LONG_TEXT)
    assert exported == saved and len(text_calls(transport)) == calls == 2
    assert state.rendered_translation(exported) == LONG_TEXT


def test_resume_preserves_accepted_prefix_and_does_not_repeat_provider_calls(trimmed, tmp_path):
    service, profile, transport = trimmed
    original = LONG_TEXT * 2
    identity = submit(service, profile, original)
    stop = Event()
    summary = service.resume(identity, cancelled=stop.is_set,
        progress=lambda done, *args: stop.set() if done == 2 else None)
    assert summary['status'] == 'paused' and len(text_calls(transport)) == 2
    saved = service.jobs.load(identity)
    accepted = deepcopy(saved['receipts'])
    checkpoint = service.jobs.path(identity).read_bytes()
    parts, mask = state.job_parts(saved)
    prefix = state.rendered_translation(saved)
    assert prefix == ''.join(parts[:2]).rstrip()
    assert service.jobs.path(identity).read_bytes() == checkpoint
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = assert_export(reopened, identity, tmp_path / 'resumed-export', original)
    assert complete['receipts'][:2] == accepted
    assert len(text_calls(transport)) == sum(mask)


def test_structured_join_retains_markdown_literals_and_exact_source_sections(trimmed, tmp_path):
    service, profile, transport = trimmed
    source = '# Title\r\n\r\n' + LONG_TEXT + '\r\n\r\n```text\nKEEP_THIS(17)\n```\nTail.'
    document = structure.capture_text(source, markdown=True)
    identity = submit(service, profile, source, document=document)
    service.resume(identity)
    saved = assert_export(service, identity, tmp_path / 'structured-export', source)
    result = structure.section_results(document, saved['receipts'])
    for item in result:
        for section in item['sections']:
            if section['kind'] == 'literal':
                assert section['translated'] == section['text']
    rendered = (tmp_path / 'structured-export' / 'structured-bilingual.html').read_text()
    assert '<p>' + LONG_TEXT + '</p>' in rendered and 'HelloHello' not in rendered
    assert saved['structure'] == document


@pytest.mark.parametrize('separator', [' ', '\t', '\r\n', '\u00a0', '\u2028', '\t\r\n  '])
def test_join_uses_exact_missing_source_whitespace(separator):
    assert structure.join_translation_chunks(('Left' + separator, 'Right'), ('Ліворуч', 'Праворуч')) == (
        'Ліворуч' + separator + 'Праворуч')


@pytest.mark.parametrize('translated', [('Left ', 'Right'), ('Left', '\tRight'), ('Left\n', '\nRight')])
def test_existing_provider_whitespace_is_never_changed_or_duplicated(translated):
    assert structure.join_translation_chunks(('Left ', 'Right'), translated) == ''.join(translated)


def test_unbroken_source_token_and_explicit_section_boundary_are_not_new_separators():
    assert structure.join_translation_chunks(('abc', 'def'), ('ABC', 'DEF')) == 'ABCDEF'
    assert structure.join_translation_chunks(('Left ', 'Right'), ('Left', 'Right'), boundaries={1}) == 'LeftRight'


def test_structured_sections_are_not_mistaken_for_artificial_chunk_seams():
    document = structure.capture_text('Left Right')
    item = document['documents'][0]
    item['sections'] = [dict(kind='paragraph', level=0, text=text, origin=None) for text in ('Left ', 'Right')]
    parts, _ = structure.parts_and_mask('Left Right', document)
    rows = [dict(index=i, source_sha256=state.text_hash(part), text=part.strip(),
                 translation_sha256=state.text_hash(part.strip()), detected_source=None,
                 operation_id=f'job_{i}', request_hash='a'*64, response_sha256='b'*64)
            for i, part in enumerate(parts)]
    job = dict(source_text='Left Right', structure=document, receipts=rows,
               profile={'provider': 'libretranslate-local'}, schema=state.LOCAL_SCHEMA)
    assert state.rendered_translation(job) == 'LeftRight'
    assert ''.join(section['translated'] for section in structure.section_results(document, rows)[0]['sections']) == 'LeftRight'


def test_accepted_prefix_preserves_literal_separator_between_documents(local_ready, tmp_path):
    service, profile, _, transport = local_ready
    document = structure.capture_text(LONG_TEXT, title='First')
    document['documents'].extend(structure.capture_text(LONG_TEXT, title='Second')['documents'])
    original = structure.source_text(document)
    identity = submit(service, profile, original, document=document)
    empty = service.jobs.load(identity)
    assert state.rendered_translation(empty) == '' and not text_calls(transport)
    stop = Event()
    service.resume(identity, cancelled=stop.is_set,
        progress=lambda done, *args: stop.set() if done == 3 else None)
    saved = service.jobs.load(identity)
    assert saved['receipts'][2]['text'] == '\n\n' and saved['receipts'][2]['operation_id'] is None
    assert state.rendered_translation(saved) == LONG_TEXT + '\n\n'
    accepted = deepcopy(saved['receipts'])
    service.resume(identity)
    complete = assert_export(service, identity, tmp_path / 'two-documents', original)
    assert complete['receipts'][:3] == accepted and len(text_calls(transport)) == 4


def test_added_separator_counts_toward_output_budget_and_cancellation(monkeypatch):
    monkeypatch.setattr(state, 'MAX_OUTPUT_CHARACTERS', 4)
    with pytest.raises(ValueError, match='storage budget'):
        structure.join_translation_chunks(('ab ', 'cd'), ('AB', 'CD'))
    assert structure.join_translation_chunks(('ab', 'cd'), ('AB', 'CD')) == 'ABCD'
    with pytest.raises(InterruptedError):
        structure.join_translation_chunks(('ab ', 'cd'), ('AB', 'CD'), cancelled=lambda: True)


def test_added_separators_count_across_multiple_sections(monkeypatch):
    document = structure.capture_text('ab cdef gh')
    document['documents'][0]['sections'] = [dict(kind='paragraph', level=0, text=text, origin=None)
                                          for text in ('ab cd', 'ef gh')]
    splitter = lambda value: (value[:3], value[3:])
    parts = ('ab ', 'cd', 'ef ', 'gh')
    rows = [dict(index=i, source_sha256=state.text_hash(part), text=part.strip().upper(),
                 translation_sha256=state.text_hash(part.strip().upper())) for i, part in enumerate(parts)]
    monkeypatch.setattr(state, 'MAX_OUTPUT_CHARACTERS', 9)
    with pytest.raises(ValueError, match='storage budget'):
        structure.section_results(document, rows, splitter=splitter)


def test_saved_job_ui_uses_the_same_accepted_prefix(local_ready, ui_controls):
    service, profile, _, transport = local_ready
    identity = submit(service, profile, LONG_TEXT * 2)
    stop = Event()
    service.resume(identity, cancelled=stop.is_set,
        progress=lambda done, *args: stop.set() if done == 2 else None)
    job = service.jobs.load(identity)
    checkpoint = service.jobs.path(identity).read_bytes()
    ui_controls.service.jobs.load.return_value = job
    ui_controls.jobs(None)
    ui_controls.result_view.ChangeValue.assert_called_once_with(state.rendered_translation(job))
    assert 'HelloHello' not in ui_controls.result_view.ChangeValue.call_args.args[0]
    assert service.jobs.path(identity).read_bytes() == checkpoint and len(text_calls(transport)) == 2


@pytest.mark.parametrize('schema', [state.HYMT_SCHEMA, 'carr-translation-job/7', state.LOCAL_SCHEMA],
                         ids=['hy-schema6', 'composed-hy-schema7', 'historical-hy-schema4'])
def test_hy_rendering_uses_saved_schema_for_prefix_resume_and_export(local_ready, tmp_path, schema):
    historical = schema == state.LOCAL_SCHEMA
    service, profile, _, transport = local_ready
    profile = service.profiles.save(replace(profile, model=state.HYMT_MODEL))
    service.refresh_languages(profile, approval=language_approval(profile))
    document = structure.capture_text(LONG_TEXT, title='First')
    document['documents'].extend(structure.capture_text(LONG_TEXT, title='Second')['documents'])
    original = structure.source_text(document)
    identity = submit(service, profile, original, document=document)
    queued = service.jobs.load(identity)
    assert queued['schema'] == state.HYMT_SCHEMA and queued['receipts'] == []
    if schema != state.HYMT_SCHEMA:
        # Construct a valid historical checkpoint before any provider call. Its
        # schema owns the original requests even though the saved model label
        # now selects a different policy for newly approved jobs.
        queued['schema'] = schema
        parts, mask = state.job_parts(queued)
        requests = [translation_request(profile, part, 'en', 'uk').fingerprint(profile)
                    for part, remote in zip(parts, mask) if remote]
        queued['approval']['request_hashes'] = requests
        queued['approval']['max_calls'] = len(requests)
        queued['allocations'] = state.allocations(parts, 0, mask=mask)
        service.jobs.save(queued)
    expected_schema = schema
    parts, mask = state.job_parts(service.jobs.load(identity))
    assert sum(mask) == 4 if historical else sum(mask) > 4
    stop = Event()
    assert service.resume(identity, cancelled=stop.is_set,
        progress=lambda done, *args: stop.set() if done == 2 else None)['status'] == 'paused'
    saved = service.jobs.load(identity)
    accepted = deepcopy(saved['receipts'])
    checkpoint = service.jobs.path(identity).read_bytes()
    expected_prefix = ''.join(parts[:2])
    if historical:
        expected_prefix = expected_prefix.rstrip()
    assert state.rendered_translation(saved) == expected_prefix
    assert service.jobs.path(identity).read_bytes() == checkpoint
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    assert reopened.resume(identity)['status'] == 'complete'
    complete = assert_export(reopened, identity, tmp_path / 'hy-export', original)
    assert complete['schema'] == expected_schema and complete['receipts'][:2] == accepted
    assert complete['approval'] == queued['approval']
    assert len(text_calls(transport)) == sum(mask)
    actual_sections = structure.section_results(document, complete['receipts'], splitter=state.job_splitter(complete))
    assert '\n\n'.join(''.join(section['translated'] for section in item['sections'])
                       for item in actual_sections) == original


@pytest.mark.parametrize('delta', [-1, 0], ids=['seam-overflow', 'exact-limit'])
@pytest.mark.parametrize('pause', [False, True], ids=['continuous', 'reopened-prefix'])
def test_service_counts_derivative_seam_before_accepting_receipt(trimmed, tmp_path, monkeypatch, delta, pause):
    from carr_library.assistant import translation as service_module
    from carr_library.providers import ProviderError

    service, profile, transport = trimmed
    limit = len(LONG_TEXT) + delta
    monkeypatch.setattr(state, 'MAX_OUTPUT_CHARACTERS', limit)
    monkeypatch.setattr(service_module, 'MAX_OUTPUT_CHARACTERS', limit)
    identity = submit(service, profile, LONG_TEXT)
    initial = service.jobs.load(identity)
    parts, mask = state.job_parts(initial)
    assert sum(mask) == len(parts) == 2
    assert sum(len(part.strip()) for part in parts) == len(LONG_TEXT) - 1
    prefix = None
    if pause:
        stop = Event()
        assert service.resume(identity, cancelled=stop.is_set,
            progress=lambda done, *args: stop.set() if done == 1 else None)['status'] == 'paused'
        prefix = deepcopy(service.jobs.load(identity)['receipts'])
        assert len(prefix) == len(text_calls(transport)) == 1
        service = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)

    if delta == 0:
        assert service.resume(identity)['status'] == 'complete'
        saved = assert_export(service, identity, tmp_path / 'exact-limit', LONG_TEXT)
        assert len(state.rendered_translation(saved)) == limit
        assert len(text_calls(transport)) == 2
        if prefix is not None:
            assert saved['receipts'][:1] == prefix
        return

    with pytest.raises(ValueError, match='storage budget'):
        service.resume(identity)
    saved = service.jobs.load(identity)
    assert saved['status'] == 'attention'
    assert saved['source_text'] == initial['source_text'] == LONG_TEXT
    assert saved['source_sha256'] == initial['source_sha256']
    assert len(saved['receipts']) == 1
    assert saved['pending'] == {'index': 1, 'operation_id': identity + '_1'}
    if prefix is not None:
        assert saved['receipts'] == prefix
    assert state.rendered_translation(saved) == parts[0].strip()
    checkpoint = service.jobs.path(identity).read_bytes()
    assert len(text_calls(transport)) == 2
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    with pytest.raises(ProviderError, match='unresolved|missing'):
        reopened.resume(identity)
    assert len(text_calls(transport)) == 2
    assert reopened.jobs.path(identity).read_bytes() == checkpoint


@pytest.mark.parametrize('delta', [-1, 0], ids=['seam-overflow', 'exact-limit'])
@pytest.mark.parametrize('pause', [False, True], ids=['complete', 'paused-prefix'])
def test_checkpoint_validation_counts_assembled_seams(trimmed, monkeypatch, delta, pause):
    service, profile, transport = trimmed
    source = LONG_TEXT * 2 if pause else LONG_TEXT
    identity = submit(service, profile, source)
    stop = Event()
    result = service.resume(identity, cancelled=stop.is_set,
        progress=lambda done, *args: stop.set() if pause and done == 2 else None)
    assert result['status'] == ('paused' if pause else 'complete')
    saved = service.jobs.load(identity)
    assert len(saved['receipts']) == 2
    assembled = state.rendered_translation(saved)
    raw_size = sum(len(row['text']) for row in saved['receipts'])
    assert raw_size < len(assembled)
    limit = len(assembled) + delta
    assert raw_size <= limit
    path = service.jobs.path(identity)
    before = path.read_bytes()
    calls = len(text_calls(transport))
    ledger = service.gateway.ledger.report(identity)
    monkeypatch.setattr(state, 'MAX_OUTPUT_CHARACTERS', limit)
    if delta < 0:
        with pytest.raises(ValueError, match='storage budget'):
            state.validate_translation_job(saved, identity=identity)
        with pytest.raises(ValueError, match='storage budget'):
            state.validate_state_document(path.name, before)
        with pytest.raises(ValueError, match='storage budget'):
            service.jobs.load(identity)
    else:
        assert state.validate_translation_job(saved, identity=identity) == saved
        assert state.validate_state_document(path.name, before) == saved
        assert service.jobs.load(identity) == saved
        assert state.rendered_translation(saved) == assembled
    assert path.read_bytes() == before
    assert service.gateway.ledger.report(identity) == ledger
    assert len(text_calls(transport)) == calls
