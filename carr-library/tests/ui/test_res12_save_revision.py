"""Pure revision observations protect real drafts from the last reentrant callback.

Native controls are headless in the adapter checks below. These cases do not
claim native event delivery, and revision=None retains its documented bounded
legacy contract. The draft and durable reading-copy stores are real.
"""
from types import SimpleNamespace

import pytest

from carr_library.reader.narration import NarrationStore, encode_project, new_project
from carr_library.ui.narration_editor import NarrationController
from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close
from tests.ui.test_desktop_evidence_jobs import evidence


class Draft:
    def __init__(self, root, title):
        root.mkdir(parents=True, exist_ok=True)
        self.controller = NarrationController(
            NarrationStore(root), new_project('Immutable ' + title, title=title))
        self.controller.save()
        self.edit_generation = 0
        self.hold = False
        self.replies = []
        self.writes = []

    def edit(self, text):
        self.edit_generation += 1
        self.controller.set_text(text)

    def dirty(self):
        return self.controller.dirty

    def revision(self):
        return (self.edit_generation, self.controller.saved_digest,
                self.controller.pending_text, encode_project(self.controller.project))

    def save(self, completed):
        self.controller.save()
        self.writes.append(self.controller.pending_text)
        if self.hold:
            self.replies.append(completed)
        else:
            completed(SaveResult(True))

    def acknowledge(self):
        assert len(self.replies) == 1
        self.replies.pop()(SaveResult(True))

    def stored(self):
        return self.controller.store.load(self.controller.project.id)[0]


def pending_close(tmp_path, *, observed=True):
    """One durable save is awaiting its real coordinator completion receipt."""
    first, second = (Draft(tmp_path / 'library', label) for label in ('First', 'Second'))
    first.edit('Confirmed first derivative')
    first.hold = True
    coordinator = SaveCoordinator()
    phase = SimpleNamespace(armed=False, reads=0, changed=False, mutate=lambda: None)
    owner = SimpleNamespace()
    summaries, posted, closed, reports, focused = [], [], [], [], []

    def first_dirty():
        if phase.armed:
            phase.reads += 1
            if phase.reads == 2:
                phase.changed = True
                phase.mutate()
        return first.dirty()

    for key, draft, dirty in (('first', first, first_dirty), ('second', second, second.dirty)):
        options = {'revision': draft.revision} if observed else {}
        coordinator.register(key, key.title(), dirty=dirty, save=draft.save,
                             focus=lambda key=key: focused.append(key), **options)
    assert coordinator.save_all(summaries.append)
    assert coordinator.busy and not summaries
    assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                       report=reports.append, alive=lambda: True, post=posted.append)
    return SimpleNamespace(first=first, second=second, coordinator=coordinator, phase=phase,
                           owner=owner, summaries=summaries, posted=posted, closed=closed,
                           reports=reports, focused=focused)


@pytest.mark.parametrize('boundary', ['finish', 'deferred-close'])
@pytest.mark.parametrize('undo', [False, True], ids=['retained-edit', 'edit-and-undo'])
def test_last_reverse_edit_retains_real_draft_and_allows_next_explicit_save(tmp_path, boundary, undo):
    case = pending_close(tmp_path)
    baseline = case.second.stored()

    def mutate():
        case.second.edit('Newer unsaved reading derivative')
        if undo:
            case.second.edit(baseline.current_text)

    case.phase.mutate = mutate
    if boundary == 'finish':
        case.phase.armed = True
        case.first.acknowledge()
        assert not case.summaries[0].complete and not case.posted
        assert any(label == 'Second' for label, _ in case.summaries[0].remaining)
        assert case.focused == ['second']
    else:
        case.first.acknowledge()
        assert case.summaries[0].complete and len(case.posted) == 1
        case.phase.armed = True
        case.posted.pop()()
        assert 'newer unsaved changes' in case.reports[-1]
    assert case.phase.changed and case.phase.reads == 2
    assert case.second.dirty() is (not undo)
    assert case.second.edit_generation == (2 if undo else 1)
    assert case.second.stored() == baseline
    assert case.second.controller.project.original_text == 'Immutable Second'
    assert case.first.stored().current_text == 'Confirmed first derivative'
    assert case.first.writes == ['Confirmed first derivative'] and not case.second.writes
    assert not case.closed and not case.coordinator.busy and not case.owner._save_close_pending
    assert case.summaries[0].saved == ('First',)

    # A new explicit generation may commit the retained draft and legitimately
    # close. An earlier unstable observation must not permanently poison it.
    case.phase.armed = False
    case.second.edit('Explicitly saved next generation')
    case.second.hold = True
    newer = []
    assert case.coordinator.save_all(newer.append)
    assert defer_close(case.owner, case.coordinator, close=lambda: case.closed.append(True),
                       report=case.reports.append, alive=lambda: True, post=case.posted.append)
    case.second.acknowledge()
    assert newer[0].complete and newer[0].saved == ('Second',)
    assert len(case.posted) == 1
    case.posted.pop()()
    assert case.closed == [True] and not case.second.dirty()
    assert case.second.stored().current_text == 'Explicitly saved next generation'
    assert case.second.controller.project.original_text == 'Immutable Second'
    assert case.second.writes == ['Explicitly saved next generation']


