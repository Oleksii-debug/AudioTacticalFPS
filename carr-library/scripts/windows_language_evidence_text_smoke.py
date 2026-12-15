"""Source-only native long-text qualification for the language evidence view.

Uses the real dialog and controller with explicitly synthetic report/inventory
metadata. A separate process reads actual UIA/MSAA providers. No voice discovery,
model inference, independent language qualification, physical input or NVDA
acceptance is claimed. No application wheel is built or installed.
"""
from argparse import ArgumentParser
import ctypes
from ctypes import wintypes
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import sys
from threading import Event
from time import monotonic, sleep
import traceback

ROOT = Path(__file__).resolve().parents[1]
NAMES = {
    'en': ('Selected language and all capability evidence',
           'Separately enumerated local voices and adapter notices'),
    'uk': ('Вибрана мова й усі докази можливостей',
           'Окремо перелічені локальні голоси та повідомлення адаптерів'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_native(report):
    import wx
    from carr_library.audio.engines import Voice
    from carr_library.language_qualification import parse_run_evidence
    from carr_library.ui.language_matrix import (
        InstalledVoiceInventory, LanguageMatrixController, _native_dialog_type,
    )
    from windows_basic_desktop_dialog_smoke import observe_native, provider_conformance

    errors = []

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            return False

    gui = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClassNameW.restype = ctypes.c_int
    frame = dialog = None
    report.update(wx=wx.version(), fixture='SYNTHETIC_REPORT_AND_VOICE_METADATA',
                  control_route='REAL_DIALOG_CONSTRUCTOR_AND_FILTER_WITH_EXPLICIT_FIXTURE_REFRESH')

    def observe(phase, field, expected, *, label, long):
        require(field.GetValue() == expected, 'Native control value differs from the complete controller text.')
        require(bool(field.GetWindowStyleFlag() & wx.TE_RICH2), 'Dynamic evidence needs its native RichEdit provider.')
        units = len(expected.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le')) // 2
        require((units > 4096) is long, 'The fixture does not exercise the declared text-length boundary.')
        dialog.Raise()
        field.SetFocus()
        until = monotonic() + 10
        while not field.HasFocus() and monotonic() < until:
            gui.Yield()
            sleep(.01)
        gui.Yield()
        require(field.HasFocus(), 'Native evidence field focus did not settle.')
        native_class = ctypes.create_unicode_buffer(256)
        require(user.GetClassNameW(field.GetHandle(), native_class, len(native_class)) > 0,
                'The actual native control class was not available.')
        require(native_class.value.casefold() in ('richedit20w', 'richedit50w'), 'Expected an actual native RichEdit control.')
        target = dict(control=phase, hwnd=int(field.GetHandle()), expected_name=label,
            expected_value=expected, expected_focus=True, expected_readonly=True,
            expected_uia_role=50030, expected_msaa_role=42, value_pattern='text',
            native_class=native_class.value)
        stage = dict(phase=phase, status='FAIL', target=target, rows=[])
        report['provider_stages'].append(stage)
        stage['rows'] = observe_native(gui, [target], 20)
        require(len(stage['rows']) == 1, 'Expected one independent native provider observation.')
        stage['coverage'] = provider_conformance(target, stage['rows'][0], allow_legacy_limit=True)
        require(stage['coverage']['uia']['complete'] is True, 'Complete UIA text is mandatory.')
        stage['status'] = 'PASS'

    try:
        frame = wx.Frame(None, title='Synthetic language evidence text qualification')
        frame.ui_language = report['language']
        frame.cancel_event = Event()
        frame.library = object()
        frame.working = frame.busy = frame._closing = False
        gui.SetTopWindow(frame)
        frame.Show()
        controller = LanguageMatrixController()
        dialog = _native_dialog_type()(frame, controller)
        dialog.Show()
        gui.Yield()
        details, inventory = dialog.details, dialog.inventory
        handles = (int(details.GetHandle()), int(inventory.GetHandle()))
        details_label, inventory_label = NAMES[report['language']]
        dialog.search.ChangeValue('Українська')
        dialog.filter()
        selected, = dialog.rows
        original = controller.details(selected, dialog.tr)
        observe('details_short', details, original, label=details_label, long=False)
        records = [dict(language_id=selected.language.id, capability='asr', locale='uk-UA',
            engine='Synthetic metadata engine', runtime_identity='Preserved {identity}',
            source_commit='a' * 40, proof_sha256=str(index) * 64,
            result='failed' if index == 1 else 'passed',
            detail=('Доказ 𝄞 {literal} ' * 90) + f' exact tail {index}')
            for index in (1, 2, 3)]
        observations = parse_run_evidence(dict(schema='carr.language-run-evidence/1',
            catalog_sha256=controller.catalog.source.sha256, observations=records), controller.catalog)
        controller.set_evidence(observations)
        dialog.filter()
        extended = controller.details(dialog.rows[0], dialog.tr)
        require(all(row['detail'] in extended and row['proof_sha256'] in extended for row in records),
                'Imported literal evidence was not preserved.')
        observe('details_long', details, extended, label=details_label, long=True)
        controller.set_evidence(())
        dialog.filter()
        observe('details_short_restored', details, original, label=details_label, long=False)
        voices = tuple(Voice(f'fixture:{index}', 'Довгий {голос} 𝄞 ' * 180,
            ('uk-UA',), 'Synthetic fixture', license='Unchanged metadata license') for index in range(3))
        controller.set_inventory(InstalledVoiceInventory(voices, ('Unchanged {adapter notice}',), 'synthetic'))
        # Explicit fixture refresh: the same field used by the real completion
        # handler receives controller output. No installed enumeration is claimed.
        inventory.ChangeValue(controller.inventory_text(dialog.tr))
        inventory.SetInsertionPoint(0)
        dialog.tabs.SetSelection(1)
        gui.Yield()
        observe('inventory_long', inventory, controller.inventory_text(dialog.tr), label=inventory_label, long=True)
        controller.set_inventory(InstalledVoiceInventory((), (), 'synthetic'))
        inventory.ChangeValue(controller.inventory_text(dialog.tr))
        inventory.SetInsertionPoint(0)
        observe('inventory_short_restored', inventory, controller.inventory_text(dialog.tr), label=inventory_label, long=False)
        require(handles == (int(dialog.details.GetHandle()), int(dialog.inventory.GetHandle())),
                'Dynamic evidence updates recreated a native control.')
        require(controller.matrix.summary()['qualified_entries'] == 0, 'Metadata must not qualify a language.')
        require(not errors, '\n'.join(errors))
        report.update(native_controls_preserved=True, qualified_languages=0)
    finally:
        if dialog is not None:
            dialog.shutdown()
            dialog.Destroy()
        if frame is not None:
            frame.Destroy()
        gui.Yield()
        del activation


def run_busy_native(report):
    """Actual wx controls, synthetic metadata and deterministic queued callbacks."""
    from tempfile import TemporaryDirectory
    import wx
    from carr_library.ui.language_matrix import (
        InstalledVoiceInventory, LanguageMatrixController, _native_dialog_type,
        parse_run_evidence,
    )
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    frame = dialog = None
    jobs = []
    reading, requested, cancelled, inventory_phase, inventory_done = {
        'en': ('Reading local language execution evidence',
               'Cancellation requested for the current local operation.',
               'Local evidence was not updated. The evidence load was cancelled.',
               'Enumerating configured local adapters. The canonical language selection is unchanged.',
               'Local inventory updated:'),
        'uk': ('Читання локальних доказів виконання для мов',
               'Запитано скасування поточної локальної операції.',
               'Локальні докази не оновлено. Завантаження доказів виконання скасовано.',
               'Перелік налаштованих локальних адаптерів. Канонічний вибір мов не змінено.',
               'Локальний реєстр оновлено:'),
    }[report['language']]
    report.update(fixture='SYNTHETIC_LOCAL_REPORT_AND_CONTROLLED_CALLBACKS',
                  control_route='REAL_WX_DIALOG_BUTTON_AND_TEXT_EVENTS',
                  native_file_picker='NOT_RUN', actual_worker_inventory='NOT_RUN',
                  independent_uia_msaa='NOT_RUN', busy_stages=[])

    def click(control):
        require(control.IsEnabled(), 'Expected enabled native button.')
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, control.GetId())
        event.SetEventObject(control)
        control.GetEventHandler().ProcessEvent(event)
        gui.Yield()

    def filtered(value):
        dialog.search.SetFocus()
        dialog.search.ChangeValue(value)
        event = wx.CommandEvent(wx.EVT_TEXT.typeId, dialog.search.GetId())
        event.SetEventObject(dialog.search)
        control = dialog.search
        control.GetEventHandler().ProcessEvent(event)
        gui.Yield()
        require(wx.Window.FindFocus() is control, 'Filter stole native input focus.')

    def status(phase, expected, pending):
        require(dialog.status.GetValue() == expected, phase + ': ' + repr(dialog.status.GetValue()))
        require(dialog.status.IsEnabled() and not dialog.status.IsEditable(),
                'The status must remain readable and readonly.')
        require(dialog.pending == pending and dialog.cancel_button.IsEnabled() == pending,
                'Incorrect pending/Stop state.')
        require(dialog.refresh_button.IsEnabled() != pending and
                dialog.evidence_button.IsEnabled() != pending, 'Incorrect operation admission controls.')
        require(dialog.search.IsEnabled(), 'Filtering must remain available.')
        report['busy_stages'].append(dict(phase=phase, status='PASS', text=expected, pending=pending))

    def queue(title, work, done, failed):
        jobs.append((title, work, done, failed))
        return True

    try:
        with TemporaryDirectory(prefix='res13-language-status-') as tmp:
            root = Path(tmp)
            frame = wx.Frame(None, title='Synthetic language operation qualification')
            frame.ui_language = report['language']
            frame.cancel_event = Event()
            frame.library = object()
            frame.working = frame.busy = frame._closing = False
            frame.run_job = queue
            gui.SetTopWindow(frame)
            frame.Show()
            controller = LanguageMatrixController()
            row = dict(language_id=controller.catalog.search('Українська')[0].id,
                       capability='asr', locale='uk-UA', engine='Synthetic metadata',
                       runtime_identity='fixture', source_commit='a' * 40,
                       proof_sha256='b' * 64, result='failed', detail='Synthetic record.')
            payload = dict(schema='carr.language-run-evidence/1',
                           catalog_sha256=controller.catalog.source.sha256, observations=[row])
            controller.set_evidence(parse_run_evidence(payload, controller.catalog))
            original = controller.evidence
            file = root / 'report.json'
            file.write_text(json.dumps(payload), encoding='utf-8')
            dialog = _native_dialog_type()(frame, controller)
            dialog.Show()
            dialog.Raise()
            gui.Yield()
            status_handle = int(dialog.status.GetHandle())
            class Picker:
                def __init__(self, *args, **kwargs): pass
                def ShowModal(self): return wx.ID_OK
                def GetPath(self): return str(file)
                def Destroy(self): pass
            picker = wx.FileDialog
            try:
                wx.FileDialog = Picker
                click(dialog.evidence_button)
            finally:
                wx.FileDialog = picker
            require(len(jobs) == 1 and jobs[0][0] == 'Reading local language execution evidence',
                    'Expected one real dialog job admission.')
            status('evidence_admitted', reading, True)
            filtered('Українська')
            require(len(dialog.rows) == 1, 'Expected one canonical filtered row.')
            status('evidence_filtered', reading, True)
            click(dialog.cancel_button)
            status('cancel_requested', requested, True)
            filtered('')
            status('cancel_filtered', requested, True)
            title, work, done, failed = jobs.pop()
            try:
                work()
            except InterruptedError as exc:
                failed(exc)
            else:
                raise AssertionError('Cancelled local worker did not refuse execution.')
            status('evidence_cancelled', cancelled, False)
            require(controller.evidence is original, 'Cancelled worker replaced retained evidence.')
            frame.cancel_event.clear()
            # Admit an actual local JSON file through the changed shared path guard.
            try:
                wx.FileDialog = Picker
                click(dialog.evidence_button)
            finally:
                wx.FileDialog = picker
            require(len(jobs) == 1, 'Expected one ordinary local evidence admission.')
            title, work, done, failed = jobs.pop()
            observations = work()
            done(observations)
            gui.Yield()
            loaded = ('Loaded 1 recorded executions.' if report['language'] == 'en'
                      else 'Завантажено записів виконання: 1.')
            status('local_file_loaded', loaded, False)
            require(controller.evidence == observations and controller.evidence is not original,
                    'Ordinary local admission did not update the evidence.')
            retained, retained_matrix = controller.evidence, controller.matrix
            # Actual Windows UI, simulated drive type only, no network share.
            from unittest.mock import patch
            from carr_library.audio import jobs as audio_jobs, model_manifest
            try:
                wx.FileDialog = Picker
                click(dialog.evidence_button)
            finally:
                wx.FileDialog = picker
            require(len(jobs) == 1, 'Expected one rejected local evidence admission.')
            title, work, done, failed = jobs.pop()
            def forbidden(*args, **kwargs):
                raise AssertionError('Rejected mapped drive reached filesystem or JSON reading.')
            failure = None
            with (patch.object(model_manifest, '_windows_drive_type', return_value=4) as drive,
                  patch.object(Path, 'lstat', side_effect=forbidden),
                  patch.object(audio_jobs, 'read_json', side_effect=forbidden)):
                try:
                    work()
                except model_manifest.ModelManifestError as exc:
                    failure = exc
                drive.assert_called_once_with(file.anchor)
            require(failure is not None, 'Mapped drive admission was not rejected.')
            failed(failure)
            gui.Yield()
            refused = ('Local evidence was not updated. Choose a local path, not a mapped network drive.'
                       if report['language'] == 'en' else
                       'Локальні докази не оновлено. Виберіть локальний шлях, а не підключений мережевий диск.')
            status('mapped_drive_refused', refused, False)
            require(controller.evidence is retained and controller.matrix is retained_matrix,
                    'Rejected mapped-drive admission changed retained evidence.')
            report['mapped_drive_type'] = 'SIMULATED_WIN32_NO_NETWORK_IO'
            click(dialog.refresh_button)
            require(len(jobs) == 1 and jobs[0][0] == 'Enumerating configured local voices',
                    'Expected one native refresh admission.')
            status('inventory_admitted', inventory_phase, True)
            filtered('Українська')
            status('inventory_filtered', inventory_phase, True)
            title, work, done, failed = jobs.pop()
            synthetic = InstalledVoiceInventory((), ('Synthetic inventory',), 'synthetic')
            done(synthetic)
            gui.Yield()
            require(controller.inventory is synthetic and dialog.status.GetValue().startswith(inventory_done),
                    'Native inventory completion did not settle.')
            status('inventory_completed', dialog.status.GetValue(), False)
            require(controller.matrix.summary()['qualified_entries'] == 0,
                    'Synthetic metadata must not qualify a language.')
            require(status_handle == int(dialog.status.GetHandle()), 'Status control was recreated.')
            dialog.status.SetFocus()
            deadline = monotonic() + 10
            while not dialog.status.HasFocus() and monotonic() < deadline:
                gui.Yield()
                sleep(.01)
            require(dialog.status.HasFocus(), 'Native status field focus did not settle.')
            report.update(native_controls_preserved=True, qualified_languages=0)
    finally:
        if dialog is not None:
            dialog.shutdown()
            dialog.Destroy()
        if frame is not None:
            frame.Destroy()
        gui.Yield()
        del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--busy-only', action='store_true', help='Exercise only changed native status controls.')
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
        provider_stages=[], model_execution='NOT_RUN', voice_enumeration='NOT_RUN',
        nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_language_acceptance='NOT_RUN',
        application_build='NOT_RUN', application_install='NOT_RUN')
    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'Use actual Windows Python -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'This qualification requires the uninstalled source application.')
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        helper_paths = ('scripts/windows_language_evidence_text_smoke.py',
                        'scripts/windows_basic_desktop_dialog_smoke.py',
                        'tests/ui/probe_catalog_quality_providers.py')
        report['helper_sha256'] = {}
        for name in helper_paths:
            path = ROOT / name
            raw = path.read_bytes()
            require(_blob(raw) == context['inventory'].get(path.relative_to(context['repository']).as_posix()),
                    'A native evidence helper differs from its committed bytes: ' + name)
            report['helper_sha256'][name] = sha256(raw).hexdigest()
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        if args.busy_only:
            run_busy_native(report)
        else:
            run_native(report)
        require(source_checkout(ROOT / 'src', args.source_commit)['tree'] == context['tree'],
                'The exact source tree changed during native qualification.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context,
            [name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        report['status'] = 'PASS'
    except Exception:
        report['error'] = traceback.format_exc()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
