"""Review/row identity and worker-settlement policies; native controls have a separate gate."""
from types import SimpleNamespace
from threading import Event, Thread

import pytest

from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_batch import BookBatchService, select_books
from carr_library.ui.book_batch_dialog import BookWorkspace, BookBatchDialog, review_text
from tests.audio.test_book_plans import library, make_plan


def workspace(library):
    return BookWorkspace(BookBatchService(BookAudioService(library[0], library[1])))


def test_displayed_identity_survives_reorder_and_removal_never_retargets(library, tmp_path):
    state = workspace(library)
    a, b = make_plan(library), make_plan(library, item=library[3])
    state.add(a)
    state.add(b)
    displayed = (a.id, b.id)
    view = BookBatchDialog.__new__(BookBatchDialog)
    view.state, view.displayed = state, displayed
    view.selected = SimpleNamespace(GetSelection=lambda: 0)
    state.move(a.id, 1)
    assert view.selection() == a.id and state.index(a.id) == 1
    state.remove(a.id)
    with pytest.raises(ValueError, match='changed'):
        view.selection()
    assert [row['plan'].id for row in state.rows] == [b.id]


def test_prepared_review_is_invalidated_by_order_or_destination(library, tmp_path):
    state = workspace(library)
    a, b = make_plan(library), make_plan(library, item=library[3])
    state.add(a)
    state.add(b)
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    captured = state.snapshot()
    _, batch, plans, outputs = captured
    review = state.service.review(batch, outputs, plans=plans)
    state.accept_review(captured, review)
    assert state.reviewed is review
    state.move(a.id, 1)
    assert state.reviewed is None and state.batch is None
    with pytest.raises(ValueError, match='changed'):
        state.accept_review(captured, review)
    assert str(output) in review_text(batch, plans, review)


def test_saved_batch_does_not_restore_prior_output_permission(library, tmp_path):
    state = workspace(library)
    state.add(make_plan(library))
    output = tmp_path / 'output'
    output.mkdir()
    state.output(output)
    snapshot = state.snapshot()
    _, batch, plans, outputs = snapshot
    reviewed = state.service.review(batch, outputs, plans=plans)
    state.service.prepare(batch, outputs, plans=plans, approval=reviewed.fingerprint)
    state.load(batch.id)
    assert state.batch.id == batch.id and state.rows[0]['output'] is None and state.reviewed is None
    with pytest.raises(ValueError, match='output'):
        state.snapshot()


def shell():
    view = BookBatchDialog.__new__(BookBatchDialog)
    library = object()
    view.library, view.scope = library, ('workspace', None)
    view.frame = SimpleNamespace(library=library, active=view.scope, _closing=False,
        cancel_event=Event(), working=False, busy=False)
    view.alive, view.busy, view.closing = True, False, False
    view.cancel, view.action, view.operation_token = Event(), 'pause', 0
    view.messages, view.destroyed_count = [], 0
    view.report_box = SimpleNamespace(ChangeValue=view.messages.append, SetFocus=lambda: None)
    view.controls = lambda: None
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: callback(*args))
    view.books = SimpleNamespace(close=lambda: None)
    def destroy():
        view.destroyed_count += 1
    view.dialog = SimpleNamespace(Destroy=destroy)
    return view


def test_close_waits_for_actual_worker_and_ignores_late_progress():
    view = shell()
    entered, release = Event(), Event()
    callbacks, done = [], []
    def run_job(label, operation, done=None, failed=None):
        def worker():
            entered.set()
            release.wait(5)
            try:
                value = operation()
                callbacks.append(lambda: done(value))
            except Exception as error:
                callbacks.append(lambda error=error: failed(error))
        thread = Thread(target=worker)
        thread.start()
        view.thread = thread
        return True
    view.frame.run_job = run_job
    view.begin('held work', lambda: 'result', done.append)
    assert entered.wait(2)
    veto = []
    event = SimpleNamespace(CanVeto=lambda: True, Veto=lambda: veto.append(True))
    view.close(event)
    assert veto and view.busy and view.alive and view.destroyed_count == 0
    release.set()
    view.thread.join(5)
    assert not view.thread.is_alive() and len(callbacks) == 1
    callbacks.pop()()
    assert not view.alive and view.destroyed_count == 1 and not done
    previous = tuple(view.messages)
    view._progress(view.operation_token, 'late result')
    assert tuple(view.messages) == previous