def test_legacy_registration_keeps_documented_bounded_observation_limit(tmp_path):
    # No revision keyword is used: this same reproduction runs against the
    # original coordinator. It documents the opt-in boundary, not safe closure.
    case = pending_close(tmp_path, observed=False)
    case.phase.mutate = lambda: case.second.edit('Legacy last-callback draft')
    case.first.acknowledge()
    assert case.summaries[0].complete
    case.phase.armed = True
    case.posted.pop()()
    assert case.phase.changed and case.second.dirty()
    assert case.second.controller.pending_text == 'Legacy last-callback draft'
    assert case.second.stored().current_text == 'Immutable Second'
    assert case.closed == [True]


@pytest.mark.parametrize('value', [None, False, 0, -21, 0.5, 'draft', b'draft',
                                  ('context', (1, True, None, b'\x00'))])
def test_equal_immutable_revision_snapshots_allow_clean_observation(value):
    coordinator = SaveCoordinator()
    reads, writes, summaries = [], [], []

    def revision():
        reads.append(True)
        # New tuple identity with the same immutable contents is still clean.
        return tuple(list(value)) if type(value) is tuple else value

    coordinator.register('clean', 'Clean', dirty=lambda: False,
                         save=lambda _: writes.append(True), revision=revision)
    assert not coordinator.has_unsaved()
    assert coordinator.save_all(summaries.append)
    assert summaries[0].complete and summaries[0].saved == ()
    assert reads and not writes and not coordinator.busy


class EqualityTrap:
    def __eq__(self, other):
        pytest.fail('A revision observation must never execute user equality')


class IntegerEqualityTrap(int):
    def __eq__(self, other):
        pytest.fail('An int subclass must not supply revision equality')


@pytest.mark.parametrize('value', [[], {}, ('nested', []), float('nan'),
                                  EqualityTrap(), IntegerEqualityTrap(1)],
                         ids=['list', 'dict', 'nested-list', 'nan', 'object-equality', 'int-subclass'])
@pytest.mark.parametrize('boundary', ['observation', 'saved-receipt'])
def test_unsafe_revision_values_fail_closed_without_losing_durable_receipt(tmp_path, value, boundary):
    coordinator = SaveCoordinator()
    draft = Draft(tmp_path / 'library', 'Draft')
    if boundary == 'saved-receipt':
        draft.edit('Durable reading derivative')
    coordinator.register('draft', 'Draft', dirty=draft.dirty, save=draft.save,
                         revision=lambda: value)
    if boundary == 'observation':
        with pytest.raises((TypeError, ValueError)):
            coordinator.has_unsaved()
        assert not draft.writes
    else:
        summaries = []
        assert coordinator.save_all(summaries.append)
        assert len(summaries) == 1 and not summaries[0].complete
        assert summaries[0].saved == ('Draft',)
        assert summaries[0].remaining and summaries[0].remaining[0][0] == 'Draft'
        assert draft.writes == ['Durable reading derivative']
        assert draft.stored().current_text == 'Durable reading derivative'
        assert not draft.dirty() and not coordinator.busy


