"""Stop during real checkpoint preparation without replaying accepted calls.

Existing synthetic provider fixture; real jobs, locks, ledger, source sections
and receipt accounting. No model or remote service is exercised.
"""
from copy import deepcopy
from threading import Event

from carr_library.assistant import translation, translation_state, translation_structure
from carr_library.assistant.translation import translation_approval
from tests.assistant.test_translation import ready, submit, text_calls


def test_stop_during_section_inventory_settles_before_further_sections(ready, monkeypatch):
    service, profile, _, transport = ready
    source = '\n\n'.join('Source paragraph number ' + str(i) + '.' for i in range(12))
    document = translation_structure.capture_text(source)
    permit = translation_approval(profile, source, 'en', 'uk', 2_000_000, structure=document)
    identity = service.submit(profile, source, 'en', 'uk', approval=permit, structure=document)
    before = service.jobs.load(identity)
    stop, visited, inside = Event(), [], False
    boundaries = translation.job_section_boundaries
    section_parts = translation_structure.section_parts

    def observe_section(section, *, splitter=None):
        if inside:
            visited.append(section['text'])
            stop.set()  # A user Stop arrives after the first real section.
        return section_parts(section, splitter=splitter)

    def observe_inventory(job, **options):
        nonlocal inside
        inside = True
        try:
            return boundaries(job, **options)
        finally:
            inside = False

    with monkeypatch.context() as patch:
        patch.setattr(translation, 'job_section_boundaries', observe_inventory)
        patch.setattr(translation_structure, 'section_parts', observe_section)
        summary = service.resume(identity, cancelled=stop.is_set)

    assert len(visited) == 1, 'Stop must prevent the next source section from being counted.'
    assert summary['status'] == 'paused' and not text_calls(transport)
    saved = service.jobs.load(identity)
    assert saved['pending'] is None and saved['receipts'] == before['receipts'] == []
    assert saved['approval'] == before['approval'] and saved['structure'] == before['structure']
    stop.clear()
    assert service.resume(identity, cancelled=stop.is_set)['status'] == 'complete'
    assert len(text_calls(transport)) == before['approval']['max_calls']


def test_stop_during_accepted_prefix_preserves_receipts_and_no_rebilling(ready, monkeypatch):
    service, profile, _, transport = ready
    identity = submit(service, profile, 'A complete source paragraph. ' * 1400)
    stop = Event()
    first = service.resume(identity, cancelled=stop.is_set,
        progress=lambda done, *_: stop.set() if done == 3 else None)
    assert first['status'] == 'paused' and first['completed'] == 3
    before = service.jobs.load(identity)
    receipts = deepcopy(before['receipts'])
    ledger = service.gateway.ledger.report(identity)
    calls = len(text_calls(transport))
    stop.clear()
    visited = []
    increment = translation.output_increment

    def observe_prefix(parts, existing, index, result, boundaries):
        visited.append(index)
        stop.set()  # Stop while accounting for the retained accepted prefix.
        return increment(parts, existing, index, result, boundaries)

    with monkeypatch.context() as patch:
        patch.setattr(translation, 'output_increment', observe_prefix)
        summary = service.resume(identity, cancelled=stop.is_set)

    assert visited == [0], 'Stop must prevent accounting for later accepted receipts.'
    assert summary['status'] == 'paused' and summary['completed'] == 3
    saved = service.jobs.load(identity)
    assert saved['receipts'] == receipts and saved['approval'] == before['approval']
    assert saved['pending'] is None and service.gateway.ledger.report(identity) == ledger
    assert len(text_calls(transport)) == calls
    stop.clear()
    assert service.resume(identity, cancelled=stop.is_set)['status'] == 'complete'
    final = service.jobs.load(identity)
    assert final['receipts'][:3] == receipts
    assert len(text_calls(transport)) == sum(translation_state.job_parts(final)[1])