def test_failed_submission_resets_busy_and_complete_result_survives_stop():
    view = shell()
    view.frame.run_job = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('submit refused'))
    with pytest.raises(RuntimeError, match='submit refused'):
        view.begin('work', lambda: None, lambda result: None)
    assert not view.busy
    captured, completed = [], []
    view.frame.run_job = lambda label, work, done, failed: (captured.append(done), True)[1]
    view.begin('published', lambda: None, completed.append, accept_after_stop=True)
    view.cancel.set()
    captured.pop()({'status': 'complete', 'destination': 'accepted'})
    assert completed == [{'status': 'complete', 'destination': 'accepted'}]


def test_late_progress_from_previous_operation_or_changed_library_is_ignored():
    view = shell()
    view.busy, view.operation_token = True, 4
    view._progress(3, 'old')
    assert not view.messages
    view._progress(4, 'current')
    assert view.messages == ['current']
    view.frame.library = object()
    view._progress(4, 'foreign context')
    assert view.messages == ['current']


def test_suppressed_main_frame_callbacks_still_settle_changed_library_close():
    view = shell()
    entered, release = Event(), Event()
    posted, completed = [], []
    view.wx = SimpleNamespace(CallAfter=lambda callback, *args: posted.append((callback, args)))
    def run_job(label, operation, done=None, failed=None):
        def worker():
            try:
                operation()
            except Exception:
                pass
            # Mirrors the current main frame's deliberate scope-revocation
            # behavior: neither the result nor failure callback is delivered.
        thread = Thread(target=worker)
        thread.start()
        view.thread = thread
        return True
    view.frame.run_job = run_job
    def operation():
        entered.set()
        assert release.wait(5)
        return 'work released all ownership'
    view.begin('held native ownership', operation, completed.append)
    assert entered.wait(2)
    view.frame.library = object()
    vetoes = []
    view.close(SimpleNamespace(CanVeto=lambda: True, Veto=lambda: vetoes.append(True)))
    assert vetoes and view.alive and view.busy and view.destroyed_count == 0
    release.set()
    view.thread.join(5)
    assert not view.thread.is_alive() and view.alive and view.busy
    assert len(posted) == 1
    callback, args = posted.pop()
    callback(*args)
    assert not view.alive and not view.busy and view.destroyed_count == 1 and not completed
    callback(*args)
    assert view.destroyed_count == 1


def test_old_settlement_does_not_close_a_new_operation_or_accept_a_late_result():
    view = shell()
    view.busy, view.operation_token, view.operation_finished = True, 7, False
    view._worker_settled(6)
    assert view.busy and not view.operation_finished and view.alive
    view._worker_settled(7)
    assert view.operation_finished and view.busy and view.alive
    # Main result is still the only successful current-scope acknowledgement.
    view.close()
    assert not view.alive and not view.busy


@pytest.mark.parametrize('language, message', [('en', '1 confirmed part exports'),
                                             ('uk', 'Підтверджених експортів частин: 1')])
def test_failed_callback_displays_actual_export_count_and_destinations(language, message):
    from carr_library.audio.book_audio import _retain_book_error_receipts
    view = shell()
    view.frame.ui_language = language
    callbacks, completed = [], []
    view.frame.run_job = lambda label, work, done, failed: (callbacks.append(failed), True)[1]
    view.begin('Run book batch', lambda: None, completed.append, accept_after_stop=True)
    error = OSError('Native lock cleanup failed')
    _retain_book_error_receipts(error, ({'plan': 'selected-book', 'items': ({
        'index': 1, 'status': 'complete', 'destination': '/exports/confirmed-part'},)},))
    callbacks.pop()(error)
    assert not completed and not view.busy
    assert 'Native lock cleanup failed' in view.messages[-1]
    assert message in view.messages[-1]
    assert '/exports/confirmed-part' in view.messages[-1]


