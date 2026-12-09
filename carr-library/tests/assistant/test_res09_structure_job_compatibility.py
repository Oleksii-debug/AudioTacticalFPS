"""Real saved jobs retain layout and historical chunk identities across upgrades."""
from copy import deepcopy
from threading import Event

import pytest

from carr_library.assistant.translation import TranslationService, translation_approval
from carr_library.assistant.translation_structure import capture_text, source_text
from tests.assistant.test_translation import ready, text_calls


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\u2029'])
def test_new_structured_job_preserves_terminal_layout_through_resume_and_export(
        ready, tmp_path, ending):
    service, profile, _, transport = ready
    original = 'First source.' + ending * 2 + 'Second source.' + ending
    structure = capture_text(original)
    approval = translation_approval(profile, original, 'en', 'uk', 1_000_000,
                                    structure=structure)
    identity = service.submit(profile, original, 'en', 'uk', approval=approval,
                              structure=structure)
    stop = Event()
    def progress(*args):
        if text_calls(transport):
            stop.set()
    assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    accepted = deepcopy(service.jobs.load(identity)['receipts'])
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    assert reopened.resume(identity)['status'] == 'complete'
    assert [row[2]['q'] for row in text_calls(transport)] == ['First source.', 'Second source.']
    saved = reopened.jobs.load(identity)
    assert saved['receipts'][:len(accepted)] == accepted
    assert saved['source_text'] == original and saved['structure'] == structure
    destination = tmp_path / 'new-structured-export'
    reopened.export(identity, destination)
    expected = 'ПЕРЕКЛАД: First source.' + ending * 2 + 'ПЕРЕКЛАД: Second source.' + ending
    assert (destination / 'original.txt').read_bytes() == original.encode('utf-8')
    assert (destination / 'translated.txt').read_bytes() == expected.encode('utf-8')


@pytest.mark.parametrize('ending', ['\n', '\r', '\r\n'])
def test_saved_legacy_paragraph_chunks_are_not_recaptured_during_resume(ready, tmp_path, ending):
    service, profile, _, transport = ready
    first, second = 'First legacy source.' + ending, 'Second legacy source.' + ending
    structure = capture_text('First legacy source.')
    sections = structure['documents'][0]['sections']
    sections[0]['text'] = first
    sections.append(dict(kind='paragraph', level=0, text=second, origin=None))
    original = source_text(structure)
    approval = translation_approval(profile, original, 'en', 'uk', 1_000_000,
                                    structure=structure)
    identity = service.submit(profile, original, 'en', 'uk', approval=approval,
                              structure=structure)
    stop = Event()
    def progress(done, total, phase):
        if done == 1:
            stop.set()
    assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    paused = service.jobs.load(identity)
    assert len(paused['receipts']) == 1 and paused['receipts'][0]['index'] == 0
    reopened = TranslationService(service.root, gateway=service.gateway, profiles=service.profiles)
    assert reopened.resume(identity)['status'] == 'complete'
    finished = reopened.jobs.load(identity)
    assert finished['structure'] == structure and len(finished['receipts']) == 2
    assert finished['receipts'][0] == paused['receipts'][0]
    assert [row[2]['q'] for row in text_calls(transport)] == [first, second]
    destination = tmp_path / 'legacy-structured-export'
    reopened.export(identity, destination)
    assert (destination / 'original.txt').read_bytes() == original.encode('utf-8')
    assert (destination / 'translated.txt').read_bytes() == (
        'ПЕРЕКЛАД: ' + first + 'ПЕРЕКЛАД: ' + second).encode('utf-8')
