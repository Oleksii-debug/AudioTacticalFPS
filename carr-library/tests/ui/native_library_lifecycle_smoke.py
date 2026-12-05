"""Bounded real Windows wx library lifecycle on synthetic temporary data.

Installed command (run separately for en and uk):
  python -I -B -X utf8 tests/ui/native_library_lifecycle_smoke.py --native --expect-installed --language uk

Real text/choice/message dialogs, the desktop controller, worker, notebook,
focus, SQLite and retained sources are exercised. Synthetic values and native
dialog responses are automated; no NVDA or physical keyboard claim is made.
The folder destination is supplied directly to the real asynchronous opener;
native folder-picker interaction is NOT_RUN. No source path is injected.
"""

from argparse import ArgumentParser
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from threading import Timer
from time import monotonic
import traceback
from unittest.mock import patch


def result(status, **values):
    print(json.dumps(dict(status=status, nvda='NOT_RUN', physical_keyboard='NOT_RUN',
                         native_folder_picker='NOT_RUN', **values), ensure_ascii=False), flush=True)


def require_installed(module):
    origin = Path(module.__file__).resolve()
    if not origin.is_relative_to(Path(sys.prefix).resolve()):
        raise AssertionError(f'Installed package required: {module.__name__} loaded from {origin}, outside {sys.prefix}')
    return str(origin)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--expect-installed', action='store_true')
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    options = parser.parse_args()
    installed = options.expect_installed or os.environ.get('CARR_EXPECT_INSTALLED') == '1'
    try:
        import carr_library
        origins = {carr_library.__name__: require_installed(carr_library) if installed else str(Path(carr_library.__file__).resolve())}
    except Exception as exc:
        result('FAIL', reason=str(exc))
        return 1
    if not options.native or sys.platform != 'win32':
        result('NOT_RUN', reason='This Windows native probe requires --native and an authorized Windows desktop.', origins=origins)
        return 77
    try:
        import wx
        from carr_library.application import LibraryApp
        from carr_library.ui import desktop_app
    except (ImportError, OSError) as exc:
        result('NOT_RUN', reason=str(exc), origins=origins)
        return 77
    try:
        origins[desktop_app.__name__] = require_installed(desktop_app) if installed else str(Path(desktop_app.__file__).resolve())
    except Exception as exc:
        result('FAIL', reason=str(exc), origins=origins)
        return 1

    checks, failures, timers, dialogs = [], [], [], []
    frame = None
    deadline = monotonic() + 60
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.restype = ctypes.c_int
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.PostMessageW.restype = wintypes.BOOL
    enum_callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (enum_callback, wintypes.LPARAM)
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumChildWindows.argtypes = (wintypes.HWND, enum_callback, wintypes.LPARAM)
    user32.EnumChildWindows.restype = wintypes.BOOL

    def window_text(handle):
        text = ctypes.create_unicode_buffer(2048)
        user32.GetWindowTextW(handle, text, len(text))
        return text.value

    def message_window(title):
        matches = []
        @enum_callback
        def visit(handle, unused):
            process = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
            if process.value == os.getpid() and window_text(handle) == title:
                matches.append(handle)
            return True
        user32.EnumWindows(visit, 0)
        return matches[0] if len(matches) == 1 else None

    def native_button(dialog, caption):
        matches = []
        @enum_callback
        def visit(handle, unused):
            kind = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(handle, kind, len(kind))
            if kind.value.casefold() == 'button' and window_text(handle) == caption:
                matches.append(handle)
            return True
        user32.EnumChildWindows(dialog, visit, 0)
        return matches[0] if len(matches) == 1 else None

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS:', name, flush=True)

    def abort():
        if frame is not None:
            handle = message_window(frame._library_text('Archive library'))
            if handle:
                button = native_button(handle, frame._library_text('Cancel'))
                if button:
                    user32.PostMessageW(button, 0x00F5, 0, 0)  # Native BM_CLICK.
        for dialog in dialogs:
            try:
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)
            except RuntimeError:
                pass

    def later(callback, delay=50):
        def guarded():
            try:
                callback()
            except BaseException:
                failures.append(traceback.format_exc())
                abort()
        timer = wx.CallLater(delay, guarded)
        timers.append(timer)
        return timer

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            failures.append(traceback.format_exc())
            abort()
            return False

    try:
        app = ProbeApp(False)
    except (Exception, SystemExit) as exc:
        result('NOT_RUN', reason=str(exc), origins=origins)
        return 77
    native_loop = wx.GUIEventLoop()
    loop_activation = wx.EventLoopActivator(native_loop)

    def hard_timeout():
        # A stuck OS modal must fail the probe instead of holding a CI worker.
        # Only this probe process and its synthetic temporary data are owned.
        result('FAIL', reason='Native lifecycle exceeded its 70-second process deadline.',
               language=options.language, origins=origins, checks=checks, errors=failures)
        os._exit(1)
    process_watchdog = Timer(70, hard_timeout)
    process_watchdog.daemon = True
    process_watchdog.start()

    def pump(predicate, seconds=10):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            app.Yield()
            if failures:
                raise AssertionError(failures[0])
            if predicate():
                return
            wx.MilliSleep(10)
        raise TimeoutError('Native lifecycle condition did not complete within its bounded deadline.')

    original_text, original_choice, original_message = wx.TextEntryDialog, wx.SingleChoiceDialog, wx.MessageDialog

    def text_factory(answers):
        def factory(*args, **kwargs):
            answer = answers.pop(0)
            dialog = original_text(*args, **kwargs)
            dialogs.append(dialog)
            def finish():
                check('text dialog is native and modal: ' + args[1], dialog.IsModal())
                check('text dialog title uses selected language', dialog.GetTitle() == frame._library_text('New library'))
                cancel = dialog.FindWindow(wx.ID_CANCEL)
                check('text dialog cancel has a localized accessible name', cancel.GetName() == (
                    'Скасувати' if options.language == 'uk' else 'Cancel'))
                if answer is not None:
                    dialog.SetValue(answer)
                    check('literal input survives the native text control', dialog.GetValue() == answer)
                dialog.EndModal(wx.ID_CANCEL if answer is None else wx.ID_OK)
            later(finish)
            return dialog
        return factory

    def choice_factory(*args, **kwargs):
        dialog = original_choice(*args, **kwargs)
        dialogs.append(dialog)
        def finish():
            check('restore choice is a real modal dialog', dialog.IsModal())
            check('restore choice has localized accessible name', dialog.GetName() == frame._library_text('Archived libraries'))
            rows = [row for row in frame.library.workspaces(include_archived=True) if row.archived]
            labels = args[3]
            check('duplicate library choices announce different exact identities',
                  len(labels) == 2 and len(set(labels)) == 2
                  and all(row.id in label and row.name in label for row, label in zip(rows, labels)))
            dialog.SetSelection(1)
            check('real native restore control selects the second row', dialog.GetSelection() == 1)
            dialog.EndModal(wx.ID_OK)
        later(finish)
        return dialog

    def message_factory(*args, **kwargs):
        dialog = original_message(*args, **kwargs)
        dialogs.append(dialog)
        started = monotonic()
        def choose_archive():
            handle = message_window(frame._library_text('Archive library'))
            if not handle and monotonic() - started < 5:
                later(choose_archive)
                return
            check('archive confirmation is a native Windows dialog in this process', bool(handle))
            button = native_button(handle, frame._library_text('Archive'))
            check('native archive button exposes the translated action',
                  bool(button))
            check('native keep button exposes the translated alternative',
                  bool(native_button(handle, frame._library_text('Keep library'))))
            check('native archive confirmation supplies Cancel',
                  bool(native_button(handle, frame._library_text('Cancel'))))
            check('native archive response was posted', bool(user32.PostMessageW(button, 0x00F5, 0, 0)))
        later(choose_archive)
        return dialog

    with TemporaryDirectory(prefix='carr-native-lifecycle-', ignore_cleanup_errors=True) as temporary:
        try:
            root = Path(temporary)
            library = LibraryApp(root / 'private library')
            initial = library.create_workspace('Initial synthetic library')
            frame = desktop_app.DesktopFrame(library, ui_language=options.language)
            app.SetTopWindow(frame)
            frame.Show()
            frame.Raise()
            frame._open_workspace(initial)
            pump(lambda: frame.IsShownOnScreen() and not frame.working)
            def timeout():
                failures.append('Native lifecycle exceeded its 60-second deadline.')
                abort()
            watchdog = later(timeout, 60000)
            values = ['Synthetic & Українська {name}', 'Literal description {title}']
            answers = values.copy()
            with patch.object(wx, 'TextEntryDialog', text_factory(answers)):
                frame.new_library(None)
            check('new library retains the two-dialog name and description flow', not answers)
            created = frame.active[0]
            row = next(row for row in library.workspaces() if row.id == created)
            check('real created library opens with exact user metadata', created != initial and (row.name, row.description) == tuple(values))
            pump(lambda: wx.Window.FindFocus() is frame.book.GetPage(0).query)
            check('new library returns focus to the actual Search query', True)
            text = 'Unchanged original lifecycle source.'
            library.add_text(created, 'Synthetic retained source', text, authors=('Synthetic author',))
            topic = library.create_topic(created, 'Synthetic topic')
            hit, = library.search(created, text)
            evidence = library.save_hit(created, topic, hit.ref, hit.revision, 'Saved note — {note}')
            with patch.object(wx, 'MessageDialog', message_factory):
                frame.archive_library(None)
            check('archive removes the actual active notebook and preserves its data',
                  frame.active is None and next(row for row in library.workspaces(include_archived=True) if row.id == created).archived)
            pump(lambda: wx.Window.FindFocus() is frame.choice)
            check('archive returns focus to the live library list', True)
            duplicate = library.create_workspace(values[0], 'Another library with the same name')
            library.archive_workspace(duplicate)
            archived = [row for row in library.workspaces(include_archived=True) if row.archived]
            chosen = archived[1].id
            with patch.object(wx, 'SingleChoiceDialog', choice_factory):
                frame.unarchive_library(None)
            check('restore opens exactly the second announced library', frame.active == (chosen, None))
            check('restore leaves the unselected duplicate archived',
                  {row.id for row in library.workspaces(include_archived=True) if row.archived} == {archived[0].id})
            if chosen != created:
                library.restore_workspace(created)
            frame._open_workspace(created, topic)
            pump(lambda: not frame.working and frame.evidence is not None and frame.evidence.displayed is not None)
            saved = LibraryApp(library.root).get_notebook_hit(created, topic, evidence).evidence
            check('archive and restore retain exact quotation and saved research note',
                  saved.anchors[0].quote == text and saved.note == 'Saved note — {note}')
            panel = frame.evidence
            panel.note.ChangeValue('Unsaved exact draft — {draft}')
            frame.book.ChangeSelection(0)
            answers = [None]
            count = len(library.workspaces(include_archived=True))
            with patch.object(wx, 'TextEntryDialog', text_factory(answers)):
                frame.new_library(None)
            pump(lambda: wx.Window.FindFocus() is panel.note)
            check('cancel reveals and focuses the same unsaved note',
                  frame.evidence is panel and frame.book.GetCurrentPage() is panel
                  and panel.note.GetValue() == 'Unsaved exact draft — {draft}'
                  and len(library.workspaces(include_archived=True)) == count)
            panel.note.ChangeValue(panel.displayed.note)
            target = LibraryApp(root / 'Second folder {literal}')
            target_id = target.create_workspace('Second folder synthetic library')
            check('existing folder opens through the real asynchronous desktop worker', frame._open_data_root(target.root))
            pump(lambda: not frame.working and frame.library is not library)
            check('folder handoff opens the correct library with a localized result',
                  frame.library.root == target.root and frame.active == (target_id, None)
                  and frame.status.GetValue().startswith(frame._library_text('Opened library folder: {path}', path=target.root)))
            watchdog.Stop()
        except BaseException:
            failures.append(traceback.format_exc())
            abort()
        finally:
            for timer in timers:
                timer.Stop()
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame._closing = True
                frame.Destroy()
                app.Yield()
    process_watchdog.cancel()
    result('FAIL' if failures else 'PASS', language=options.language, origins=origins,
           checks=checks, errors=failures, python=sys.version, platform=platform.platform(),
           input_method='Synthetic values and native modal responses; folder supplied to actual asynchronous opener')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
