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
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from types import SimpleNamespace


def _command(wx, control, event_type=None, *, require_enabled=True):
    """Deliver a native command event through the production binding."""
    if require_enabled and not control.IsEnabled():
        raise AssertionError('The requested native command is disabled: ' + control.GetName())
    event = wx.CommandEvent((event_type or wx.EVT_BUTTON).typeId, control.GetId())
    event.SetEventObject(control)
    control.GetEventHandler().ProcessEvent(event)


def _native_modal(wx, app, window, show, close_button, exercise, check, prefix,
                  *, timeout_ms=15000, before_abort=None):
    """Bound the real modal loop and preserve an assertion before cleanup."""
    errors, timers = [], []
    state = {'active': True, 'finished': False}

    def abort(error):
        errors.append(error)
        if before_abort is not None:
            try:
                before_abort()
            except BaseException as cleanup_error:
                errors.append(cleanup_error)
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


def _native_voice_checks(wx, app, frame, language, root, check, provider, observations):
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
    observers = []

    def close_observers():
        failures = []
        for observer in observers:
            try:
                observer.close()
            except Exception as error:
                observer.record['cleanup_error'] = {'type': type(error).__name__, 'message': str(error)}
                failures.append(error)
        if failures:
            raise failures[0]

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

            view.session.busy = True
            view.controls()
            view.report(snapshot_title)
            check(prefix + 'busy.readonly_enabled', view.details.IsEnabled() and view.status.IsEnabled()
                  and not view.details.IsEditable() and not view.status.IsEditable())
            check(prefix + 'busy.mutable_fields_locked', all(not control.IsEnabled()
                  for key, control in view.fields.items() if key not in ('details', 'status')))
            values = {'details': view.details.GetValue(), 'status': view.status.GetValue()}
            observer = provider['NativeControlObservation'](wx, view.dialog, (
                ('details', view.details, translate('Reference identity, measured quality and provenance')),
                ('status', view.status, translate('Voice profile operation status')),
            ), observations)
            observer.record.update(scenario='busy-voice-reference', ui_language=language,
                                   values_before=values)
            observers.append(observer)

            def observed():
                if not observer.advance():
                    later(observed)
                    return
                after = {'details': view.details.GetValue(), 'status': view.status.GetValue()}
                observer.record['values_after'] = after
                check(prefix + 'busy.native_tab_preserves_identity_and_progress',
                      view.session.busy and after == values
                      and not view.details.IsEditable() and not view.status.IsEditable()
                      and all(not control.IsEnabled() for key, control in view.fields.items()
                              if key not in ('details', 'status')))
                view.session.busy = False
                view.controls()
                exercise_states(finish)

            later(observed)

        def exercise_states(finish):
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
                      exercise, check, prefix.rstrip('.'), timeout_ms=15000,
                      before_abort=close_observers)
        app.Yield()
        check(prefix + 'native_window_destroyed', not view.dialog or view.dialog.IsBeingDeleted())
        check(prefix + 'owned_player_closed', view._cleanup_owner is not None
              and view._cleanup_owner.quiescent and view.player.status().state == 'closed')
        check(prefix + 'no_domain_mutation', not forbidden and store.snapshots == 1
              and jobs == [snapshot_title] and not review.path.exists())
    finally:
        primary, cleanup_errors = sys.exc_info()[1], []
        for observer in observers:
            try:
                observer.close()
            except Exception as error:
                observer.record['cleanup_error'] = {'type': type(error).__name__, 'message': str(error)}
                cleanup_errors.append(error)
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
        if cleanup_errors:
            if primary is None:
                raise cleanup_errors[0]
            primary.add_note('Native provider cleanup also failed: ' + str(cleanup_errors[0]))