@pytest.mark.parametrize(('before', 'after'), [(False, 0), (True, 1), (1, 1.0), ((0,), (False,))])
def test_revision_equality_keeps_scalar_types_distinct(before, after):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(value=before, reads=0)

    def first_dirty():
        state.reads += 1
        if state.reads == 2:
            state.value = after
        return False

    coordinator.register('first', 'First', dirty=first_dirty,
                         save=lambda _: pytest.fail('Observation cannot write'), revision=lambda: 'fixed')
    coordinator.register('later', 'Later', dirty=lambda: False,
                         save=lambda _: pytest.fail('Observation cannot write'), revision=lambda: state.value)
    assert coordinator.has_unsaved()
    assert state.reads == 2
    assert not coordinator.has_unsaved()


@pytest.mark.parametrize('error_type', [OSError, InterruptedError, ValueError])
@pytest.mark.parametrize('boundary', ['observation', 'capture', 'final-read'])
def test_revision_reader_failure_retains_first_error_and_confirmed_save(tmp_path, error_type, boundary):
    primary = error_type('cannot read draft revision')
    coordinator = SaveCoordinator()
    draft = Draft(tmp_path / 'library', 'Draft')
    state = SimpleNamespace(fail=boundary != 'final-read', verifying=False)

    def revision():
        if state.fail:
            raise primary
        return draft.revision()

    def dirty():
        if state.verifying and boundary == 'final-read':
            state.fail = True
        return draft.dirty()

    coordinator.register('draft', 'Draft', dirty=dirty, save=draft.save, revision=revision)
    if boundary == 'observation':
        with pytest.raises(error_type) as caught:
            coordinator.has_unsaved()
        assert caught.value is primary and not draft.writes
        return
    draft.edit('Confirmed despite verification failure')
    draft.hold = True
    owner = SimpleNamespace()
    summaries, posted, closed, reports = [], [], [], []
    assert coordinator.save_all(summaries.append)
    assert defer_close(owner, coordinator, close=lambda: closed.append(True), report=reports.append,
                       alive=lambda: True, post=posted.append)
    state.verifying = True
    draft.acknowledge()
    assert len(summaries) == 1 and not summaries[0].complete
    assert summaries[0].saved == ('Draft',)
    assert 'cannot read draft revision' in summaries[0].remaining[0][1]
    assert draft.stored().current_text == 'Confirmed despite verification failure'
    assert draft.writes == ['Confirmed despite verification failure']
    assert not posted and not closed and not owner._save_close_pending and not coordinator.busy


@pytest.mark.parametrize('change', ['replacement', 'unregister'])
def test_equal_revision_does_not_authorize_changed_registration(change):
    coordinator = SaveCoordinator()
    state = SimpleNamespace(reads=0)
    releases = []

    def first_dirty():
        state.reads += 1
        if state.reads == 2:
            if change == 'unregister':
                releases[0]()
            else:
                coordinator.register('later', 'Replacement', dirty=lambda: False,
                                     save=lambda _: pytest.fail('No implicit write'), revision=lambda: 0)
        return False

    coordinator.register('first', 'First', dirty=first_dirty,
                         save=lambda _: pytest.fail('No implicit write'), revision=lambda: 0)
    releases.append(coordinator.register('later', 'Later', dirty=lambda: False,
                                        save=lambda _: pytest.fail('No implicit write'), revision=lambda: 0))
    old = coordinator.participants['later']
    assert coordinator.has_unsaved()
    assert coordinator.participants.get('later') is not old
    assert not coordinator.has_unsaved()


def test_new_save_generation_invalidates_old_deferred_close_even_with_equal_revisions(tmp_path):
    case = pending_close(tmp_path)
    case.first.acknowledge()
    nested = []

    def mutate():
        assert case.coordinator.save_all(nested.append)

    case.phase.mutate = mutate
    case.phase.armed = True
    case.posted.pop()()
    assert case.phase.changed and len(nested) == 1 and nested[0].complete
    assert not case.closed and not case.coordinator.busy
    assert not case.first.dirty() and not case.second.dirty()
    assert case.first.writes == ['Confirmed first derivative'] and not case.second.writes
    case.phase.armed = False
    assert not case.coordinator.has_unsaved()


