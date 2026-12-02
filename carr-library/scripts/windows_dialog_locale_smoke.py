"""Exercise real EN/UK wx controls without inference, requests or file export.

Run on the pinned Windows source environment with PYTHONPATH=src. Domain inputs
are synthetic; a fresh retained-text library supplies local phrase search.
wx controls, command events, focus and modal lifecycle are real. This is not NVDA,
physical keyboard, translation quality or installed-package acceptance.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, CancelledError
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace


def _command(wx, control, event_type=None, *, require_enabled=True):
    """Deliver a native command event through the production binding."""
    if require_enabled and not control.IsEnabled():
        raise AssertionError('The requested native command is disabled: ' + control.GetName())
    event = wx.CommandEvent((event_type or wx.EVT_BUTTON).typeId, control.GetId())
    event.SetEventObject(control)
    control.GetEventHandler().ProcessEvent(event)


def _native_modal(wx, app, window, show, close_button, exercise, check, prefix,
                  *, timeout_ms=15000):
    """Bound the real modal loop and preserve an assertion before cleanup."""
    errors, timers = [], []
    state = {'active': True, 'finished': False}

    def abort(error):
        errors.append(error)
        if window.IsModal():
            window.EndModal(wx.ID_CANCEL)

    def guarded(callback):
        if state['active'] and not errors:
            try:
                callback()
            except BaseException as error:
                abort(error)

    def later(callback):
        timers.append(wx.CallLater(20, lambda: guarded(callback)))

    def finish():
        check(prefix + '.close_event_requested_from_modal', window.IsModal())
        _command(wx, close_button)
        state['finished'] = True

    watchdog = wx.CallLater(timeout_ms, lambda: abort(
        TimeoutError(prefix + ' native dialog did not settle before its deadline.')))
    wx.CallAfter(lambda: guarded(lambda: exercise(later, finish)))
    try:
        show()
    finally:
        state['active'] = False
        watchdog.Stop()
        for timer in timers:
            timer.Stop()
        app.Yield()
    if errors:
        raise errors[0]
    # A production close may retain its cleanup owner until an asynchronous
    # callback ends the modal. The same watchdog bounds that wait.
    check(prefix + '.close_event_ended_modal', state['finished'])
    check(prefix + '.destroyed', not any(item is window for item in wx.GetTopLevelWindows()))


def _native_engine_checks(wx, app, frame, language, root, check):
    from carr_library.runtime_settings import EngineProfile, ProfileSnapshot
    from carr_library.ui.engine_settings import EngineSettingsDialog

    prefix = 'engine.' + language
    profile = EngineProfile.from_dict(dict(id='b' * 32, name='Модель {name} & original',
        engine='fluidsynth', manifest_path=str(root / 'manifest {original}.json'),
        manifest_sha256='a' * 64, enabled=False))

    class Store:
        hook = None
        fail = False
        calls = []

        def snapshot(self):
            hook, self.hook = self.hook, None
            if hook is not None:
                hook()
            if self.fail:
                raise ValueError('Synthetic snapshot failure {literal}')
            return ProfileSnapshot((profile,), 'c' * 64)

        def set_enabled(self, identity, enabled, *, cancelled):
            if cancelled():
                raise InterruptedError('Synthetic engine operation cancelled.')
            self.calls.append((identity, enabled))

    store = Store()
    original_job = frame.run_job
    jobs = []

    def inert_job(title, operation, done, failed, **options):
        jobs.append(title)
        frame.working = True
        try:
            value = operation()
        except Exception as error:
            frame.working = False
            failed(error)
        else:
            frame.working = False
            done(value)
        return True

    frame.run_job = inert_job
    native = None

    def exercise(later, finish):
        expected = ('Профілі локальних рушіїв', 'Назва локального профілю',
                    'Збережені профілі локальних рушіїв і стан доступності') if language == 'uk' else (
                    'Local engine profiles', 'Local profile name',
                    'Saved local engine profiles and enabled state')
        check(prefix + '.native_dialog', isinstance(native.dialog, wx.Dialog))
        check(prefix + '.title', native.dialog.GetTitle() == expected[0])
        check(prefix + '.dialog_name', native.dialog.GetName() == (
            'Реєстрація локальних рушіїв і перевірка поточних файлів' if language == 'uk'
            else 'Local engine registration and current asset verification'))
        check(prefix + '.name_field', native.name.GetName() == expected[1])
        check(prefix + '.profile_list_name', native.list.GetName() == expected[2])
        check(prefix + '.details_name', native.details.GetName() == (
            'Ідентичність вибраного маніфесту, ліцензія та стан реєстрації' if language == 'uk'
            else 'Selected manifest identity, license and registration status'))
        check(prefix + '.status_name', native.status.GetName() == (
            'Перебіг операцій локальних рушіїв і помилки' if language == 'uk'
            else 'Local engine operation progress and errors'))
        check(prefix + '.literal_native_profile_row', native.list.GetString(0) == profile.name
              + ' — fluidsynth — ' + ('вимкнено' if language == 'uk' else 'disabled'))
        names = (('Вибрати й перевірити маніфест', 'Зберегти перевірену реєстрацію',
                  'Повторно перевірити вибраний профіль', 'Увімкнути або вимкнути вибране',
                  'Видалити реєстрацію', 'Оновити список', 'Керовані голосові референси', 'Закрити')
                 if language == 'uk' else ('Choose and review manifest', 'Save reviewed registration',
                  'Recheck selected profile', 'Enable or disable selected', 'Remove registration',
                  'Refresh list', 'Managed voice references', 'Close'))
        for (key, button), expected_name in zip(native.buttons.items(), names):
            check(prefix + '.button_name.' + key, button.GetName() == expected_name)
        check(prefix + '.unreviewed_registration_disabled', not native.buttons['register'].IsEnabled())
        native.list.SetSelection(0)
        _command(wx, native.list, wx.EVT_LISTBOX)
        check(prefix + '.literal_name', native.name.GetValue() == profile.name)
        detail = native.details.GetValue()
        check(prefix + '.literal_manifest_and_digest', profile.manifest_path in detail
              and profile.manifest_sha256 in detail)
        check(prefix + '.typed_music_reference', 'model_manifest=profiles/' + profile.id + '.json' in detail)
        native.name.SetFocus()
        app.Yield()
        check(prefix + '.native_focus', wx.Window.FindFocus() is native.name)

        def during_projection():
            check(prefix + '.projection_withdraws_authority', native.profiles == () and native.reviewed is None)
            _command(wx, native.buttons['toggle'])
            check(prefix + '.projection_rejects_queued_action', jobs == [] and store.calls == [])

        store.hook = during_projection
        _command(wx, native.buttons['refresh'])
        check(prefix + '.projection_finishes_consistently', native.profiles == (profile,)
              and native.list.GetSelection() == wx.NOT_FOUND)
        native.list.SetSelection(0)
        _command(wx, native.list, wx.EVT_LISTBOX)
        _command(wx, native.buttons['toggle'])
        check(prefix + '.native_action_keeps_typed_id', store.calls == [(profile.id, True)])
        native.list.SetSelection(0)
        _command(wx, native.list, wx.EVT_LISTBOX)
        store.fail = True
        _command(wx, native.buttons['refresh'])
        check(prefix + '.failed_snapshot_withdraws_actions', native.profiles == ()
              and all(not native.buttons[key].IsEnabled() for key in ('register', 'review', 'toggle', 'remove')))
        before = len(jobs)
        _command(wx, native.buttons['toggle'], require_enabled=False)
        check(prefix + '.stale_native_row_cannot_submit', len(jobs) == before)
        store.fail = False
        _command(wx, native.buttons['refresh'])
        native.list.SetSelection(0)
        _command(wx, native.list, wx.EVT_LISTBOX)
        original_library = frame.library
        try:
            frame.library = SimpleNamespace(root=original_library.root)
            native.controls()
            _command(wx, native.buttons['toggle'], require_enabled=False)
            check(prefix + '.changed_library_rejects_action', len(jobs) == before
                  and not native.buttons['toggle'].IsEnabled())
        finally:
            frame.library = original_library
        finish()

    try:
        native = EngineSettingsDialog(frame, store=store)
        _native_modal(wx, app, native.dialog, native.show, native.buttons['close'],
                      exercise, check, prefix)
    finally:
        frame.run_job = original_job
        frame.working = False


def _clipboard(wx, value=None):
    if not wx.TheClipboard.Open():
        raise RuntimeError('The synthetic native clipboard could not be opened.')
    try:
        if value is None:
            data = wx.TextDataObject()
            if not wx.TheClipboard.GetData(data):
                raise RuntimeError('The synthetic clipboard does not contain text.')
            return data.GetText()
        if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
            raise RuntimeError('The synthetic clipboard did not accept text.')
        wx.TheClipboard.Flush()
    finally:
        wx.TheClipboard.Close()


def _native_focus_within(wx, control):
    """DataView may own an internal native child that receives focus."""
    current = wx.Window.FindFocus()
    while current is not None:
        if current is control:
            return True
        current = current.GetParent()
    return False


def _native_search_grid_checks(wx, app, frame, language, root, check):
    import wx.dataview as dv
    from carr_library.ui.search_model import Hit
    from carr_library.ui.search_panel import SearchPanel

    prefix = 'search_grid.' + language
    window = wx.Dialog(frame, title='Synthetic source-grid host', size=(850, 760))
    hit = Hit('synthetic-workspace', 'source-ref', 'revision-identity', 'Назва {literal} & original',
              'Автор {person}', 'Edition {original}', 'p. 7', 'Цитата {source} & original',
              'Citation {literal} & original', True, 'Reason {literal} & original')
    state = {'stale': False, 'search_calls': [], 'copy_calls': []}

    def search(*arguments):
        state['search_calls'].append(arguments)
        return (hit,)

    def verified_copy(workspace, ref, revision, field):
        state['copy_calls'].append((workspace, ref, revision, field))
        if state['stale']:
            panel.set_workspace('another-workspace')
        return getattr(hit, field)

    class HostedSearchPanel(SearchPanel):
        def __init__(self):
            self.frame = frame
            super().__init__(window, search, lambda *args: 'unused context', verified_copy=verified_copy)

    panel = HostedSearchPanel()
    close = wx.Button(window, wx.ID_CLOSE, 'Close synthetic host')
    close.Bind(wx.EVT_BUTTON, lambda event: window.EndModal(wx.ID_CLOSE))
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(panel, 1, wx.EXPAND)
    layout.Add(close, 0, wx.ALL, 4)
    window.SetSizer(layout)

    def exercise(later, finish):
        check(prefix + '.native_data_view', isinstance(panel.grid.control, dv.DataViewListCtrl))
        headers = ('Назва', 'Автор', 'Видання', 'Сторінка', 'Цитата') if language == 'uk' else (
                  'Title', 'Author', 'Edition', 'Page', 'Quotation')
        check(prefix + '.native_column_titles', tuple(panel.grid.control.GetColumn(i).GetTitle()
              for i in range(panel.grid.control.GetColumnCount())) == headers)
        check(prefix + '.stable_column_keys', tuple(c.name for c in panel.model.columns())
              == ('title', 'author', 'edition', 'page', 'quote'))
        control_names = ('Пошукові слова або фраза', 'Режим пошуку', 'Подання результатів',
                         'Результати пошуку', 'Відомості про вибраний результат', 'Стан пошуку') if language == 'uk' else (
                         'Search words or phrase', 'Search mode', 'Result mode',
                         'Search results', 'Selected result details', 'Search status')
        for key, control, expected_name in zip(
                ('query', 'retrieval', 'result_mode', 'grid', 'details', 'status'),
                (panel.query, panel.retrieval, panel.result_mode, panel.grid.control, panel.details, panel.status),
                control_names):
            check(prefix + '.accessible_name.' + key, control.GetName() == expected_name)
        check(prefix + '.search_button_name', panel.go.GetName() == ('Шукати' if language == 'uk' else 'Search'))
        panel.set_workspace(hit.workspace)
        panel.query.ChangeValue('synthetic query')
        _command(wx, panel.go)
        check(prefix + '.search_event_scope', state['search_calls'] == [
            (hit.workspace, 'synthetic query', 'literal', 'short', 100)])
        check(prefix + '.literal_native_cells', tuple(panel.grid.control.GetTextValue(0, i)
              for i in range(5)) == (hit.title, hit.author, hit.edition, hit.page, hit.quote))
        check(prefix + '.details_headings', (headers[0] + ': ' + hit.title) in panel.details.GetValue()
              and (headers[4] + ':\n' + hit.quote) in panel.details.GetValue())
        check(prefix + '.literal_source_details', hit.citation in panel.details.GetValue()
              and hit.reason in panel.details.GetValue() and panel.model.hit(0) is hit)
        app.Yield()
        check(prefix + '.native_result_focus', _native_focus_within(wx, panel.grid.control))
        quote_caption = 'Копіювати цитату (&Q)' if language == 'uk' else 'Copy &quote'
        quote = next(c for c in panel.GetChildren() if isinstance(c, wx.Button) and c.GetLabel() == quote_caption)
        check(prefix + '.copy_button_name', quote.GetName() == ('Копіювати цитату' if language == 'uk' else 'Copy quote'))
        _command(wx, quote)
        check(prefix + '.verified_copy_event_identity', state['copy_calls'] == [
            (hit.workspace, hit.ref, hit.revision, 'quote')])
        check(prefix + '.literal_native_clipboard', _clipboard(wx) == hit.quote)
        _clipboard(wx, 'Synthetic stale-copy sentinel')
        state['stale'] = True
        _command(wx, quote)
        check(prefix + '.scope_change_refuses_clipboard', _clipboard(wx) == 'Synthetic stale-copy sentinel')
        check(prefix + '.scope_change_clears_native_results', panel.grid.control.GetItemCount() == 0
              and panel.details.GetValue() == '' and panel.model.workspace == 'another-workspace')
        app.Yield()
        check(prefix + '.verification_failure_focus', wx.Window.FindFocus() is panel.status)
        finish()

    def show():
        try:
            return window.ShowModal()
        finally:
            window.Destroy()

    _native_modal(wx, app, window, show, close, exercise, check, prefix)


def _native_federated_checks(wx, app, frame, language, root, check):
    from carr_library.application import LibraryApp
    from carr_library.ui.federated_search import NativeSearchCenter

    prefix = 'search_center.' + language
    original = frame.library, frame.run_job, getattr(frame, 'active', None), getattr(frame, 'busy', False)
    library = LibraryApp(root / ('native-search-' + language))
    workspace = library.create_workspace('Бібліотека {literal} & source')
    foreign = library.create_workspace('Excluded synthetic library')
    library.add_text(workspace, 'Назва {literal} & original', 'needle Цитата {literal} & original.',
                     authors=('Автор {literal}',), language='uk')
    library.add_text(foreign, 'Excluded source', 'needle foreign source.', language='en')
    selection_cache = dict(library._selections)
    frame.library, frame.active, frame.busy = library, (workspace, None), False
    executor, futures = ThreadPoolExecutor(max_workers=1), []
    state = {'hold': False, 'gate': None}

    def run_job(title, operation, done, failed, **options):
        if frame.working:
            raise AssertionError('Native test host cannot overlap source jobs.')
        frame.working = True
        frame.cancel_event.clear()
        gate = Event() if state['hold'] else None
        state['gate'] = gate

        def work():
            if gate is not None and not gate.wait(5):
                raise TimeoutError('Synthetic queued search was not released.')
            return operation()

        def arrived(future):
            def apply():
                frame.working = False
                try:
                    value = future.result()
                except Exception as error:
                    failed(error)
                else:
                    done(value)
            wx.CallAfter(apply)

        future = executor.submit(work)
        futures.append(future)
        future.add_done_callback(arrived)
        return True

    frame.run_job = run_job
    native = None

    def exercise(later, finish):
        expected = ('Центр наукового пошуку', 'Результати пошуку з бібліотекою та станом перевірки',
                    'Відомості про джерело, уривок і стан перевірки', 'Стан центру пошуку') if language == 'uk' else (
                    'Research Search Center', 'Search results with library and verification status',
                    'Selected source details, excerpt and verification status', 'Search Center status')
        for key, control, name in (('window', native.window, expected[0]), ('results', native.results, expected[1]),
                                   ('details', native.details, expected[2]), ('status', native.status, expected[3])):
            check(prefix + '.accessible_name.' + key, control.GetName() == name)
        check(prefix + '.current_library_only', tuple(row.id for i, row in enumerate(native.libraries)
              if native.libraries_control.IsChecked(i)) == (workspace,))
        native.query.SetValue('needle')
        _command(wx, native.search_button)
        check(prefix + '.native_busy_controls', native.controller.running and frame.working
              and native.cancel_button.IsEnabled() and not native.results.IsEnabled())

        def ready():
            if frame.working or native.controller.running:
                later(ready)
                return
            check(prefix + '.real_local_source_result', len(native.controller.rows) == 1
                  and native.controller.rows[0].workspace == workspace)
            hit = native.controller.rows[0]
            label = native.results.GetString(0)
            check(prefix + '.numbered_native_label', label.startswith('1. ') and hit.library_name in label
                  and hit.result.title in label)
            check(prefix + '.localized_native_row_status',
                  ('Перевірене джерело' if language == 'uk' else 'Verified source') in label)
            check(prefix + '.localized_native_missing_edition',
                  ('Невідоме видання' if language == 'uk' else 'Unknown edition') in label)
            details = native.details.GetValue()
            check(prefix + '.literal_selected_source', hit.result.quote in details
                  and hit.result.citation in details and workspace in details)
            check(prefix + '.localized_selected_headings',
                  ('Назва: ' if language == 'uk' else 'Title: ') + hit.result.title in details)
            check(prefix + '.source_cache_isolation', library._selections == selection_cache)
            check(prefix + '.native_result_focus', wx.Window.FindFocus() is native.results)
            frame.active = (foreign, None)
            _command(wx, native.results, wx.EVT_LISTBOX)
            check(prefix + '.changed_scope_withdraws_native_actions', native.details.GetValue() == ''
                  and not native.quote_button.IsEnabled() and not native.save_button.IsEnabled())
            frame.active = (workspace, None)
            _command(wx, native.results, wx.EVT_LISTBOX)
            state['hold'] = True
            _command(wx, native.search_button)
            _command(wx, native.cancel_button)
            check(prefix + '.native_cancel_event', frame.cancel_event.is_set())
            state['gate'].set()
            later(cancelled)

        def cancelled():
            if frame.working or native.controller.running:
                later(cancelled)
                return
            expected_status = ('Операцію скасовано. Повторіть пошук.' if language == 'uk'
                               else 'Operation cancelled. Search again to load results.')
            check(prefix + '.cancelled_result_not_published', native.controller.rows == ()
                  and native.results.GetCount() == 0 and not native.quote_button.IsEnabled())
            check(prefix + '.localized_cancel_status', native.status.GetValue() == expected_status)
            check(prefix + '.cancel_status_focus', wx.Window.FindFocus() is native.status)
            finish()

        later(ready)

    try:
        native = NativeSearchCenter(frame, library.workspaces())
        _native_modal(wx, app, native.window, native.show, native.close_button,
                      exercise, check, prefix, timeout_ms=30000)
    finally:
        frame.cancel_event.set()
        if state['gate'] is not None:
            state['gate'].set()
        try:
            for future in futures:
                try:
                    future.result(timeout=10)
                except (InterruptedError, CancelledError):
                    pass
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
            app.Yield()
            frame.library, frame.run_job, frame.active, frame.busy = original
            frame.working = False
            frame.cancel_event.clear()


def _native_voice_checks(wx, app, frame, language, root, check):
    """Real wx/production dialog with inert typed records; no audio is opened.

    The containing harness supplies _native_modal and _command. This verifies
    native presentation and command admission, not measured audio or cloning.
    """
    from pathlib import Path
    from dataclasses import replace
    import re
    from types import SimpleNamespace

    from carr_library.audio.voice_profiles import ProfileSnapshot, ReferenceReview
    from carr_library.ui.voice_profiles import VoiceProfilesDialog
    from carr_library.ui.voice_profile_labels import voice_translator

    prefix = 'voice.' + language + '.'
    root = Path(root).resolve()
    translate = voice_translator(frame)
    snapshot_title = translate('Reading managed voice profiles')
    jobs, forbidden = [], []

    class InertStore:
        library_root = root
        snapshots = 0

        def snapshot(self):
            self.snapshots += 1
            return ProfileSnapshot(0, (), None)

        def __getattr__(self, name):
            forbidden.append(name)
            raise AssertionError('Native presentation must not call voice store operation: ' + name)

    store = InertStore()
    old_job = frame.run_job
    old_working = frame.working
    old_library = frame.library
    absent = object()
    old_progress = getattr(frame, 'operation_progress', absent)
    view = None

    def run_inert(title, operation, *, done, failed, **options):
        jobs.append(title)
        if len(jobs) != 1 or title != snapshot_title:
            raise AssertionError('Only the initial empty reference inventory may run.')
        frame.working = True
        try:
            value = operation()
        except Exception as exc:
            failed(exc)
            raise
        else:
            done(value)
        finally:
            frame.working = False
        return True

    def descendants(window):
        yield window
        for child in window.GetChildren():
            yield from descendants(child)

    # Real ReferenceReview type; its metadata is explicitly a synthetic UI
    # record. No file exists at this path, and no store mutation is allowed.
    source_name = 'Synthetic {reference} & Україна.wav'
    review = ReferenceReview(root / source_name, (), 'a' * 64, 144044,
        dict(peak=.125, clipped=False, frames=72000, sample_rate=24000,
             channels=1, duration_seconds=3.0),
        dict(kind='file', name=source_name))
    unrelated_review = replace(review, sha256='b' * 64)
    consent_fields = ('local', 'export_permission', 'listened', 'warnings', 'languages_listened')
    literal_fields = {'name': 'Name {opaque} & Україна',
                      'speaker': 'Speaker {identity} & Co',
                      'statement': 'Synthetic rights {literal}; no real recording.'}

    try:
        check(prefix + 'host_idle', not frame.working and not frame.cancel_event.is_set())
        frame.run_job = run_inert
        frame.operation_progress = None
        view = VoiceProfilesDialog(frame, store=store)
        check(prefix + 'native_dialog', isinstance(view.dialog, wx.Dialog))
        expected = ('Керовані голосові референси' if language == 'uk' else 'Managed voice references')
        check(prefix + 'title_and_name', view.dialog.GetTitle() == view.dialog.GetName() == expected)
        check(prefix + 'field_and_button_counts', len(view.fields) == 16 and len(view.buttons) == 16)
        check(prefix + 'profile_name', view.fields['name'].GetName() ==
              ('Назва профілю' if language == 'uk' else 'Profile name'))
        check(prefix + 'save_name', view.buttons['save'].GetName() ==
              ('Зберегти новий профіль' if language == 'uk' else 'Save new profile'))
        check(prefix + 'default_language_and_authority',
              view.fields['languages'].GetValue() == 'uk' and view.fields['authority'].GetSelection() == 0)
        check(prefix + 'password_style', bool(view.fields['password'].GetWindowStyleFlag() & wx.TE_PASSWORD))
        for key in consent_fields:
            control = view.fields[key]
            check(prefix + 'consent_name.' + key,
                  isinstance(control, wx.CheckBox) and bool(control.GetLabel())
                  and control.GetName() == control.GetLabel())
            check(prefix + 'consent_unchecked.' + key, control.GetValue() is False)
        captions = [window.GetLabel() for window in descendants(view.dialog)
                    if isinstance(window, (wx.StaticText, wx.Button))]
        mnemonics = [match.group(1).lower() for label in captions
                     if (match := re.search(r'&([A-Za-z])', label))]
        check(prefix + 'mnemonics_unique', len(mnemonics) == len(set(mnemonics)) == 18)
        check(prefix + 'initial_inventory_only', jobs == [snapshot_title] and store.snapshots == 1)

        def exercise(later, finish):
            check(prefix + 'modal_event_loop', view.dialog.IsModal())
            for key, value in literal_fields.items():
                view.fields[key].ChangeValue(value)
            for key in ('local', 'listened', 'warnings', 'languages_listened'):
                view.fields[key].SetValue(True)
            view._reviewed(review)
            check(prefix + 'typed_review_admitted', view.review is review and view.buttons['save'].IsEnabled())
            check(prefix + 'review_source_literal', source_name in view.details.GetValue())
            check(prefix + 'review_hash_literal', review.sha256 in view.details.GetValue())
            check(prefix + 'review_clears_consent', all(view.fields[key].GetValue() is False
                  for key in ('local', 'listened', 'warnings', 'languages_listened')))
            check(prefix + 'literal_user_fields', all(view.fields[key].GetValue() == value
                  for key, value in literal_fields.items()))

            for state in ('busy', 'projecting', 'closing', 'stale'):
                try:
                    if state == 'busy':
                        view.session.busy = True
                    elif state == 'projecting':
                        view._projecting = True
                    elif state == 'closing':
                        view.session.close_requested = True
                    else:
                        frame.library = SimpleNamespace(root=root)
                    view.controls()
                    check(prefix + state + '.save_disabled', not view.buttons['save'].IsEnabled())
                    # Deliberate native command injection proves that a disabled
                    # button's handler still rejects this synthetic state.
                    _command(wx, view.buttons['save'], require_enabled=False)
                    view._reviewed(unrelated_review)
                    check(prefix + state + '.no_work', jobs == [snapshot_title]
                          and not forbidden and view.review is review)
                finally:
                    frame.library = old_library
                    view.session.busy = view.session.close_requested = False
                    view._projecting = False
                    view.controls()

            _command(wx, view.buttons['new'])
            check(prefix + 'new_reference_withdraws_review',
                  view.review is None and not view.buttons['save'].IsEnabled())
            check(prefix + 'new_reference_prompt', view.details.GetValue() ==
                  ('Виберіть або запишіть локальний референс PCM16 WAV.' if language == 'uk'
                   else 'Choose or record a local PCM16 WAV reference.'))
            check(prefix + 'no_playback_or_store_write',
                  view.player.path is None and not forbidden and jobs == [snapshot_title])
            finish()

        _native_modal(wx, app, view.dialog, view.show, view.buttons['close'],
                      exercise, check, prefix.rstrip('.'), timeout_ms=15000)
        app.Yield()
        check(prefix + 'native_window_destroyed', not view.dialog or view.dialog.IsBeingDeleted())
        check(prefix + 'owned_player_closed', view._cleanup_owner is not None
              and view._cleanup_owner.quiescent and view.player.status().state == 'closed')
        check(prefix + 'no_domain_mutation', not forbidden and store.snapshots == 1
              and jobs == [snapshot_title] and not review.path.exists())
    finally:
        frame.library = old_library
        frame.run_job = old_job
        frame.working = old_working
        if old_progress is absent:
            if hasattr(frame, 'operation_progress'):
                del frame.operation_progress
        else:
            frame.operation_progress = old_progress
        if view is not None:
            view.player.close()
            if view.dialog and not view.dialog.IsBeingDeleted():
                view.dialog.Destroy()
            app.Yield()


def run(args, result):
    if sys.platform != 'win32':
        raise RuntimeError('This smoke requires actual Windows wx controls.')
    if not re.fullmatch(r'[0-9a-f]{40}', args.expected_source_commit):
        raise ValueError('Supply the complete expected Git source commit.')
    source = Path(args.expected_source_root).resolve(strict=True)
    project = source.parent
    actual = subprocess.check_output(
        ['git', '-C', str(project), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != args.expected_source_commit:
        raise RuntimeError('The source checkout differs from the expected commit.')

    import wx
    import carr_library
    from carr_library import application, runtime_settings
    from carr_library.ui import citation_labels, citation_styles_dialog
    from carr_library.ui import studio_dialog_language, translation_dialog, translation_labels
    from carr_library.ui import engine_settings, engine_settings_labels, transcription_dialog
    from carr_library.ui import search_panel, search_model, search_labels, search_result_notices, federated_search
    from carr_library.ui import voice_profiles as voice_profiles_module, voice_profile_labels
    from carr_library.audio import voice_profiles as voice_store, player as audio_player
    from carr_library.ui._vendor.wx_grid import grid
    from carr_library.search import federated

    modules = (carr_library, application, runtime_settings, citation_labels, citation_styles_dialog,
               studio_dialog_language, translation_dialog, translation_labels, engine_settings,
               engine_settings_labels, transcription_dialog, search_panel, search_model, search_labels,
               search_result_notices, federated_search, grid, federated, voice_profiles_module,
               voice_profile_labels, voice_store, audio_player)
    result.update(source_commit=actual, python=sys.version, platform=platform.platform(),
                  wx_version=wx.version(), module_files={}, native_scenarios=[
                      'citation', 'translation', 'engine', 'search_grid', 'search_center', 'voice'],
                  domain_inputs={
                      'engine': 'Synthetic validated EngineProfile and inert store; no engine execution.',
                      'voice': 'Synthetic typed ReferenceReview; no reference file, playback or cloning.',
                      'search_grid': 'Synthetic typed Hit with native clipboard scope checks.',
                      'search_center': 'Real retained synthetic TXT sources and local phrase search.'})
    for module in modules:
        path = Path(module.__file__).resolve(strict=True)
        if not path.is_relative_to(source / 'carr_library'):
            raise RuntimeError('An application module was imported outside the exact source checkout.')
        relative = path.relative_to(project).as_posix()
        committed = subprocess.check_output(['git', '-C', str(project), 'show',
                                            actual + ':carr-library/' + relative])
        raw = path.read_bytes()
        if raw != committed:
            raise RuntimeError('An imported application file differs from its committed bytes.')
        result['module_files'][relative] = sha256(raw).hexdigest()

    def check(identity, condition):
        result['checks'].append({'check': identity, 'status': 'PASS' if condition else 'FAIL'})
        if not condition:
            raise AssertionError(identity)

    class NoExecutor:
        def submit(self, *args, **kwargs):
            raise AssertionError('Opening the dialog must not render or export a bibliography.')

    class EmptyTranslationService:
        def __init__(self, root):
            self.root = root
            self.inventory_reads = 0

        def available_profiles(self):
            self.inventory_reads += 1
            return ()

        def __getattr__(self, name):
            raise AssertionError('Opening the dialog cannot invoke translation: ' + name)

    def descendants(window):
        yield window
        for child in window.GetChildren():
            yield from descendants(child)

    app = wx.App(False)
    literal = 'Original {name} & Джерело — Ångström\nNo selected text is sent.'
    original_title = 'Власна {title} & source'
    with TemporaryDirectory(prefix='resonance-dialog-locale-') as temporary:
        root = Path(temporary).resolve()
        for language in ('en', 'uk'):
            frame = wx.Frame(None, title='Synthetic locale smoke')
            frame.ui_language = language
            frame.library = SimpleNamespace(root=root)
            frame.cancel_event = Event()
            frame.working = frame._closing = False
            def no_job(*args, **kwargs):
                raise AssertionError('Opening the dialog must not start an operation.')
            frame.run_job = no_job
            parent = wx.Panel(frame)
            citation = None
            try:
                citation = citation_styles_dialog.create_citation_styles_dialog(parent,
                    SimpleNamespace(library=frame.library, workspace='synthetic-library'),
                    selected_identity='synthetic-reference', executor=NoExecutor())
                prefix = 'citation.' + language + '.'
                expected_title = ('Стилі цитування та бібліографія' if language == 'uk'
                                  else 'Citation styles and bibliography')
                check(prefix + 'native_dialog', isinstance(citation, wx.Dialog))
                check(prefix + 'title', citation.GetTitle() == expected_title)
                check(prefix + 'name', citation.GetName() == expected_title)
                check(prefix + 'style_name', citation.style_choice.GetName() ==
                      ('Стиль цитування' if language == 'uk' else 'Citation style'))
                check(prefix + 'preview_name', citation.generate.GetName() ==
                      ('Переглянути оформлення' if language == 'uk' else 'Preview formatting'))
                check(prefix + 'status_name', citation.status.GetName() ==
                      ('Стан бібліографічного оформлення' if language == 'uk' else 'Citation formatting status'))
                check(prefix + 'reference_scope', citation.scope_choice.GetSelection() == 1 and
                      citation.scope_choice.GetString(1) ==
                      ('Лише вибране джерело' if language == 'uk' else 'Selected reference only'))
                check(prefix + 'citation_language_unchanged', citation.locale_choice.GetSelection() == 0)
                check(prefix + 'no_render', citation.pending is None and citation.preview is None)
                citation.Destroy()
                citation = None
                app.Yield()

                service = EmptyTranslationService(root)
                errors = []
                active = [True]
                dialog_title = ('Переклад — похідні версії вибраного тексту' if language == 'uk'
                                else 'Translation — selected text derivatives')

                def inspect_and_close():
                    if not active[0]:
                        return
                    dialog = next((window for window in wx.GetTopLevelWindows()
                                   if isinstance(window, wx.Dialog) and window.GetTitle() == dialog_title), None)
                    try:
                        prefix = 'translation.' + language + '.'
                        check(prefix + 'native_dialog', dialog is not None)
                        check(prefix + 'name', dialog.GetName() ==
                              ('Робоче вікно перекладу' if language == 'uk' else 'Translation workspace'))
                        controls = list(descendants(dialog))
                        def named(name):
                            found = [control for control in controls if control.GetName() == name]
                            check(prefix + 'unique_name.' + name, len(found) == 1)
                            return found[0]
                        selected = named('Вибраний текст; оригінали залишаються без змін' if language == 'uk'
                                         else 'Selected text; originals remain unchanged')
                        check(prefix + 'literal_source', isinstance(selected, wx.TextCtrl) and selected.GetValue() == literal)
                        title = named('Назва перекладу' if language == 'uk' else 'Translation title')
                        check(prefix + 'literal_title', title.GetValue() == original_title)
                        preview = named('Переглянути' if language == 'uk' else 'Preview')
                        check(prefix + 'preview_button', isinstance(preview, wx.Button))
                        close = named('Закрити' if language == 'uk' else 'Close')
                        check(prefix + 'close_button', isinstance(close, wx.Button) and close.GetId() == wx.ID_CLOSE)
                        status = named('Перегляд, перелік мов і стан оплати' if language == 'uk'
                                       else 'Preview, language inventory and charge status')
                        check(prefix + 'status_language', status.GetValue().startswith(
                            'Необов’язковий локальний перекладач' if language == 'uk' else 'The optional local translator'))
                        check(prefix + 'no_request', service.inventory_reads == 1 and not frame.working)
                    except BaseException as error:
                        errors.append(error)
                    finally:
                        if dialog is not None:
                            dialog.EndModal(wx.ID_CLOSE)

                def timeout():
                    if active[0]:
                        errors.append(TimeoutError('Native translation dialog did not close within five seconds.'))
                        for window in wx.GetTopLevelWindows():
                            if isinstance(window, wx.Dialog) and window.IsModal():
                                window.EndModal(wx.ID_CLOSE)

                watchdog = wx.CallLater(5000, timeout)
                wx.CallAfter(inspect_and_close)
                try:
                    translation_dialog.show_translation(frame, initial_text=literal,
                        title=original_title, service=service)
                finally:
                    active[0] = False
                    watchdog.Stop()
                if errors:
                    raise errors[0]
                app.Yield()
                check('translation.' + language + '.destroyed', not any(
                    isinstance(window, wx.Dialog) and window.GetTitle() == dialog_title
                    for window in wx.GetTopLevelWindows()))
                _native_engine_checks(wx, app, frame, language, root, check)
                _native_search_grid_checks(wx, app, frame, language, root, check)
                _native_federated_checks(wx, app, frame, language, root, check)
                _native_voice_checks(wx, app, frame, language, root, check)
            finally:
                if citation is not None:
                    citation.Destroy()
                frame.Destroy()
                app.Yield()
    if not result['checks'] or any(item['status'] != 'PASS' for item in result['checks']):
        raise AssertionError('At least one native check failed, including callbacks handled by the UI.')
    identities = [item['check'] for item in result['checks']]
    if len(identities) != len(set(identities)):
        raise AssertionError('Native check identities must be unique.')
    result['status'] = 'PASS'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-source-root', required=True)
    parser.add_argument('--expected-source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = {'schema': 'resonance-dialog-locale-smoke/1', 'status': 'FAIL', 'checks': [],
              'boundaries': {'wx': 'real native Windows controls',
                             'domain': 'synthetic inputs and retained-text local search; no inference, provider request or citation render',
                             'automated_input': 'native command events and programmatic focus; no physical keyboard',
                             'nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN',
                             'installed_package': 'NOT_RUN', 'model_quality': 'NOT_RUN'}}
    try:
        run(args, result)
    except Exception as error:
        result['error'] = {'type': type(error).__name__, 'message': str(error)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': result['status'], 'checks': len(result['checks']),
                      'output': str(args.output)}, ensure_ascii=False))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