def _native_voice_corpus_checks(wx, app, frame, language, root, check, provider, observations):
    """Open the production corpus modal with the existing small-PCM review format."""
    import wave
    from carr_library.audio.voiceworkshop_review import VoiceWorkshopReview
    from carr_library.ui.voice_corpus_dialog import show_voice_corpus_review

    expected = ({'title': 'Перевірка голосового корпусу',
                 'position': 'Номер зразка, сесія та стан перевірки',
                 'status': 'Стан перевірки голосового корпусу'} if language == 'uk' else
                {'title': 'Voice corpus review',
                 'position': 'Candidate number, session and review state',
                 'status': 'Voice corpus review status'})
    prefix = 'corpus.' + language + '.'
    audio = Path(root) / ('native-corpus-audio-' + language)
    audio.mkdir()
    source = Path(root) / ('native-corpus-' + language + '.json')
    recording = audio / 'synthetic.wav'
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0' * 8000)
    source.write_text(json.dumps([{
        'id': 'native-candidate', 'audio_path': str(recording), 'source_sha256': 'a' * 64,
        'speaker': 'Synthetic owner', 'session': 'Native review fixture', 'text': 'Аудіотест.',
        'speaker_verified': False, 'text_verified': False, 'clean_verified': False,
        'review_status': 'pending', 'language_id': 'uk',
    }], ensure_ascii=False), encoding='utf-8')
    before = {path.name: sha256(path.read_bytes()).hexdigest() for path in (source, recording)}
    review = VoiceWorkshopReview(source, audio)
    state = {'active': True, 'observer': None, 'dialog': None, 'close_requested': False}
    errors, timers = [], []
    deadline = monotonic() + 15

    def owned_modals():
        return [window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.GetParent() is frame
                and window.GetTitle() == expected['title']]

    def abort(error):
        errors.append(error)
        if state['observer'] is not None:
            try:
                state['observer'].close()
            except BaseException as cleanup_error:
                errors.append(cleanup_error)
        for dialog in owned_modals():
            if dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)

    def poll():
        if not state['active']:
            return
        try:
            if monotonic() >= deadline:
                raise TimeoutError('Native voice corpus accessibility did not settle before its deadline.')
            matches = owned_modals()
            if len(matches) != 1 or not matches[0].IsModal():
                raise AssertionError('The production voice corpus modal was not uniquely opened.')
            dialog = state['dialog'] = matches[0]
            if state['observer'] is None:
                controls = []
                for key in ('position', 'status'):
                    caption = expected[key]
                    found = [window for window in dialog.GetChildren()
                             if isinstance(window, wx.TextCtrl) and window.GetName() == caption]
                    check(prefix + key + '.readonly_control',
                          len(found) == 1 and not found[0].IsEditable())
                    controls.append((key, found[0], caption))
                state['controls'] = controls
                state['values'] = {key: control.GetValue() for key, control, _ in controls}
                state['observer'] = provider['NativeControlObservation'](
                    wx, dialog, controls, observations)
                state['observer'].record.update(scenario='voice-corpus-review', ui_language=language,
                                                values_before=state['values'])
            if not state['observer'].advance():
                timers.append(wx.CallLater(20, poll))
                return
            after = {key: control.GetValue() for key, control, _ in state['controls']}
            state['observer'].record['values_after'] = after
            check(prefix + 'native_tab_preserves_readonly_identity_and_status',
                  after == state['values'] and all(not control.IsEditable()
                  for _, control, _ in state['controls']))
            simulator = wx.UIActionSimulator()
            state['close_requested'] = True
            try:
                if not simulator.KeyDown(wx.WXK_ESCAPE):
                    raise RuntimeError('Windows refused the corpus close key.')
            finally:
                if not simulator.KeyUp(wx.WXK_ESCAPE):
                    raise RuntimeError('Windows refused to release the corpus close key.')
        except BaseException as error:
            abort(error)

    watchdog = wx.CallLater(15000, lambda: abort(
        TimeoutError('The native voice corpus modal exceeded its deadline.')))
    timers.append(wx.CallLater(20, poll))
    try:
        show_voice_corpus_review(SimpleNamespace(dialog=frame, operation_progress=None), review)
    finally:
        state['active'] = False
        watchdog.Stop()
        for timer in timers:
            timer.Stop()
        try:
            if state['observer'] is not None:
                state['observer'].close()
        finally:
            app.Yield()
    if errors:
        raise errors[0]
    check(prefix + 'native_escape_closed_owned_modal', state['close_requested'] and not owned_modals())
    check(prefix + 'review_and_synthetic_sources_unchanged', not review.dirty and review.output is None
          and before == {path.name: sha256(path.read_bytes()).hexdigest() for path in (source, recording)})