@pytest.fixture
def preset_view(library, request):
    """Ordinary batch owner with explicit wx doubles; no native/model claim."""
    from tests.ui.test_remaining_dialog_locale import native_double

    wx = native_double()
    app, workspace, *_ = library
    frame = SimpleNamespace(library=app, active=(workspace, None),
        ui_language=getattr(request, 'param', 'en'), _closing=False,
        cancel_event=Event(), working=False, busy=False)
    frame.submissions = []

    def run_job(label, operation, done, failed):
        frame.submissions.append(label)
        try:
            value = operation()
        except Exception as error:
            failed(error)
        else:
            done(value)
        return True

    frame.run_job = run_job
    view = BookBatchDialog(frame, wx_module=wx)
    view.voices = ({'id': 'fixture:uk', 'name': 'Synthetic contract voice'},)
    view.voice.SetItems(['Synthetic contract voice'])
    view.voice.SetSelection(0)
    try:
        yield view
    finally:
        view.dispose()


def capture_selected_book(view, item):
    """Enter through the existing Add handler and real retained-source service."""
    panel = SimpleNamespace(workspace=view.scope[0], ready=True,
        _selection=lambda: ('selected', None, item['edition']))
    view.frame.book = SimpleNamespace(GetPage=lambda index: panel)
    count = len(view.state.rows)
    view.dispatch('add')
    assert len(view.state.rows) == count + 1, view.report_box.GetValue()
    return view.state.rows[-1]['plan']


def selected_preset(view):
    return view.selected_effect_preset()


@pytest.mark.parametrize('preset_view', ['en', 'uk'], indirect=True)
def test_preset_controls_start_dry_and_review_is_passive_and_localized(preset_view):
    view = preset_view
    uk = view.frame.ui_language == 'uk'
    assert view.effect_preset.GetName() == (
        'Пресет ефектів для наступного перегляду' if uk else 'Effect preset for the next review')
    assert view.effect_preset.items[0] == ('Без пресета ефектів' if uk else 'No effect preset')
    assert selected_preset(view) is None
    assert view.settings()['role'].effects == ()
    assert view.buttons['load_preset'].GetLabel() == (
        'Завантажити збережений пресет ефектів…' if uk else 'Load saved effect preset...')
    assert view.effect_preset_preview.GetName() == (
        'Перегляд вибраного пресета ефектів' if uk else 'Selected effect preset preview')
    view.preset_changed()
    assert view.effect_preset_preview.GetValue() == (
        'Пресет ефектів: Без пресета ефектів\nБез звукових ефектів.' if uk
        else 'Effect preset: No effect preset\nNo audio effects.')
    view.effect_preset.SetSelection(1)
    view.preset_changed()
    assert view.effect_presets[0].name in view.effect_preset_preview.GetValue()
    assert 'frequency 80' in view.effect_preset_preview.GetValue()
    assert '1. highpass' in view.effect_preset_preview.GetValue()
    assert not view.frame.submissions and not view.state.rows


@pytest.mark.parametrize('choice', [1, 2, 3])
def test_builtin_chain_is_captured_per_book_and_survives_managed_reopen(preset_view, library, tmp_path, choice):
    from carr_library.audio.book_plan import BookPlan

    view = preset_view
    view.effect_preset.SetSelection(choice)
    selected = selected_preset(view)
    view.voice_rate.SetValue('2')
    view.pitch.SetValue('-1')
    view.pan.SetValue('-0.25')
    first = capture_selected_book(view, library[2])
    before = first.to_dict()
    assert first.role.effects == selected.effects
    assert (first.role.rate, first.role.pitch, first.role.pan) == (2, -1, -.25)
    assert BookPlan.from_dict(before).role.effects == selected.effects
    assert first.project(1).roles == (first.role,)

    # A later dry choice affects only the next explicit capture.
    view.effect_preset.SetSelection(0)
    second = capture_selected_book(view, library[3])
    assert second.role.effects == () and first.to_dict() == before
    output = tmp_path / 'reviewed-output'
    output.mkdir()
    view.state.output(output)
    _, batch, plans, outputs = view.state.snapshot()
    reviewed = view.groups.review(batch, outputs, plans=plans)
    report = review_text(batch, plans, reviewed)
    for index, effect in enumerate(selected.effects, 1):
        assert f'{index}. {effect.kind}' in report
    view.groups.prepare(batch, outputs, plans=plans, approval=reviewed.fingerprint)
    view.state.load(batch.id)
    restored = view.state.rows[0]['plan']
    assert restored.to_dict() == before
    assert restored.role.effects == selected.effects
    assert view.state.rows[1]['plan'].role.effects == ()
    assert all(row['output'] is None for row in view.state.rows)
    assert view.state.reviewed is None
    assert restored.project(1).original_script == first.source['text']


