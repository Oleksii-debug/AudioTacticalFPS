"""Canonical compound reading actions, exact maps and passive durable recovery."""
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
import json
import shutil
from threading import Event

import pytest

from carr_library.reader.narration import (
    DIRECTORY, MAX_HISTORY, NarrationChange, NarrationStore, PronunciationRule,
    changed_spans, decode_project, encode_project, new_project, redo, revise,
    revise_changes, source_spans, undo,
)
from carr_library.reader.speech_normalization import SpeechOptions
from carr_library.ui.narration_editor import NarrationController
from carr_library.ui import speech_preparation as preparation


def packed(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


def replacement(text, before, after):
    start = text.index(before)
    return NarrationChange(start, start + len(before), before, after)


def two_changes(project):
    return (replacement(project.current_text, '12', 'twelve'),
            replacement(project.current_text, '34', 'thirty-four'))


def exact_intervals(project):
    return [(a, b, c, d) for kind, a, b, c, d in source_spans(project) if kind == 'unchanged']


def test_one_compound_revision_preserves_exact_unicode_interior_and_whole_undo():
    source = '😀 12\r\nКиїв — čítanie.\r\n34 kg.'
    original = new_project(source)
    changed = revise_changes(original, two_changes(original))
    assert len(changed.revisions) == 2 and changed.revisions[1].number == 1
    assert changed.current_text == source.replace('12', 'twelve').replace('34', 'thirty-four')
    assert (changed.original_text, changed.original_sha256) == (source, sha256(source.encode()).hexdigest())
    for left, right, first, last in exact_intervals(changed):
        assert source[left:right] == changed.current_text[first:last]
    middle = '\r\nКиїв — čítanie.\r\n'
    start = source.index(middle)
    current = changed.current_text.index(middle)
    assert (start, start + len(middle), current, current + len(middle)) in exact_intervals(changed)
    assert len(changed_spans(changed)) == 2
    assert undo(changed).current_text == source
    assert redo(undo(changed)) == changed
    assert encode_project(decode_project(encode_project(changed))) == encode_project(changed)


def test_compound_branch_after_undo_retains_unique_revisions_and_discards_old_redo():
    original = new_project('12 middle 34')
    first = revise_changes(original, two_changes(original))
    second = revise(first, first.current_text + ' later')
    fork = revise_changes(undo(second), (replacement(first.current_text, 'middle', 'centre'),))
    assert [row.number for row in fork.revisions] == [0, 1, 3]
    assert fork.current_text == 'twelve centre thirty-four'
    assert fork.revisions[1].changes == first.revisions[1].changes
    with pytest.raises(ValueError, match='no later'):
        redo(fork)
    assert source_spans(decode_project(encode_project(fork))) == source_spans(fork)


def test_whole_delete_then_insert_is_derivative_and_reversible():
    original = new_project('Оригінал 😀')
    deleted = revise_changes(original, (NarrationChange(0, len(original.current_text),
                                                       original.current_text, ''),))
    assert deleted.current_text == ''
    assert source_spans(deleted) == (('derived', 0, len(original.original_text), 0, 0),)
    inserted = revise_changes(deleted, (NarrationChange(0, 0, '', 'Nová kópia'),))
    assert inserted.current_text == 'Nová kópia'
    assert not exact_intervals(inserted)
    assert redo(undo(inserted)) == inserted
    assert undo(inserted) == replace(deleted, revisions=inserted.revisions)
    assert decode_project(encode_project(inserted)) == inserted


def test_insertion_inside_an_earlier_derived_span_never_reclaims_exactness():
    original = new_project('prefix 12 suffix')
    manual = revise(original, 'prefix manual suffix')
    insertion = manual.current_text.index('manual') + 2
    changed = revise_changes(manual, (NarrationChange(insertion, insertion, '', '😀'),))
    assert changed.current_text == 'prefix ma😀nual suffix'
    assert all(not first <= insertion < last for _, _, first, last in exact_intervals(changed))
    assert undo(changed) == replace(manual, revisions=changed.revisions)
    assert source_spans(decode_project(encode_project(changed))) == source_spans(changed)


def old_wire(version):
    source = 'Exact\r\nКиїв 😀'
    value = dict(kind='carr-reading-copy', version=version, id='a' * 32,
        title='Golden old reading', original_text=source,
        original_sha256=sha256(source.encode()).hexdigest(), source_location=None,
        revisions=[dict(number=0, text=source, label='Original text',
                        created_at='2026-11-28T12:00:00.000000Z')],
        cursor=0, rules=[], original_path=None)
    if version == 3:
        value['rules'] = [dict(written='Київ', spoken='Kyiv', language='uk',
            voice_id='sapi5:explicit', regex=False, ignore_case=False, language_scope=True)]
    if version == 4:
        value['legacy_origin'] = dict(kind='canonical-reading-copy-origin',
            archive_sha256='b' * 64, selected_revision=0,
            selected_sha256=value['original_sha256'], source_anchor=None)
    return value


@pytest.mark.parametrize('version', [2, 3, 4])
def test_exact_old_wire_bytes_roundtrip_without_unversioned_change_fields(version):
    raw = packed(old_wire(version))
    project = decode_project(raw)
    assert encode_project(project) == raw
    assert all(row.changes is None for row in project.revisions)
    assert 'changes' not in json.loads(raw)['revisions'][0]


@pytest.mark.parametrize('version', [1, 2, 3, 4])
def test_old_schema_cannot_smuggle_compound_metadata(version):
    value = old_wire(max(2, version))
    value['version'] = version
    if version == 1:
        del value['original_path']
    value['revisions'][0]['changes'] = None
    with pytest.raises(ValueError, match='versioned fields'):
        decode_project(packed(value))


@pytest.mark.parametrize('damage', [
    'before', 'after', 'overlap', 'backwards', 'bool-coordinate', 'extra-change',
    'missing-change', 'empty-list', 'not-list', 'original-changes', 'removed-all',
    'wrong-snapshot', 'extra-revision', 'unknown-version',
])
def test_malformed_compound_history_is_refused_without_replacing_saved_bytes(tmp_path, damage):
    project = new_project('12 middle 34')
    project = revise_changes(project, two_changes(project))
    store = NarrationStore(tmp_path)
    digest = store.save(project)
    path = tmp_path / DIRECTORY / (project.id + '.json')
    saved = path.read_bytes()
    value = json.loads(saved)
    row = value['revisions'][1]
    if damage == 'before':
        row['changes'][0]['before'] = '99'
    elif damage == 'after':
        row['changes'][0]['after'] = 'different'
    elif damage == 'overlap':
        row['changes'][1]['start'] = row['changes'][0]['start']
    elif damage == 'backwards':
        row['changes'].reverse()
    elif damage == 'bool-coordinate':
        row['changes'][0]['start'] = False
    elif damage == 'extra-change':
        row['changes'][0]['source_authority'] = True
    elif damage == 'missing-change':
        del row['changes'][0]['before']
    elif damage == 'empty-list':
        row['changes'] = []
    elif damage == 'not-list':
        row['changes'] = {}
    elif damage == 'original-changes':
        value['revisions'][0]['changes'] = deepcopy(row['changes'])
    elif damage == 'removed-all':
        row['changes'] = None
    elif damage == 'wrong-snapshot':
        row['text'] += ' injected'
    elif damage == 'extra-revision':
        row['unexpected'] = True
    else:
        value['version'] = 6
    with pytest.raises(ValueError):
        decode_project(packed(value))
    assert path.read_bytes() == saved
    assert store.load(project.id) == (project, digest)


def test_history_capacity_refusal_is_atomic_for_actual_controller_and_saved_project(tmp_path):
    project = new_project('12 original 34')
    for index in range(MAX_HISTORY - 1):
        project = revise(project, f'12 revision {index} 34')
    store = NarrationStore(tmp_path)
    digest = store.save(project)
    controller = NarrationController(store, project, expected_digest=digest)
    before = encode_project(project)
    with pytest.raises(ValueError, match='50-revision'):
        controller.apply_changes(two_changes(project), label='Must not fit')
    assert controller.project is project and controller.pending_text == project.current_text
    assert (tmp_path / DIRECTORY / (project.id + '.json')).read_bytes() == before


def test_aggregate_change_limit_covers_separate_compound_revisions():
    project = new_project('0 ' * 5001)
    first = tuple(NarrationChange(index * 2, index * 2 + 1, '0', 'A') for index in range(3000))
    project = revise_changes(project, first)
    next_changes = tuple(NarrationChange(index * 2, index * 2 + 1, '0', 'B')
                         for index in range(3000, 5001))
    before = encode_project(project)
    with pytest.raises(ValueError, match='aggregate metadata'):
        revise_changes(project, next_changes)
    assert encode_project(project) == before


def test_preparation_keeps_manual_and_pronunciation_changes_and_binds_context(tmp_path):
    original = new_project('12 middle 34')
    project = revise(original, '15 middle 34', label='Reviewed pronunciation')
    controller = NarrationController(NarrationStore(tmp_path), project)
    snapshot = preparation.capture_speech(controller, (0, 0), language='en', voice_id='sapi5:one')
    proposal = preparation.prepare_selection(snapshot, (0, len(snapshot.text)),
        SpeechOptions(mode='speech', locale='en-US', numbers=True))
    assert proposal.result.text == '15 middle thirty-four'
    for key, value in (('language', 'sk'), ('voice_id', 'sapi5:two'), ('selection', (1, 3))):
        current = preparation.capture_speech(controller,
            value if key == 'selection' else (0, 0),
            language=value if key == 'language' else 'en',
            voice_id=value if key == 'voice_id' else 'sapi5:one')
        with pytest.raises(ValueError, match='changed'):
            preparation.apply_speech(controller, proposal, current)
        assert controller.project is project
    assert preparation.apply_speech(controller, proposal, snapshot)
    assert controller.pending_text == '15 middle thirty-four'
    assert controller.project.original_text == original.original_text
    assert len(controller.project.revisions) == 3


@pytest.mark.parametrize('mode', ['cancel', 'deadline'])
def test_post_parser_protection_still_obeys_one_complete_preview_budget(tmp_path, monkeypatch, mode):
    project = revise(new_project('12 middle 34'), '15 middle 34')
    controller = NarrationController(NarrationStore(tmp_path), project)
    snapshot = preparation.capture_speech(controller, (0, 0))
    cancelled = Event()
    clock = [100.0]
    original = preparation.prepare_speech
    def actual_parser(*args, **kwargs):
        result = original(*args, **kwargs)
        if mode == 'cancel':
            cancelled.set()
        else:
            clock[0] += 3.0
        return result
    monkeypatch.setattr(preparation, 'prepare_speech', actual_parser)
    monkeypatch.setattr(preparation, 'perf_counter', lambda: clock[0])
    with pytest.raises(InterruptedError if mode == 'cancel' else TimeoutError):
        preparation.prepare_selection(snapshot, (0, len(snapshot.text)),
            SpeechOptions(mode='speech', locale='en-US', numbers=True),
            cancelled=cancelled.is_set, timeout=2.0)
    assert controller.project is project and controller.pending_text == project.current_text


def test_real_source_bound_v5_saved_and_recovery_draft_survive_passive_full_restore(tmp_path, monkeypatch):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup, verify_backup
    from carr_library.reader.reading_desk import ReadingDesk

    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Compound reading source')
    source = '😀 12\r\nКиїв — čítanie.\r\n34 kg.'
    book = app.add_text(workspace, 'Exact retained source', source)
    page = ReadingDesk(app, workspace, book['edition']).page(1)
    project = new_project(page.raw_text, source_location=page.location)
    project = revise_changes(project, two_changes(project))
    store = NarrationStore(app.root)
    store.save(project)
    draft = revise_changes(project, (replacement(project.current_text, 'kg.', 'kilograms.'),))
    store.save(draft, draft=True)
    names = (project.id + '.json', project.id + '.draft.json')
    saved = {name: (app.root / DIRECTORY / name).read_bytes() for name in names}
    folder = tmp_path / 'backup'
    digest = app.backup(folder)
    verify_backup(folder, digest)
    shutil.rmtree(app.root)
    def forbidden(*args, **kwargs):
        raise AssertionError('Passive reading recovery activated speech or playback.')
    with monkeypatch.context() as scoped:
        scoped.setattr('carr_library.audio.player.WavePlayer', forbidden)
        scoped.setattr('carr_library.reader.live_speech.SpeechSession', forbidden)
        root = restore_backup(folder, tmp_path / 'restored', digest)
        restored_store = NarrationStore(root)
        reopened = restored_store.load(project.id)[0]
        recovered = restored_store.load(project.id, draft=True)[0]
    assert reopened == project and recovered == draft
    assert {name: (root / DIRECTORY / name).read_bytes() for name in names} == saved
    assert source_spans(reopened) == source_spans(project)
    assert source_spans(recovered) == source_spans(draft)
    assert redo(undo(recovered)) == recovered
    restored_app = LibraryApp(root)
    restored_page = ReadingDesk(restored_app, workspace, book['edition']).page(1)
    assert restored_page.raw_text == source and restored_page.location == page.location
    assert 'not a verified quotation' in reopened.provenance