def _native_page_context_checks(wx, app, frame, language, root, check):
    """Real context modal and events with typed source evidence and controlled dispatch."""
    from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
    from carr_library.reader.context import Context, open_context
    from carr_library.ui.page_context_dialog import show_page_context

    selection = ('native-context-library', 'native-context-reference', 'native-context-revision')
    identity = Identity(selection[0], 'edition {literal} & original', 'a' * 64, selection[2])
    raw_pages = ('Оригінал {title} & source\nFirst page.',
                 'Second original — сторінка 2.', 'Third original & кінець.')
    anchors = tuple(make_anchor(identity,
        Locator('physical_page', position, 'iv' if position == 1 else None, position == 1),
        text, 0, len(text), Metadata('Автор {name} & author', 'Назва & title'), text_verified=True)
        for position, text in enumerate(raw_pages, 1))
    context = open_context(selection[0], anchors,
        lambda source, location: (source, location, raw_pages[location.index - 1], True))
    assert isinstance(context, Context)
    expected = ({'title': 'Контекст першоджерела', 'status': 'Відомості про сторінку',
                 'reader': 'Оригінальний текст сторінки', 'previous': 'Попередня сторінка',
                 'next': 'Наступна сторінка', 'back': 'Назад',
                 'verifying': 'Перевірка оригінальної сторінки…',
                 'job': 'Перевірка оригінальної сторінки',
                 'refused': 'Перевірка сторінки не розпочалася. Поверніться до пошуку та повторіть спробу.',
                 'unavailable': 'Контекст недоступний або змінений. Поверніться до пошуку та повторіть спробу.'}
                if language == 'uk' else
                {'title': 'Original source context', 'status': 'Page information',
                 'reader': 'Original page text', 'previous': 'Previous page',
                 'next': 'Next page', 'back': 'Back', 'verifying': 'Verifying original page…',
                 'job': 'Verifying original page',
                 'refused': 'Page verification did not start. Return to search and try again.',
                 'unavailable': 'Context unavailable or changed. Return to search and try again.'})

    def descendants(window):
        for child in window.GetChildren():
            yield child
            yield from descendants(child)

    for scenario in ('navigation', 'refused', 'dispatch_exception', 'none_result',
                     'changed_selection', 'closed_pending', 'initial_async'):
        prefix = 'page_context.' + language + '.' + scenario + '.'
        state = {'selection': selection, 'reads': 0, 'active': True, 'finished': False}
        jobs, errors, owned = [], [], []

        def load(*requested):
            assert requested == selection
            state['reads'] += 1
            return context

        def dispatch(title, work, done, failed):
            check(prefix + 'localized_job_title', title == expected['job']) if not jobs else None
            jobs.append(SimpleNamespace(work=work, done=done, failed=failed))
            if scenario == 'refused':
                return None
            if scenario == 'dispatch_exception':
                raise RuntimeError('Synthetic native dispatch refusal {literal}')
            return object()

        def current_dialog():
            return next((window for window in wx.GetTopLevelWindows()
                if isinstance(window, wx.Dialog) and window.GetParent() is frame
                and window.GetTitle() == expected['title'] and window.IsModal()), None)

        def dismiss():
            dialog = current_dialog()
            if dialog is not None:
                dialog.EndModal(wx.ID_CANCEL)

        def inspect():
            if not state['active']:
                return
            try:
                dialog = current_dialog()
                check(prefix + 'native_modal', dialog is not None)
                owned.append(dialog)
                controls = tuple(descendants(dialog))
                def named(key):
                    matches = [item for item in controls if item.GetName() == expected[key]]
                    assert len(matches) == 1, (key, len(matches))
                    return matches[0]
                status, reader = named('status'), named('reader')
                previous, following, back = named('previous'), named('next'), named('back')
                check(prefix + 'native_readonly_source', isinstance(status, wx.TextCtrl)
                      and isinstance(reader, wx.TextCtrl) and not status.IsEditable()
                      and not reader.IsEditable())
                check(prefix + 'native_button_names', all(isinstance(button, wx.Button)
                      for button in (previous, following, back)))
                check(prefix + 'native_mnemonics_and_escape',
                      [button.GetLabel().split('&', 1)[1][0] for button in (previous, following, back)]
                      == ['P', 'N', 'B'] and dialog.GetEscapeId() == wx.ID_CANCEL)
                check(prefix + 'status_focus', wx.Window.FindFocus() is status)

                def shown(position):
                    header = (f'Сторінка контексту {position + 1} з 3' if language == 'uk'
                              else f'Context page {position + 1} of 3')
                    assert reader.GetValue() == raw_pages[position]
                    assert status.GetValue() == header + '\n' + context.pages[position].citation
                    assert previous.IsEnabled() == (position > 0)
                    assert following.IsEnabled() == (position < 2)
                    assert back.IsEnabled() and wx.Window.FindFocus() is status

                if scenario == 'initial_async':
                    check(prefix + 'initial_pending', len(jobs) == 1 and state['reads'] == 0
                          and reader.GetValue() == '' and status.GetValue() == expected['verifying']
                          and not previous.IsEnabled() and not following.IsEnabled() and back.IsEnabled())
                    jobs[0].done(jobs[0].work())
                    shown(0)
                    check(prefix + 'initial_loaded_once', state['reads'] == 1)
                else:
                    shown(0)
                    check(prefix + 'literal_initial_citation', 'p. iv' in status.GetValue()
                          and state['reads'] == 0)
                    _command(wx, following)
                    if scenario in ('refused', 'dispatch_exception'):
                        message = expected['refused'] if scenario == 'refused' else expected['unavailable']
                        check(prefix + 'terminal_dispatch_failure', reader.GetValue() == ''
                              and status.GetValue() == message and back.IsEnabled()
                              and not previous.IsEnabled() and not following.IsEnabled()
                              and wx.Window.FindFocus() is status and state['reads'] == 0)
                    else:
                        check(prefix + 'pending_withdraws_source', len(jobs) == 1 and state['reads'] == 0
                              and reader.GetValue() == '' and status.GetValue() == expected['verifying']
                              and not previous.IsEnabled() and not following.IsEnabled() and back.IsEnabled())
                        if scenario == 'navigation':
                            first = jobs[0]
                            first.done(first.work())
                            shown(1)
                            check(prefix + 'unknown_printed_label_preserved',
                                  'printed page unverified' in status.GetValue())
                            _command(wx, following)
                            second = jobs[-1]
                            first.done(context)
                            first.failed(RuntimeError('Late callback'))
                            check(prefix + 'old_callbacks_cannot_replace_pending',
                                  reader.GetValue() == '' and status.GetValue() == expected['verifying']
                                  and not previous.IsEnabled() and not following.IsEnabled())
                            second.done(second.work())
                            shown(2)
                            first.done(context)
                            first.failed(RuntimeError('Late callback after new page'))
                            shown(2)
                            check(prefix + 'newer_page_survives_old_callbacks', state['reads'] == 2)
                            _command(wx, previous)
                            last = jobs[-1]
                            last.done(last.work())
                            shown(1)
                            check(prefix + 'reverse_navigation_exact_source', state['reads'] == 3)
                        elif scenario == 'none_result':
                            jobs[0].done(None)
                            check(prefix + 'none_never_reloads_source', state['reads'] == 0
                                  and reader.GetValue() == '' and status.GetValue() == expected['unavailable'])
                            jobs[0].done(context)
                            check(prefix + 'settled_failure_cannot_resurrect_source',
                                  reader.GetValue() == '' and status.GetValue() == expected['unavailable'])
                        elif scenario == 'changed_selection':
                            state['selection'] = ('different-library', selection[1], selection[2])
                            jobs[0].done(context)
                            check(prefix + 'changed_selection_rejects_source', state['reads'] == 0
                                  and reader.GetValue() == '' and status.GetValue() == expected['unavailable'])
                        elif scenario != 'closed_pending':
                            raise AssertionError('Unknown native context scenario')
                _command(wx, back)
                state['finished'] = True
            except BaseException as error:
                errors.append(error)
                dismiss()

        def timeout():
            if state['active']:
                errors.append(TimeoutError('Native context modal exceeded five seconds: ' + scenario))
                dismiss()

        watchdog = wx.CallLater(5000, timeout)
        wx.CallAfter(inspect)
        try:
            show_page_context(frame, selection, lambda: state['selection'], load,
                initial_context=None if scenario == 'initial_async' else context, run_job=dispatch)
        finally:
            state['active'] = False
            watchdog.Stop()
            dismiss()
            app.Yield()
        if errors:
            raise errors[0]
        check(prefix + 'back_closed_native_modal', state['finished'])
        check(prefix + 'native_window_destroyed', len(owned) == 1
              and not any(window is owned[0] for window in wx.GetTopLevelWindows()))
        if scenario == 'closed_pending':
            jobs[0].done(context)
            jobs[0].failed(RuntimeError('Callback after native destruction'))
            app.Yield()
            check(prefix + 'callbacks_after_close_ignored', state['reads'] == 0
                  and not any(window is owned[0] for window in wx.GetTopLevelWindows()))