@pytest.mark.parametrize('preset_view', ['en', 'uk'], indirect=True)
@pytest.mark.parametrize('collision', [0, 1], ids=['dry', 'builtin'])
def test_saved_preset_with_identical_name_is_distinct_in_choice_and_preview(preset_view, tmp_path, collision):
    from carr_library.audio.effect_editing import EffectPreset
    from carr_library.audio.models import Effect

    view = preset_view
    original = view.effect_preset.items[collision]
    saved = EffectPreset(original, (Effect('gain', (('gain_db', -7),)),))
    source = tmp_path / 'private-folder-name.json'
    source.write_text(saved.to_text(), encoding='utf-8')
    view.wx.dialog_result, view.wx.selected_path = view.wx.ID_OK, str(source)
    view.dispatch('load_preset')
    expected = ('З файлу: ' if view.frame.ui_language == 'uk' else 'From file: ') + original
    assert view.effect_preset.GetStringSelection() == expected
    assert view.effect_preset_preview.GetValue().splitlines()[0] == view._text('Effect preset: %s') % expected
    assert str(source) not in view.effect_preset_preview.GetValue()
    assert selected_preset(view) == saved
    assert view.settings()['role'].effects == saved.effects
    assert view.settings()['preset_name'] == original

    view.effect_preset.SetSelection(collision)
    view.preset_changed()
    assert view.effect_preset.GetStringSelection() == original
    assert view.effect_preset_preview.GetValue().splitlines()[0] == view._text('Effect preset: %s') % original
    assert view.settings()['role'].effects != saved.effects


def test_loaded_preset_captures_order_parameters_bypass_without_retaining_file(preset_view, library, tmp_path):
    from carr_library.audio.effect_editing import EffectPreset
    from carr_library.audio.models import Effect

    view = preset_view
    selected = EffectPreset('Мій {preset} & literal', (
        Effect('gain', (('gain_db', -4),), enabled=False),
        Effect('highpass', (('frequency', 95),))))
    source = tmp_path / 'Мій-presеt.json'
    source.write_text(selected.to_text(), encoding='utf-8')
    view.wx.dialog_result, view.wx.selected_path = view.wx.ID_OK, str(source)
    view.dispatch('load_preset')
    assert selected_preset(view) == selected
    assert '1. gain — bypassed: gain db -4' in view.effect_preset_preview.GetValue()
    assert '2. highpass — enabled: frequency 95' in view.effect_preset_preview.GetValue()
    plan = capture_selected_book(view, library[2])
    view.books.save(plan)
    source.unlink()
    reopened = view.books.load(plan.id)
    assert reopened.to_dict() == plan.to_dict()
    assert reopened.role.effects == selected.effects
    assert plan.role.effects == selected.effects
    assert str(source) not in str(plan.to_dict())
    assert plan.project(1).roles[0].effects == selected.effects

    other = EffectPreset('Replacement', (Effect('gain', (('gain_db', -8),)),))
    source.write_text(other.to_text(), encoding='utf-8')
    view.dispatch('load_preset')
    assert selected_preset(view) == other
    assert len(view.effect_presets) == len(view.builtin_effect_presets) + 1
    assert plan.role.effects == selected.effects
    assert view.books.load(plan.id).to_dict() == reopened.to_dict()
    view.effect_preset.SetSelection(0)
    assert view.settings()['role'].effects == () and plan.role.effects == selected.effects