@pytest.mark.parametrize('undo', [False, True], ids=['edit', 'edit-undo'])
def test_real_note_handler_counter_changes_registered_pure_snapshot(evidence, undo):
    from carr_library.ui.productivity import install_save_coordinator

    panel, app, _ = evidence
    coordinator = SaveCoordinator()
    panel.frame._save_coordinator = coordinator
    state = SimpleNamespace(reads=0)
    skipped = []
    event = SimpleNamespace(Skip=lambda: skipped.append(True))
    baseline = panel.note.GetValue()
    # Avoid a recovery timer in this source-only handler test; the real edit
    # handler still observes the edit before its recovery-loading early return.
    panel._recovery_loading = True

    def first_dirty():
        state.reads += 1
        if state.reads == 2:
            panel.note.SetValue('Retained native note draft')
            panel._recovery_edited(event)
            if undo:
                panel.note.SetValue(baseline)
                panel._recovery_edited(event)
        return False

    coordinator.register('first', 'First', dirty=first_dirty,
                         save=lambda _: pytest.fail('Observation cannot write'), revision=lambda: 0)
    assert install_save_coordinator(panel.frame) is coordinator
    participant = coordinator.participants['research.note']
    before = participant.revision()
    assert coordinator.has_unsaved()
    after = participant.revision()
    assert before != after and before == before
    assert panel._save_edit_generation == (2 if undo else 1)
    assert len(skipped) == (2 if undo else 1)
    assert panel._dirty() is (not undo)
    assert app.evidence(panel.workspace, panel.topic)[0].note == baseline
    assert panel.displayed.note == baseline


@pytest.mark.parametrize('undo', [False, True], ids=['edit', 'edit-return-original'])
def test_real_studio_handler_counter_is_observed_after_last_other_callback(tmp_path, undo):
    from carr_library.application import LibraryApp
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController

    app = LibraryApp(tmp_path / 'library')
    controller = StudioController(private_root=app.root)
    controller.new('Immutable studio original', title='Saved studio')
    controller.save_in_library()
    stored = controller.project_path.read_bytes()
    coordinator = SaveCoordinator()
    view = AudioStudioDialog.__new__(AudioStudioDialog)
    view.parent = SimpleNamespace(_save_coordinator=coordinator)
    titles, skipped = [], []
    view.dialog = SimpleNamespace(SetTitle=titles.append)
    view.script = SimpleNamespace(SetFocus=lambda: None)
    view.controller = controller
    view.closed = view.busy = view.editing_dirty = view._script_dirty = view._loading = False
    view._save_edit_generation = 0
    event = SimpleNamespace(GetEventObject=lambda: view.script, Skip=lambda: skipped.append(True))
    state = SimpleNamespace(reads=0)

    def first_dirty():
        state.reads += 1
        if state.reads == 2:
            controller.edit_script('Retained studio derivative')
            view._changed(event)
            if undo:
                controller.edit_script('Immutable studio original')
                view._changed(event)
                # Returning the visible text also retains the model's changed
                # revision history; neither edit event may reuse an old epoch.
        return False

    coordinator.register('first', 'First', dirty=first_dirty,
                         save=lambda _: pytest.fail('Observation cannot write'), revision=lambda: 0)
    view._register_save_participant()
    participant = coordinator.participants['studio.' + str(id(view))]
    before = participant.revision()
    assert coordinator.has_unsaved()
    assert before != participant.revision()
    assert view._save_edit_generation == (2 if undo else 1)
    assert len(skipped) == len(titles) == (2 if undo else 1)
    assert controller.dirty and view.editing_dirty and view._script_dirty
    assert controller.script == ('Immutable studio original' if undo else 'Retained studio derivative')
    assert controller.project_path.read_bytes() == stored
    assert controller.draft.source_text == 'Immutable studio original'
    # Refresh/loading events never synthesize an edit or reset a prior epoch.
    generation = view._save_edit_generation
    view._loading = True
    view._changed(event)
    assert view._save_edit_generation == generation