def _native_desktop_search_checks(wx, app, frame, language, root, check):
    """Real DesktopSearchPanel/scoped services; bounded native paging and worker jobs."""
    from threading import get_ident
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame, DesktopSearchPanel

    prefix = 'desktop_search.' + language
    absent = object()
    original = {name: getattr(frame, name, absent)
                for name in ('library', 'active', 'run_job', 'report', 'busy', 'working')}
    library = LibraryApp(root / ('native-desktop-' + language))
    workspace = library.create_workspace('Desktop {literal} & бібліотека')
    foreign = library.create_workspace('Excluded desktop scope')
    collection_name = 'Колекція {literal} & collection'
    collection_id = library.create_collection(workspace, collection_name)
    texts = tuple(f'Needle source segment {number:03d} — оригінал.' for number in range(101))
    assert library.add_text(workspace, 'Desktop {title} & оригінал', '\f'.join(texts),
                            authors=('Автор {literal}',), language='uk')['state'] == 'complete'
    assert library.add_text(foreign, 'Excluded original', 'Needle foreign source.')['state'] == 'complete'
    originals = {p.name: sha256(p.read_bytes()).hexdigest() for p in library.assets_dir.glob('*.txt')}
    assert originals, 'Retained synthetic source files must exist.'
    frame.library, frame.active, frame.working, frame.busy = library, (workspace, None), False, False
    state = dict(alive=True, hold=False, gate=None, errors=[], reports=[], jobs=[], threads=[], pages={})
    frame.report = state['reports'].append
    executor, futures, ui_thread = ThreadPoolExecutor(max_workers=1), [], get_ident()

    def run_job(title, operation, done=None, failed=None, **options):
        assert not frame.working, 'Native desktop source jobs must not overlap.'
        frame.working = True
        frame.cancel_event.clear()
        state['jobs'].append(title)
        gate = Event() if state['hold'] else None
        state['gate'] = gate

        def work():
            state['threads'].append(get_ident())
            if gate is not None and not gate.wait(5):
                raise TimeoutError('The native desktop queued job was not released.')
            return operation()

        def arrived(future):
            def apply():
                if not state['alive']:
                    return
                frame.working = False
                try:
                    try:
                        value = future.result()
                    except Exception as error:
                        if failed is None:
                            raise
                        failed(error)
                    else:
                        if done is not None:
                            done(value)
                except BaseException as error:
                    state['errors'].append(error)
            wx.CallAfter(apply)

        future = executor.submit(work)
        futures.append(future)
        future.add_done_callback(arrived)
        return future

    frame.run_job = run_job
    window = wx.Dialog(frame, title='Synthetic native DesktopSearchPanel host', size=(1100, 950))
    panel = DesktopSearchPanel(window, frame, DesktopFrame._bind(frame, workspace, None))
    panel.set_workspace(workspace)
    close = wx.Button(window, wx.ID_CLOSE, 'Close synthetic desktop host')
    close.Bind(wx.EVT_BUTTON, lambda event: window.EndModal(wx.ID_CLOSE))
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(panel, 1, wx.EXPAND)
    layout.Add(close, 0, wx.ALL, 4)
    window.SetSizer(layout)

    def exercise(later, finish):
        modes = ('Точна фраза', 'Ціле слово', 'Усі слова на одній сторінці',
                 'Тематичний (локальні ключові слова)', 'Семантичний (локальна модель)',
                 'Розширений (AND, OR, NOT, NEAR)') if language == 'uk' else (
                 'Exact phrase', 'Whole word', 'All words on one page',
                 'Thematic (local keywords)', 'Semantic (local model)', 'Advanced (AND, OR, NOT, NEAR)')
        check(prefix + '.native_panel', isinstance(panel, DesktopSearchPanel) and isinstance(panel, wx.Panel))
        check(prefix + '.localized_retrieval_choices', tuple(panel.retrieval.GetStrings()) == modes)
        check(prefix + '.typed_retrieval_tokens', panel.MODES ==
              ('phrase', 'word', 'terms', 'thematic', 'semantic', 'advanced'))
        check(prefix + '.collection_accessible_name', panel.collection.GetName() == (
              'Колекція для пошуку' if language == 'uk' else 'Search collection'))
        check(prefix + '.literal_collection_and_typed_id', panel.collection_ids == [None, collection_id]
              and panel.collection.GetString(0) == ('Усі книжки цієї бібліотеки' if language == 'uk'
                                                   else 'All books in this library')
              and panel.collection.GetString(1) == ('Колекція: ' if language == 'uk' else 'Collection: ')
                  + collection_name)
        labels = ('Автор містить', 'Назва містить', 'Код мови', 'Видання') if language == 'uk' else (
                  'Author contains', 'Title contains', 'Language code', 'Edition')
        check(prefix + '.filter_names_and_keys', tuple(panel.filters) == ('author', 'title', 'language', 'edition')
              and tuple(c.GetName() for c in panel.filters.values()) == labels)
        action_names = ('Створити розширений запит', 'Зберегти вибрану цитату в темі',
                        'Записати незалежну перевірку вибраної сторінки PDF',
                        'Відкрити файл оригінального джерела', 'Попередня сторінка пошуку',
                        'Наступна сторінка пошуку') if language == 'uk' else (
                        'Build advanced query', 'Save selected quotation to topic',
                        'Record independent review of selected PDF page', 'Open original source file',
                        'Previous search page', 'Next search page')
        buttons = tuple(child for child in panel.GetChildren() if isinstance(child, wx.Button))
        for number, name in enumerate(action_names):
            found = [b for b in buttons if b.GetName() == name]
            check(prefix + '.accessible_action.' + str(number), len(found) == 1 and found[0].AcceptsFocusFromKeyboard())
        check(prefix + '.paging_initially_disabled', not panel.previous_search_page.IsEnabled()
              and not panel.next_search_page.IsEnabled())
        panel.query.ChangeValue('Needle')
        _command(wx, panel.go)
        check(prefix + '.real_worker_dispatched', frame.working and len(futures) == 1
              and not panel.previous_search_page.IsEnabled() and not panel.next_search_page.IsEnabled())

        def ready(callback):
            if state['errors']:
                raise state['errors'][0]
            if frame.working:
                later(lambda: ready(callback))
            else:
                callback()

        def rows():
            hits = tuple(panel.model.hits)
            assert all(hit.workspace == workspace and hit.verified for hit in hits)
            return tuple(hit.quote for hit in hits)

        def first():
            state['pages'][1] = rows()
            check(prefix + '.first_page_excludes_foreign_scope', len(state['pages'][1]) == 100
                  and set(state['pages'][1]) <= set(texts) and panel._navigation().number == 1)
            check(prefix + '.localized_first_page_status', panel.status.GetValue().startswith(
                  'Сторінка пошуку 1: результатів — 100.' if language == 'uk' else 'Search page 1: 100 results.'))
            check(prefix + '.localized_continuation_status',
                  ('Можуть залишатися інші джерела; виберіть наступну сторінку пошуку.' if language == 'uk'
                   else 'More sources may remain; choose Next search page.') in panel.status.GetValue())
            check(prefix + '.first_page_controls_and_focus', not panel.previous_search_page.IsEnabled()
                  and panel.next_search_page.IsEnabled() and _native_focus_within(wx, panel.grid.control))
            _command(wx, panel.next_search_page)
            check(prefix + '.paging_disabled_during_worker', frame.working
                  and not panel.previous_search_page.IsEnabled() and not panel.next_search_page.IsEnabled())
            later(lambda: ready(second))

        def second():
            state['pages'][2] = rows()
            check(prefix + '.final_page_no_overlap', len(state['pages'][2]) == 1
                  and not set(state['pages'][1]).intersection(state['pages'][2])
                  and set(state['pages'][1] + state['pages'][2]) == set(texts))
            check(prefix + '.localized_exhaustion_status',
                  ('Пошук у вибраних джерелах завершено.' if language == 'uk'
                   else 'The selected source search is complete.') in panel.status.GetValue()
                  and panel.previous_search_page.IsEnabled() and not panel.next_search_page.IsEnabled())
            _command(wx, panel.previous_search_page)
            later(lambda: ready(previous))

        def previous():
            check(prefix + '.previous_returns_exact_page', rows() == state['pages'][1] and panel._navigation().number == 1)
            state['copied'] = panel.selected()
            quote = next(b for b in buttons if b.GetName() == ('Копіювати цитату' if language == 'uk' else 'Copy quote'))
            _command(wx, quote)
            later(lambda: ready(copied))

        def copied():
            hit = state['copied']
            check(prefix + '.verified_exact_native_clipboard', _clipboard(wx) == hit.quote
                  and panel.selected() == hit and hit.quote in texts)
            statuses = ('Цитату скопійовано',
                        'Цитату скопійовано; вставте перед закриттям, оскільки доступність після виходу не підтверджено.') if language == 'uk' else (
                        'Copied quote', 'Copied quote; paste before closing because availability after exit is not confirmed.')
            check(prefix + '.localized_copy_status_and_focus', panel.status.GetValue() in statuses
                  and wx.Window.FindFocus() is panel.status)
            check(prefix + '.literal_details_and_scope', hit.quote in panel.details.GetValue()
                  and hit.citation in panel.details.GetValue() and panel.bound_workspace == workspace
                  and panel.bound_library is library)
            state['hold'] = True
            _command(wx, panel.go)
            check(prefix + '.queued_search_started', frame.working and state['gate'] is not None)
            panel.query.SetValue('changed {literal} query')
            check(prefix + '.query_edit_withdraws_results', not panel.model.hits
                  and panel.grid.control.GetItemCount() == 0 and panel.details.GetValue() == ''
                  and panel._navigation().number == 0)
            state['gate'].set()
            later(lambda: ready(stale_settled))

        def stale_settled():
            check(prefix + '.late_search_cannot_restore_old_results', not panel.model.hits and not panel.results
                  and panel.details.GetValue() == '' and panel._navigation().number == 0
                  and not panel.next_search_page.IsEnabled())
            check(prefix + '.real_worker_thread_boundary', bool(state['threads'])
                  and all(thread != ui_thread for thread in state['threads']))
            check(prefix + '.source_files_unchanged', originals == {
                  p.name: sha256(p.read_bytes()).hexdigest() for p in library.assets_dir.glob('*.txt')})
            finish()

        later(lambda: ready(first))

    def show():
        try:
            return window.ShowModal()
        finally:
            state['alive'] = False
            window.Destroy()

    try:
        _native_modal(wx, app, window, show, close, exercise, check, prefix, timeout_ms=45000)
    finally:
        state['alive'] = False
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
            for name, value in original.items():
                if value is absent:
                    if hasattr(frame, name):
                        delattr(frame, name)
                else:
                    setattr(frame, name, value)
            frame.cancel_event.clear()


