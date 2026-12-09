"""Actual Windows wx publication-edition editing and bibliographic import.

Source command: python -B tests/ui/native_res11_academic_edition_smoke.py
    --language en|uk --timeout 90
Uses temporary synthetic books, native widgets and real SQLite transactions.
Button/list events are delivered to production handlers; Tab and Shift+Tab use
wx.UIActionSimulator. Spoken NVDA and installed-package acceptance are separate.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import time
import traceback

from probe_literature_matrix_providers import observe, ROLES


def run_probe(language, timeout):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui import academic_library_dialog as academic_ui
    from carr_library.ui.academic_labels import UK
    from carr_library.ui.studio_dialog_language import dialog_translator

    checks, failures, timers, save_threads = [], [], [], []
    active, completed = [None], [False]
    provider = dict(status='NOT_RUN', rows=[], targets=[],
        value_normalization='CRLF to LF for the multiline source summary only; no trimming',
        nvda='NOT_RUN', manual_keyboard='NOT_RUN')
    gui_thread = threading.get_ident()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False

    gui = ProbeApp(False)

    def fail(message):
        failures.append(message)
        if active[0] is not None and active[0].IsModal():
            active[0].EndModal(wx.ID_CANCEL)
        gui.ExitMainLoop()

    def checked(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)

    def observe_controls(targets):
        checked('provider observation runs once for this flow', provider['status'] == 'NOT_RUN')
        provider.update(status='FAIL', targets=targets)
        remaining = min(15.0, probe_deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError('No time remains for the native provider observation.')
        provider['rows'] = observe(gui, targets, remaining)
        # observe() pumps wx events, including the outer watchdog. Never resume
        # key input or access a modal control after that watchdog has failed.
        if failures:
            return False
        for target, row in zip(targets, provider['rows'], strict=True):
            control = target['control']
            checked(f'{control} provider response is for the requested native handle',
                    row.get('hwnd') == target['hwnd'] and row.get('control') == control)
            uia, msaa = row['uia'], row['msaa']
            checked(f'{control} UIA exposes the exact localized name, role and focus',
                    uia.get('result') == 'OBSERVED' and uia.get('name') == target['expected_name']
                    and uia.get('role') == target['expected_uia_role']
                    and uia.get('enabled') is True and uia.get('focusable') is True
                    and uia.get('has_focus') is target['expected_focus'])
            state = msaa.get('state')
            checked(f'{control} MSAA exposes the exact localized name, role and focus',
                    msaa.get('result') == 'OBSERVED' and msaa.get('name') == target['expected_name']
                    and msaa.get('role') == target['expected_msaa_role']
                    and isinstance(state, int) and not state & 1 and bool(state & 0x100000)
                    and bool(state & 4) is target['expected_focus'])
            if target['value_required']:
                checked(f'{control} MSAA exposes the actual read-only state',
                        bool(state & 0x40) is target['expected_readonly'])
                for layer, actual in (('uia', uia), ('msaa', msaa)):
                    value = actual.get('value_observation', {})
                    method = ('IAccessible.accValue(CHILDID_SELF)' if layer == 'msaa' else
                              'IUIAutomationTextPattern.DocumentRange.GetText'
                              if target['value_pattern'] == 'text' else
                              'IUIAutomationValuePattern.CurrentValue')
                    checked(f'{control} {layer} returns a complete value through the requested API',
                            value.get('result') == 'OBSERVED' and value.get('complete') is True
                            and value.get('method') == method and isinstance(value.get('value'), str))
                    displayed = value['value']
                    if target['value_pattern'] == 'text':
                        displayed = displayed.replace('\r\n', '\n')
                    checked(f'{control} {layer} exposes the complete literal display value',
                            displayed == target['expected_value'])
        provider['status'] = 'PASS'
        return True

    def guarded(callback):
        if failures:
            return
        try:
            callback()
        except BaseException:
            fail(traceback.format_exc())

    def later(callback, delay=80):
        timers.append(wx.CallLater(delay, lambda: guarded(callback)))

    def click(button):
        assert isinstance(button, wx.Button) and button.IsShown() and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    def choose_entry(window, index):
        window.entries.SetSelection(index)
        event = wx.CommandEvent(wx.EVT_LISTBOX.typeId, window.entries.GetId())
        event.SetEventObject(window.entries)
        event.SetInt(index)
        assert window.entries.GetEventHandler().ProcessEvent(event)

    with TemporaryDirectory(prefix='res11-native-academic-edition-') as temporary:
        library = LibraryApp(Path(temporary) / 'Бібліотека')
        workspace = library.create_workspace('Bibliographic publication edition')
        first = library.add_text(workspace, 'Однакова назва — Prameň', 'First original wording.',
            authors=('Автор джерела',), edition='1-ше, оригінальне', language='uk')
        second = library.add_text(workspace, 'Однакова назва — Prameň', 'Second original wording.',
            authors=('Автор джерела',), edition='2-ге, джерельне', language='uk')
        assert first['state'] == second['state'] == 'complete'
        controller = academic_ui.AcademicController(library, workspace)
        original_sources = {item['edition']: library.edition_metadata(workspace, item['edition'])
                            for item in (first, second)}
        original_bytes = {item['asset']: library.assets.resolve(item['asset']).read_bytes()
                          for item in (first, second)}
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='academic-edition-probe')
        frame = wx.Frame(None, title='Publication edition native source probe', size=(900, 850))
        frame.ui_language = language
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        t = dialog_translator(frame, UK)
        _, ReferenceEditor, ImportPreviewDialog, _, _, _ = academic_ui._native_types()
        simulator = wx.UIActionSimulator()
        private_note = 'PRIVATE-NOTE-TOKEN — Особиста нотатка'
        first_label = '2-ге, виправлене; Revised {literal}'
        edited_label = '3-тє, доповнене — Final {literal}'

        def modal(window, action):
            active[0] = window
            later(action, 150)
            try:
                result = window.ShowModal()
                if failures:
                    return False
                checked('native dialog finished with an explicit successful save', result == wx.ID_OK)
                return True
            finally:
                active[0] = None
                window.Destroy()

        def create(values):
            save_threads.append(threading.get_ident())
            return controller.create(values)

        def run_create():
            initial = controller.from_book(first['edition'])
            dialog = ReferenceEditor(frame, save=create, books=controller.books(),
                initial=initial, executor=executor)

            def fill():
                checked('new reference starts with title keyboard focus',
                        wx.Window.FindFocus() is dialog.controls['title'])
                control = dialog.controls['edition']
                label = t('Publication edition as printed; leave empty if unknown')
                checked('publication edition has its localized native accessible name',
                        control.GetName() == label and isinstance(control, wx.TextCtrl))
                preceding = control.GetPrevSibling()
                checked('publication edition follows its associated native static label',
                        isinstance(preceding, wx.StaticText) and preceding.GetLabel() == label)
                checked('From book copies the explicitly selected publication edition',
                        control.GetValue() == original_sources[first['edition']].edition
                        and dialog.raw_values()['edition_id'] == first['edition'])
                dialog.controls['edition_id'].SetSelection(dialog.choice_values['edition_id'].index(second['edition']))
                checked('changing the local source link keeps publication text independent',
                        control.GetValue() == initial['edition']
                        and dialog.raw_values()['edition_id'] == second['edition'])
                control.SetValue(first_label)
                dialog.controls['year'].SetValue('2026')
                dialog.controls['notes'].SetValue(private_note)
                control.SetFocus()
                later(backward)

            def backward():
                checked('native edition control accepts keyboard focus',
                        wx.Window.FindFocus() is dialog.controls['edition'])
                if language == 'uk':
                    names = ('Видання публікації як в оригіналі; залиште порожнім, якщо невідоме',
                             'Рік публікації як у виданні; залиште порожнім, якщо невідомий')
                else:
                    names = ('Publication edition as printed; leave empty if unknown',
                             'Publication year as printed; leave empty if unknown')
                targets = []
                for key, name, value, focused in (
                        ('edition', names[0], first_label, True),
                        ('year', names[1], '2026', False)):
                    handle = int(dialog.controls[key].GetHandle())
                    checked(f'{key} has a native handle for independent provider observation', handle > 0)
                    targets.append(dict(control=key, hwnd=handle, language=language, expected_name=name,
                        expected_uia_role=ROLES['text'][0], expected_msaa_role=ROLES['text'][1],
                        value_pattern='value', value_required=True, expected_value=value,
                        expected_focus=focused, expected_readonly=False))
                if not observe_controls(targets):
                    return
                checked('provider observation preserves the publication-edition focus',
                        wx.Window.FindFocus() is dialog.controls['edition'])
                assert simulator.KeyDown(wx.WXK_SHIFT)
                try:
                    assert simulator.KeyDown(wx.WXK_TAB)
                    assert simulator.KeyUp(wx.WXK_TAB)
                finally:
                    simulator.KeyUp(wx.WXK_SHIFT)
                later(forward)

            def forward():
                checked('Shift+Tab reaches publication year',
                        wx.Window.FindFocus() is dialog.controls['year'])
                assert simulator.KeyDown(wx.WXK_TAB)
                assert simulator.KeyUp(wx.WXK_TAB)
                later(validate_and_save)

            def validate_and_save():
                checked('Tab returns to publication edition',
                        wx.Window.FindFocus() is dialog.controls['edition'])
                dialog.controls['title'].SetValue('')
                click(dialog.save_button)
                checked('invalid save keeps edition and notes with focus on readable status',
                        not dialog.pending and dialog.controls['edition'].GetValue() == first_label
                        and dialog.controls['notes'].GetValue() == private_note
                        and wx.Window.FindFocus() is dialog.status and controller.list() == ())
                dialog.controls['title'].SetValue('Reviewed bibliography — Україна')
                click(dialog.save_button)
                checked('asynchronous save prevents conflicting edition edits',
                        dialog.pending and not dialog.controls['edition'].IsEnabled())

            if not modal(dialog, fill):
                return
            saved, = controller.list()
            checked('real native form saved publication edition and independent source link',
                    saved.edition == first_label and saved.edition_id == second['edition']
                    and saved.notes == private_note)
            checked('native Save ran outside the wx UI thread',
                    len(save_threads) == 1 and save_threads[0] != gui_thread)
            later(lambda: run_edit(saved))

        def run_edit(saved):
            dialog = ReferenceEditor(frame,
                save=lambda values: controller.update(saved, values), books=controller.books(),
                reference=saved, executor=executor, confirm_discard=lambda: False)

            def edit():
                checked('reopened native editor restores publication edition and personal notes',
                        dialog.controls['edition'].GetValue() == first_label
                        and dialog.controls['notes'].GetValue() == private_note)
                dialog.controls['edition'].SetValue(edited_label)
                click(dialog.cancel_button)
                checked('declined discard retains the edited edition and readable status focus',
                        dialog.IsModal() and dialog.controls['edition'].GetValue() == edited_label
                        and wx.Window.FindFocus() is dialog.status
                        and controller.get(saved.id) == saved)
                click(dialog.save_button)

            if not modal(dialog, edit):
                return
            restored = academic_ui.AcademicController(LibraryApp(library.root), workspace).get(saved.id)
            checked('updated publication edition survives application reopen',
                    restored.edition == edited_label and restored.edition_id == second['edition'])
            details = academic_ui.reference_details(restored, translate=t)
            checked('reference details and list distinguish publication edition in selected language',
                    f'{t("Publication edition")}:\n{edited_label}' in details
                    and f'{t("Publication edition")}: {edited_label}' in academic_ui.reference_labels((restored,), translate=t)[0])
            later(run_import)

        def run_import():
            content = json.dumps([
                {'type': 'book', 'title': 'Same imported title', 'edition': '1st'},
                {'type': 'book', 'title': 'Same imported title', 'edition': '2-ге {imported}'},
            ], ensure_ascii=False).encode('utf-8')
            preview = controller.preview(content, 'csl-json')
            before = controller.list()
            dialog = ImportPreviewDialog(frame, controller, preview)

            def review():
                checked('native import opens with focus on selectable references',
                        wx.Window.FindFocus() is dialog.entries)
                checked('preview list distinguishes publications that have the same title',
                        f'{t("Publication edition")}: 1st' in dialog.entries.GetString(0)
                        and f'{t("Publication edition")}: 2-ге {{imported}}' in dialog.entries.GetString(1))
                choose_entry(dialog, 1)
                checked('native selection presents exact publication edition without moving focus',
                        f'{t("Publication edition")}:\n2-ге {{imported}}' in dialog.details.GetValue()
                        and not dialog.details.IsEditable()
                        and wx.Window.FindFocus() is dialog.entries)
                checked('viewing import metadata saves no reference', controller.list() == before)
                dialog.entries.Check(1)
                click(dialog.import_button)

            if not modal(dialog, review):
                return
            imported = [row for row in controller.list() if row.id not in {row.id for row in before}]
            checked('only the explicitly checked edition is imported without a source link',
                    len(imported) == 1 and imported[0].edition == '2-ге {imported}'
                    and imported[0].edition_id is None)
            for format in ('text', 'ris', 'bibtex', 'csl-json', 'csv'):
                exported = controller.export(format=format)
                if format in ('ris', 'bibtex', 'csl-json'):
                    roundtrip = controller.preview(exported.encode('utf-8'), format)
                    retained = any(entry.fields.get('edition') == edited_label for entry in roundtrip.entries)
                else:
                    retained = edited_label in exported
                checked(f'{format} export retains public edition and excludes private notes',
                        retained and 'PRIVATE-NOTE-TOKEN' not in exported)
            checked('all original catalog metadata remains unchanged',
                    original_sources == {identity: library.edition_metadata(workspace, identity)
                                         for identity in original_sources})
            checked('all retained original source bytes remain unchanged',
                    all(library.assets.resolve(asset).read_bytes() == content
                        for asset, content in original_bytes.items()))
            completed[0] = True
            gui.ExitMainLoop()

        probe_deadline = time.monotonic() + timeout
        deadline = wx.CallLater(int(timeout * 1000), lambda: fail('Native academic edition smoke timed out.'))
        later(run_create, 150)
        try:
            gui.MainLoop()
        finally:
            deadline.Stop()
            for timer in timers:
                timer.Stop()
            executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            gui.ProcessPendingEvents()

    result = dict(status='PASS' if completed[0] and provider['status'] == 'PASS' and not failures else 'FAIL',
        language=language, checks=checks, errors=failures,
        native_keyboard='Tab and Shift+Tab via wx.UIActionSimulator',
        native_events='Production button/list handlers via native command events',
        nvda='NOT_RUN', manual_keyboard='NOT_RUN', installed_package='NOT_RUN',
        native_providers=provider,
        provider_helpers_sha256={name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')},
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        source_sha256={'academic_library_dialog': sha256(Path(academic_ui.__file__).read_bytes()).hexdigest()})
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    parser.add_argument('--timeout', type=float, default=90)
    arguments = parser.parse_args()
    if not 1 <= arguments.timeout <= 300:
        parser.error('timeout must be between 1 and 300 seconds')
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Native Windows wx session required.'}))
        return 77
    # This script qualifies this checkout, without depending on an installed wheel.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
    try:
        return run_probe(arguments.language, arguments.timeout)
    except Exception:
        print(json.dumps({'status': 'FAIL', 'errors': [traceback.format_exc()],
                          'nvda': 'NOT_RUN'}, ensure_ascii=False), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
