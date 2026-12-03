"""Actual Windows conversion -> chosen native reading copy -> save and reopen.

Uses synthetic DOCX/HTML originals, the production conversion worker, desktop
job owner and reading editor. No speech engine, physical device or NVDA claim.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


def run_native(*, expect_installed=False):
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    from docx import Document
    from carr_library.application import LibraryApp
    from carr_library.conversion import ConversionService
    from carr_library.reader.narration import NarrationStore
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import document_conversion as ui

    checks, errors, timers, messages, projects = [], [], [], [], []
    settled = Event()

    def watchdog():
        if not settled.wait(180):
            print('FAIL: native converted reading workflow exceeded its watchdog', flush=True)
            os._exit(124)

    Thread(target=watchdog, daemon=True).start()

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def close_modals():
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            close_modals()
            self.ExitMainLoop()
            return False

    app = App(False)
    check('actual Windows native controls', wx.Platform == '__WXMSW__')
    origins = {}
    for name in ('carr_library.conversion.service', 'carr_library.ui.document_conversion',
                 'carr_library.ui.narration_editor', 'carr_library.reader.narration'):
        module = importlib.import_module(name)
        file = Path(module.__file__).resolve(strict=True)
        if expect_installed:
            check('installed module origin: ' + name,
                  'site-packages' in [part.casefold() for part in file.parts])
        origins[name] = dict(path=str(file), sha256=sha256(file.read_bytes()).hexdigest())

    with TemporaryDirectory(prefix='carr-native-document-reading-') as temporary:
        root = Path(temporary).resolve()
        docx, html = root / 'Перший оригінал.docx', root / 'Druhý originál.html'
        document = Document()
        document.add_paragraph('First original marker. Ґанок їжак. Knižnica ľščť.')
        document.save(docx)
        html.write_text('<!doctype html><meta charset="utf-8"><p>Second original marker. '
                        'Україна ľščť.</p>', encoding='utf-8')
        original_bytes = {source: source.read_bytes() for source in (docx, html)}
        output = root / 'Готові тексти'
        output.mkdir()
        results = ConversionService(output, input_roots=(docx, html)).extract_many((docx, html))
        check('two actual converted files and completion reports',
              len(results) == 2 and all(r.path.is_file() and r.report_path.is_file() for r in results))
        library = LibraryApp(root / 'library')
        workspace = library.create_workspace('Native converted reading')
        frame = DesktopFrame(library, ui_language='en')
        app.SetTopWindow(frame)
        report = frame.report

        def observe(message):
            messages.append(str(message))
            return report(message)

        frame.report = observe
        frame.Show()
        store = NarrationStore(library.root)
        state = dict(case=0, reader_done=False, complete=False, changed=None)
        deadline = monotonic() + 150

        def press(button):
            check('enabled native action: ' + button.GetLabel(), button.IsEnabled())
            event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
            event.SetEventObject(button)
            check('native action dispatched: ' + button.GetLabel(),
                  button.GetEventHandler().ProcessEvent(event))

        def stop_failed():
            errors.append(traceback.format_exc())
            close_modals()
            app.ExitMainLoop()

        def chooser(dialog):
            try:
                language = frame.ui_language
                tr = ui.dialog_translator(frame, ui._HANDOFF_UK)
                check(language + ' owned completion modal', dialog.GetParent() is frame and dialog.IsModal())
                check(language + ' translated completion title',
                      dialog.GetTitle() == tr('Document conversion complete'))
                lists = [control for control in dialog.GetChildren() if isinstance(control, wx.ListBox)]
                buttons = {control.GetId(): control for control in dialog.GetChildren()
                           if isinstance(control, wx.Button)}
                check(language + ' named native completed-file list',
                      len(lists) == 1 and lists[0].GetName() == tr('Completed reading files')
                      and lists[0].GetCount() == 2)
                for ident, label in ((wx.ID_OK, '&Open reading copy'), (wx.ID_CANCEL, '&Keep files only')):
                    check(language + ' translated action ' + str(ident),
                          buttons[ident].GetLabel() == tr(label)
                          and buttons[ident].GetName() == ui.accessible_caption(tr(label)))
                dialog.SetSelection(1 if state['case'] == 2 else 0)
                lists[0].SetFocus()
                press(buttons[wx.ID_CANCEL if state['case'] == 0 else wx.ID_OK])
            except Exception:
                stop_failed()

        def reader(dialog, controller, controls):
            try:
                if state['case'] not in (1, 2):
                    raise AssertionError('An unselected or changed result reached the reading editor.')
                selected = results[state['case'] - 1]
                expected = selected.path.read_bytes().decode('utf-8')
                check(frame.ui_language + ' actual owned reading editor',
                      dialog.GetParent() is frame and dialog.IsModal()
                      and isinstance(controls['editor'], wx.TextCtrl))
                check(frame.ui_language + ' exact converted source and distinct editing view',
                      controller.project.original_text == expected
                      and controller.project.original_sha256 == selected.report['text_sha256']
                      and controller.project.source_location is None
                      and controls['original'] is not controls['editor']
                      and not controls['original'].IsEditable())
                controls['editor'].SetValue(expected + '\nSeparate reading edit.')
                press(controls['save'])
                saved, digest = NarrationStore(library.root).load(controller.project.id)
                check(frame.ui_language + ' native save and independent reopen',
                      saved.current_text == expected + '\nSeparate reading edit.'
                      and saved.original_text == expected
                      and saved.original_path == str(selected.path)
                      and bool(digest))
                projects.append(saved.id)
                state['reader_done'] = True
                press(controls['close'])
            except Exception:
                stop_failed()

        def schedule():
            timers.append(wx.CallLater(25, poll))

        def poll():
            try:
                if errors:
                    app.ExitMainLoop()
                    return
                if monotonic() >= deadline:
                    raise TimeoutError('Native converted reading workflow did not settle.')
                if frame.working:
                    schedule()
                    return
                if state['case'] in (1, 2):
                    if not state['reader_done']:
                        schedule()
                        return
                    check('reader closed before continuing',
                          not any(isinstance(w, wx.Dialog) and w.IsModal() for w in wx.GetTopLevelWindows()))
                    state['case'] += 1
                    wx.CallAfter(begin)
                elif state['case'] == 3:
                    check('changed completed text refused before a new reading project',
                          len(projects) == 2 and len(store.list_projects()) == 2
                          and any('could not open' in line and 'changed' in line for line in messages))
                    check('changed completed text is retained for inspection',
                          results[0].path.read_bytes() == state['changed'])
                    check('all selected original bytes are unchanged',
                          all(path.read_bytes() == raw for path, raw in original_bytes.items()))
                    check('no converted text was silently published as catalog evidence',
                          library.browse(workspace) == ())
                    state['complete'] = True
                    frame.Close()
                    app.ExitMainLoop()
            except Exception:
                stop_failed()

        def begin():
            try:
                if frame.working:
                    timers.append(wx.CallLater(25, begin))
                    return
                frame.set_interface_language('uk' if state['case'] == 2 else 'en')
                state['reader_done'] = False
                if state['case'] == 3:
                    raw = results[0].path.read_bytes()
                    state['changed'] = b'X' + raw[1:]
                    results[0].path.write_bytes(state['changed'])
                ui.open_completed_documents(frame, results, library=library, active=frame.active,
                                            on_ready=chooser, on_reader_ready=reader)
                if state['case'] == 0:
                    check('keep-files action opens and saves no reading project',
                          not projects and not store.list_projects())
                    state['case'] = 1
                    wx.CallAfter(begin)
                else:
                    schedule()
            except Exception:
                stop_failed()

        try:
            wx.CallAfter(begin)
            app.MainLoop()
            if errors:
                raise AssertionError('\n'.join(errors))
            check('complete native document-to-reader workflow', state['complete'] and len(projects) == 2)
        finally:
            settled.set()
            for timer in timers:
                timer.Stop()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            close_modals()
            try:
                frame.Destroy()
            except RuntimeError:
                pass  # The ordinary desktop Close already destroyed its native window.
        return dict(status='PASS', checks=checks, native_controls='PASS',
                    interface_languages=['en', 'uk'], actual_conversions=2,
                    saved_and_reopened_projects=2, installed=bool(expect_installed),
                    module_origins=origins, manual_nvda='NOT_RUN', speech_playback='NOT_RUN',
                    original_sha256={path.name: sha256(raw).hexdigest()
                                     for path, raw in original_bytes.items()})


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--expect-installed', action='store_true')
    args = parser.parse_args(argv)
    try:
        result = run_native(expect_installed=args.expect_installed)
    except Exception:
        result = dict(status='FAIL', error=traceback.format_exc(), manual_nvda='NOT_RUN')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