def _native_paged_search_checks(wx, app, frame, language, root, check):
    """Actual PagedSearchPanel and verified-source modal with real scoped reads."""
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.paged_search_panel import PagedSearchPanel

    prefix = 'paged_search.' + language
    original_library = frame.library
    library = LibraryApp(root / ('native-paged-' + language))
    workspace = library.create_workspace('Paged {literal} & бібліотека')
    foreign = library.create_workspace('Changed paged scope')
    raw = 'Needle оригінал {literal} & source.\nExact retained text.'
    assert library.add_text(workspace, 'Назва {literal} & original', raw, language='uk')['state'] == 'complete'
    originals = {p.name: sha256(p.read_bytes()).hexdigest() for p in library.assets_dir.glob('*.txt')}
    assert originals, 'Retained synthetic source files must exist.'
    frame.library = library
    services = DesktopFrame._bind(frame, workspace, None)
    window = wx.Dialog(frame, title='Synthetic native PagedSearchPanel host', size=(900, 850))

    class HostedPagedPanel(PagedSearchPanel):
        def __init__(self):
            self.frame = frame
            super().__init__(window, services.search, services.load_context,
                             verified_copy=services.verified_copy)

    panel = HostedPagedPanel()
    panel.set_workspace(workspace)
    close = wx.Button(window, wx.ID_CLOSE, 'Close synthetic paged host')
    close.Bind(wx.EVT_BUTTON, lambda event: window.EndModal(wx.ID_CLOSE))
    layout = wx.BoxSizer(wx.VERTICAL)
    layout.Add(panel, 1, wx.EXPAND)
    layout.Add(close, 0, wx.ALL, 4)
    window.SetSizer(layout)

    def exercise(later, finish):
        check(prefix + '.native_panel', isinstance(panel, PagedSearchPanel) and isinstance(panel, wx.Panel))
        more_name = 'Докладніше' if language == 'uk' else 'More'
        more = next(c for c in panel.GetChildren() if isinstance(c, wx.Button) and c.GetName() == more_name)
        _command(wx, more)
        check(prefix + '.localized_invalid_selection_and_focus', panel.status.GetValue() == (
              'Виберіть один результат в активній бібліотеці' if language == 'uk'
              else 'Select one result in the active library') and wx.Window.FindFocus() is panel.status)
        panel.query.ChangeValue('Needle')
        _command(wx, panel.go)
        selected = panel.selected()
        check(prefix + '.real_scoped_search', len(panel.model.hits) == 1 and selected.workspace == workspace
              and bool(selected.quote) and bool(selected.citation) and selected.quote in raw and selected.verified)

        def context_visit(stale):
            case = 'changed_scope' if stale else 'normal_return'
            errors, seen, active = [], [], [True]
            title = 'Контекст першоджерела' if language == 'uk' else 'Original source context'

            def current():
                return next((item for item in wx.GetTopLevelWindows()
                    if isinstance(item, wx.Dialog) and item.GetParent() is panel
                    and item.GetTitle() == title and item.IsModal()), None)

            def dismiss():
                dialog = current()
                if dialog is not None:
                    dialog.EndModal(wx.ID_CANCEL)

            def inspect():
                if not active[0]:
                    return
                try:
                    dialog = current()
                    check(prefix + '.' + case + '.native_context', dialog is not None)
                    seen.append(dialog)
                    controls = tuple(dialog.GetChildren())
                    reader_name = 'Оригінальний текст сторінки' if language == 'uk' else 'Original page text'
                    status_name = 'Відомості про сторінку' if language == 'uk' else 'Page information'
                    back_name = 'Назад' if language == 'uk' else 'Back'
                    reader = next(c for c in controls if c.GetName() == reader_name)
                    status = next(c for c in controls if c.GetName() == status_name)
                    back = next(c for c in controls if c.GetName() == back_name)
                    check(prefix + '.' + case + '.literal_verified_context', isinstance(reader, wx.TextCtrl)
                          and not reader.IsEditable() and reader.GetValue() == raw
                          and selected.citation in status.GetValue())
                    check(prefix + '.' + case + '.native_status_focus', wx.Window.FindFocus() is status)
                    if stale:
                        panel.set_workspace(foreign)
                    _command(wx, back)
                except BaseException as error:
                    errors.append(error)
                    dismiss()

            def timeout():
                if active[0]:
                    errors.append(TimeoutError('Native Paged source context exceeded five seconds.'))
                    dismiss()

            watchdog = wx.CallLater(5000, timeout)
            wx.CallAfter(inspect)
            try:
                _command(wx, more)
            finally:
                active[0] = False
                watchdog.Stop()
                dismiss()
                app.Yield()
            if errors:
                raise errors[0]
            check(prefix + '.' + case + '.native_context_destroyed', len(seen) == 1
                  and not any(item is seen[0] for item in wx.GetTopLevelWindows()))

        context_visit(False)
        check(prefix + '.normal_return_preserves_selection_and_focus', panel.selected() == selected
              and selected.quote in panel.details.GetValue() and _native_focus_within(wx, panel.grid.control))
        context_visit(True)
        check(prefix + '.changed_scope_does_not_restore_old_row', panel.model.workspace == foreign
              and panel.grid.control.GetItemCount() == 0 and not panel.model.hits and panel.details.GetValue() == '')
        check(prefix + '.source_files_unchanged', originals == {
              p.name: sha256(p.read_bytes()).hexdigest() for p in library.assets_dir.glob('*.txt')})
        finish()

    def show():
        try:
            return window.ShowModal()
        finally:
            window.Destroy()

    try:
        _native_modal(wx, app, window, show, close, exercise, check, prefix, timeout_ms=20000)
    finally:
        frame.library = original_library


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
    from carr_library.ui import voice_profiles as voice_profiles_module, voice_profile_labels, voice_corpus_dialog
    from carr_library.audio import voiceworkshop_review
    from carr_library.audio import voice_profiles as voice_store, player as audio_player
    from carr_library.ui._vendor.wx_grid import grid
    from carr_library.search import federated
    from carr_library.ui import page_context_dialog
    from carr_library.ui import desktop_app, paged_search_panel, search_paging, scope_bindings
    from carr_library.reader import context as context_module
    from carr_library.citations import anchors as anchors_module

    modules = (carr_library, application, runtime_settings, citation_labels, citation_styles_dialog,
               studio_dialog_language, translation_dialog, translation_labels, engine_settings,
               engine_settings_labels, transcription_dialog, search_panel, search_model, search_labels,
               search_result_notices, federated_search, grid, federated, voice_profiles_module,
               voice_profile_labels, voice_store, audio_player, page_context_dialog,
               context_module, anchors_module, desktop_app, paged_search_panel, search_paging, scope_bindings,
               voice_corpus_dialog, voiceworkshop_review)
    result.update(source_commit=actual, python=sys.version, platform=platform.platform(),
                  wx_version=wx.version(), module_files={}, native_scenarios=[
                      'citation', 'translation', 'engine', 'search_grid', 'search_center', 'voice',
                      'page_context', 'desktop_search', 'paged_search'],
                  domain_inputs={
                      'engine': 'Synthetic validated EngineProfile and inert store; no engine execution.',
                      'voice': 'Synthetic typed ReferenceReview; no reference file, playback or cloning.',
                      'search_grid': 'Synthetic typed Hit with native clipboard scope checks.',
                      'search_center': 'Real retained synthetic TXT sources and local phrase search.',
                      'page_context': 'Real typed source anchors and Context; controlled callback dispatch, not a live worker.',
                      'desktop_search': 'Production DesktopSearchPanel and DesktopFrame scoped services; retained synthetic TXT, real ThreadPool jobs and controlled host.',
                      'paged_search': 'Production PagedSearchPanel, scoped retained-source reads and real nested context modal.'})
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

    provider_path = Path(__file__).resolve().parents[1] / 'tests/ui/probe_catalog_quality_providers.py'
    for path in (Path(__file__).resolve(), provider_path):
        relative = path.relative_to(project).as_posix()
        committed = subprocess.check_output(['git', '-C', str(project), 'show',
                                            actual + ':carr-library/' + relative])
        if path.read_bytes() != committed:
            raise RuntimeError('A native accessibility probe differs from its committed bytes.')
        result.setdefault('helper_files', {})[relative] = sha256(committed).hexdigest()
    provider = runpy.run_path(str(provider_path))
    observations = result.setdefault('provider_observations', [])
    if args.voice_only:
        result['native_scenarios'] = ['voice', 'voice_corpus']
        result['domain_inputs'] = {
            'voice': 'Existing synthetic typed ReferenceReview and busy-state projection; no inference or playback.',
            'voice_corpus': 'Actual VoiceWorkshopReview over generated silent PCM; no listening, approval or export.'}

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
                if args.voice_only:
                    _native_voice_checks(wx, app, frame, language, root, check, provider, observations)
                    _native_voice_corpus_checks(wx, app, frame, language, root, check, provider, observations)
                    continue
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
                _native_voice_checks(wx, app, frame, language, root, check, provider, observations)
                _native_page_context_checks(wx, app, frame, language, root, check)
                _native_desktop_search_checks(wx, app, frame, language, root, check)
                _native_paged_search_checks(wx, app, frame, language, root, check)
            finally:
                if citation is not None:
                    citation.Destroy()
                frame.Destroy()
                app.Yield()
    expected = ([('busy-voice-reference', 'en'), ('voice-corpus-review', 'en'),
                 ('busy-voice-reference', 'uk'), ('voice-corpus-review', 'uk')] if args.voice_only else
                [('busy-voice-reference', 'en'), ('busy-voice-reference', 'uk')])
    check('native_provider_inventory_complete',
          [(row.get('scenario'), row.get('ui_language')) for row in observations] == expected
          and all(row.get('status') == 'PASS' for row in observations))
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
    parser.add_argument('--voice-only', action='store_true',
                        help='Only the source-bound voice-reference and corpus accessibility scenarios.')
    args = parser.parse_args()
    result = {'schema': 'resonance-dialog-locale-smoke/1', 'status': 'FAIL', 'checks': [],
              'boundaries': {'wx': 'real native Windows controls',
                             'domain': 'synthetic inputs and retained-text local search; no inference, provider request or citation render',
                             'automated_input': 'native command events, native Tab and Escape for voice accessibility; no physical keyboard',
                             'nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN',
                             'installed_package': 'NOT_RUN', 'model_quality': 'NOT_RUN'}}
    try:
        run(args, result)
    except Exception as error:
        result['error'] = {'type': type(error).__name__, 'message': str(error),
                           'notes': list(getattr(error, '__notes__', ()))}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': result['status'], 'checks': len(result['checks']),
                      'output': str(args.output)}, ensure_ascii=False))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