@pytest.mark.parametrize('failure', ['cancel', 'invalid', 'oversized', 'foreign_scope'])
def test_unaccepted_preset_load_preserves_reviews_and_requires_explicit_choice_after_invalid_file(preset_view, library, tmp_path, failure):
    from carr_library.audio.effect_editing import MAX_PRESET_BYTES

    view = preset_view
    view.effect_preset.SetSelection(2)
    old = selected_preset(view)
    plan = capture_selected_book(view, library[2])
    before = plan.to_dict()
    source = tmp_path / 'preset.json'
    source.write_text('{' if failure == 'invalid' else
        ' ' * (MAX_PRESET_BYTES + 1) if failure == 'oversized' else old.to_text(), encoding='utf-8')
    view.wx.dialog_result = view.wx.ID_CANCEL if failure == 'cancel' else view.wx.ID_OK
    view.wx.selected_path = str(source)
    submissions = len(view.frame.submissions)
    if failure == 'foreign_scope':
        original_dialog = view.wx.FileDialog

        def changed_owner(*args, **kwargs):
            prompt = original_dialog(*args, **kwargs)

            def show():
                view.frame.active = ('other-workspace', None)
                return view.wx.ID_OK

            prompt.ShowModal = show
            return prompt

        view.wx.FileDialog = changed_owner
    view.dispatch('load_preset')
    if failure in ('invalid', 'oversized'):
        assert view.effect_preset.GetSelection() == -1
        with pytest.raises(ValueError, match='Choose an effect preset'):
            view.settings()
        assert old in view.effect_presets
        assert 'Choose a preset again' in view.effect_preset_preview.GetValue()
        # Explicit reselection restores the old valid settings, not the bad file.
        view.effect_preset.SetSelection(2)
        view.preset_changed()
        assert selected_preset(view) == old
    else:
        assert selected_preset(view) == old
    assert view.state.rows[0]['plan'].to_dict() == before
    assert len(view.effect_presets) == len(view.builtin_effect_presets)
    if failure in ('cancel', 'foreign_scope'):
        assert len(view.frame.submissions) == submissions


@pytest.mark.parametrize('boundary', ['cancel', 'scope', 'closed'])
def test_late_loaded_preset_never_changes_abandoned_owner(preset_view, tmp_path, boundary):
    view = preset_view
    view.effect_preset.SetSelection(1)
    old = selected_preset(view)
    selected = view.builtin_effect_presets[2]
    source = tmp_path / 'preset.json'
    source.write_text(selected.to_text(), encoding='utf-8')
    pending = []
    view.frame.run_job = lambda label, operation, done, failed: (pending.append((operation, done)), True)[1]
    view.wx.dialog_result, view.wx.selected_path = view.wx.ID_OK, str(source)
    view.effect_preset.SetFocus()
    view.dispatch('load_preset')
    assert view.busy and not view.effect_preset.IsEnabled()
    assert view.report_box.HasFocus()
    operation, done = pending.pop()
    result = operation()
    if boundary == 'cancel':
        view.dispatch('cancel')
    elif boundary == 'scope':
        view.frame.active = ('other-workspace', None)
    else:
        view.close()
    done(result)
    assert view.effect_presets == view.builtin_effect_presets
    assert selected_preset(view) == old


@pytest.mark.parametrize('choice', [-1, -2, 99])
def test_invalid_preset_selection_cannot_capture_another_chain(preset_view, choice):
    view = preset_view
    view.effect_preset.SetSelection(choice)
    with pytest.raises(ValueError, match='Choose an effect preset'):
        view.settings()


def test_loaded_preset_retains_full_parameter_precision_and_empty_defaults(preset_view, library, tmp_path):
    from carr_library.audio.effect_editing import EffectPreset
    from carr_library.audio.models import Effect
    from carr_library.audio.book_plan import BookPlan

    view = preset_view
    effects = (Effect('gain', (('gain_db', -4.123456789),)), Effect('highpass'))
    preset = EffectPreset('Precise saved steps', effects)
    source = tmp_path / 'precise.json'
    source.write_text(preset.to_text(), encoding='utf-8')
    view.wx.dialog_result, view.wx.selected_path = view.wx.ID_OK, str(source)
    view.dispatch('load_preset')
    assert selected_preset(view) == preset
    assert '2. highpass — enabled: original defaults' in view.effect_preset_preview.GetValue()
    plan = capture_selected_book(view, library[2])
    source.unlink()
    assert plan.role.effects == effects
    assert BookPlan.from_dict(plan.to_dict()).role.effects == effects
    assert plan.project(1).roles[0].effects == effects
