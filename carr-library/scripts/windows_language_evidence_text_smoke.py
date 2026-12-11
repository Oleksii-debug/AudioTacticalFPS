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


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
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
