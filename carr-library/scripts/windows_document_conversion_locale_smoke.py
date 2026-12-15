"""Exact-source native EN/UK conversion menus, help and picker cancellation.

The dialog stage uses real wx controls, actual Windows file/folder pickers and
owned injected keys. No selection result or product dialog is replaced. The
separate handoff stage reuses the unchanged existing conversion/reader probe;
its initial paths remain declared synthetic fixture selections.
This does not qualify NVDA, physical input or installed-application behavior.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    'en': (
        'Reading document formats', 'Reading document conversion',
        'Choose documents for new reading text',
        'Choose the folder for new reading files and provenance reports',
        'Select installed Pandoc executable for sandboxed RTF reading',
        'Select installed LibreOffice program/soffice executable',
        'Select installed Calibre ebook-convert executable',
        'Original documents remain unchanged.', 'Close', '10,000',
    ),
    'uk': (
        'Формати документів для читання', 'Перетворення документів для читання',
        'Виберіть документи для нового тексту читання',
        'Виберіть папку для нових файлів читання та звітів про походження',
        'Виберіть установлений виконуваний файл Pandoc для ізольованого читання RTF',
        'Виберіть установлений виконуваний файл LibreOffice program/soffice',
        'Виберіть установлений виконуваний файл Calibre ebook-convert',
        'Оригінали залишаються незмінними.', 'Закрити', '10 000',
    ),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_dialogs(report, timeout):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.narration import NarrationStore
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import document_conversion as conversion

    require(wx.Platform == '__WXMSW__', 'Actual native Windows wx controls are required.')
    expected = EXPECTED[report['language']]
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.IsWindowEnabled.argtypes = [wintypes.HWND]
    user.IsWindowEnabled.restype = wintypes.BOOL
    app = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline, errors, timers = monotonic() + timeout, [], []
    report.update(wx=wx.version(), native_keyboard='EXECUTED',
                  file_picker_system_chrome='host OS language; application titles localized')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(message)

    def foreground(title):
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        caption = ctypes.create_unicode_buffer(512)
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        user.GetWindowTextW(handle, caption, len(caption))
        return handle if handle and pid.value == os.getpid() and caption.value == title else None

    def key(title, code, modifiers=wx.MOD_NONE):
        handle = foreground(title)
        require(handle, 'Input requires the exact owned foreground dialog: ' + title)
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append(dict(key=code, modifiers=modifiers, window=int(handle), title=title))

    def wait(predicate, description, seconds=12):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(description)

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                     and window.IsShown() and window.IsModal() and window.GetTitle() == title), None)

    with TemporaryDirectory(prefix='res02-conversion-locale-') as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'selected.rtf'
        original = b'{\\rtf1\\ansi Synthetic original; cancel before conversion.}'
        source.write_bytes(original)
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Synthetic conversion locale')
        frame = DesktopFrame(library, ui_language=report['language'])
        app.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace)
        active = dict(done=False, case=None, title=None)

        def settled():
            return frame.IsEnabled() and not frame.working and not frame.busy

        def invoke(command):
            try:
                binding = frame.keyboard_commands.bindings[command]
                check('native registered menu item is enabled: ' + command, binding.item.IsEnabled())
                event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
                event.SetEventObject(frame)
                check('actual menu handler accepted: ' + command, frame.GetEventHandler().ProcessEvent(event))
            except BaseException:
                errors.append(traceback.format_exc())
                active['done'] = True

        def completed(case):
            check('cancellation and help preserve the selected original: ' + case, source.read_bytes() == original)
            check('cancellation and help create no reading project: ' + case,
                  not NarrationStore(library.root).list_projects())
            check('cancellation and help create no conversion output: ' + case,
                  {path.name for path in private.iterdir()} == {'selected.rtf', 'library'})
            report['cases'].append(dict(case=case, status='PASS', source_sha256=sha256(source.read_bytes()).hexdigest()))

        def cancel_picker(title):
            active['title'] = title
            handle = yield from wait(lambda: foreground(title), 'The actual localized Windows picker did not open: ' + title)
            check('actual picker disables its owned parent', not user.IsWindowEnabled(frame.GetHandle()))
            key(title, wx.WXK_ESCAPE)
            yield from wait(lambda: foreground(title) is None and settled(), 'The real picker did not cancel.')
            return handle

        def scenario():
            yield from wait(lambda: settled() and frame.active == (workspace, None), 'The actual desktop library did not settle.')
            active.update(case='conversion.formats', title=expected[0])
            wx.CallAfter(invoke, 'conversion.formats')
            dialog = yield from wait(lambda: modal(expected[0]), 'The registered conversion-formats help did not open.')
            check('formats help is owned by the actual desktop', dialog.GetParent() is frame)
            texts = [child for child in dialog.GetChildren() if isinstance(child, wx.TextCtrl)]
            check('formats help exposes one named readonly multiline native control',
                  len(texts) == 1 and texts[0].GetName() == expected[0]
                  and not texts[0].IsEditable() and bool(texts[0].GetWindowStyleFlag() & wx.TE_MULTILINE))
            text = texts[0]
            body = text.GetValue()
            check('native formats body uses the current locale and preserved numeric limits',
                  body.startswith(expected[1] + '\n') and expected[7] in body
                  and all(value in body for value in ('64 MiB', '32 MiB', '120', '--sandbox', 'Calibre', 'DRM', expected[9])))
            close = dialog.FindWindow(wx.ID_CANCEL)
            check('native help Close caption and accessible name use the current locale',
                  close is not None and close.GetLabel() == ('&Close' if report['language'] == 'en' else 'Закрити (&C)')
                  and close.GetName() == expected[8])
            yield from wait(lambda: text.HasFocus() and foreground(expected[0]), 'Readonly formats text did not receive native focus.')
            key(expected[0], wx.WXK_TAB)
            yield from wait(close.HasFocus, 'Native Tab did not reach the enabled Close button.')
            key(expected[0], wx.WXK_TAB, wx.MOD_SHIFT)
            yield from wait(text.HasFocus, 'Native Shift Tab did not restore formats text focus.')
            key(expected[0], wx.WXK_ESCAPE)
            yield from wait(lambda: modal(expected[0]) is None and settled(), 'Native Escape did not close the formats help.')
            completed('conversion.formats')

            active['case'] = 'conversion.documents:source_cancel'
            wx.CallAfter(invoke, 'conversion.documents')
            yield from cancel_picker(expected[2])
            completed(active['case'])

            active.update(case='conversion.documents:destination_cancel', title=expected[2])
            wx.CallAfter(invoke, 'conversion.documents')
            yield from wait(lambda: foreground(expected[2]), 'The actual source picker did not reopen.')
            # The pinned hosted Windows image uses English file-picker chrome.
            # The application-owned caption is checked in the requested locale.
            key(expected[2], ord('N'), wx.MOD_ALT)
            yield
            key(expected[2], ord('A'), wx.MOD_CONTROL)
            require(str(source).isascii(), 'The injected native fixture pathname must be ASCII.')
            require(foreground(expected[2]), 'The source picker lost foreground before filename entry.')
            require(simulator.Text(str(source).encode('ascii')), 'Windows refused actual native filename entry.')
            report['keyboard_events'].append(dict(text=str(source), title=expected[2], window=int(foreground(expected[2]))))
            yield
            key(expected[2], wx.WXK_RETURN)
            yield from cancel_picker(expected[3])
            completed(active['case'])

            for name, function, title in (
                    ('pandoc', conversion.choose_pandoc, expected[4]),
                    ('libreoffice', conversion.choose_office, expected[5]),
                    ('calibre', conversion.choose_calibre, expected[6])):
                active.update(case='conversion.documents:' + name + '_cancel', title=title)
                selected = []
                wx.CallAfter(lambda function=function: selected.append(function(frame)))
                yield from cancel_picker(title)
                yield from wait(lambda: bool(selected), 'The actual runtime picker did not return after cancellation.')
                check('cancelled runtime selection returns no executable: ' + name, selected == [None])
                completed(active['case'])

        procedure = scenario()

        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'The native conversion locale probe exceeded its deadline.')
                next(procedure)
            except StopIteration:
                active['done'] = True
                return
            except BaseException:
                errors.append(traceback.format_exc())
                active['done'] = True
                # Failure cleanup only; passing cases close with real native keys.
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and not isinstance(window, (wx.FileDialog, wx.DirDialog)) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                if active['title'] and foreground(active['title']):
                    key(active['title'], wx.WXK_ESCAPE)
                return
            timers.append(wx.CallLater(30, drive))

        try:
            wx.CallAfter(drive)
            while not active['done']:
                app.Yield()
                wx.MilliSleep(15)
            require(not errors, '\n'.join(errors))
            check('all six actual native locale cases completed', len(report['cases']) == 6)
            report['original_sha256'] = sha256(original).hexdigest()
        finally:
            active['done'] = True
            for timer in timers:
                timer.Stop()
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            app.Yield()
            del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('dialogs', 'handoff'), default='dialogs')
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=120)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', stage=args.stage, language=args.language, source_commit=args.source_commit,
                  checks=[], cases=[], keyboard_events=[], nvda='NOT_RUN', physical_keyboard='NOT_RUN',
                  accessibility_providers='NOT_RUN', human_language_acceptance='NOT_RUN',
                  application_build='NOT_RUN', application_install='NOT_RUN', application_installed=False)
    settled = Event()

    def watchdog():
        if not settled.wait(args.timeout + 30 if args.stage == 'dialogs' else 210):
            report.update(status='FAIL', error='The actual native modal workflow exceeded its watchdog.')
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'This required source probe runs on Windows with -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')),
                'The application must remain uninstalled.')
        require(0 < args.timeout <= 300, 'The native timeout must be between 1 and 300 seconds.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The locale probe differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        if args.stage == 'dialogs':
            run_dialogs(report, args.timeout)
        else:
            from windows_document_conversion_smoke import run_native
            report['handoff'] = run_native(expect_installed=False)
            require(report['handoff']['status'] == 'PASS', 'The existing native reading handoff did not pass.')
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [
            name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        report['probe_sha256'] = {name: sha256((ROOT / 'scripts' / name).read_bytes()).hexdigest()
            for name in ('windows_incremental_backup_smoke.py', 'windows_document_conversion_smoke.py', script.name)}
        report['status'] = 'PASS'
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    finally:
        settled.set()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
