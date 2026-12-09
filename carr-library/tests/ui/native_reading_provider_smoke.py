"""Actual Windows Reader names, values, focus and keyboard through UIA/MSAA.

Source-only synthetic workflow. The independent provider client is reused
unchanged; no installed-package, physical keyboard, speech or NVDA claim.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[2]
FIELDS = (
    ('location', 'Current source location and verification status'),
    ('text', 'Full source page or text segment'),
    ('status', 'Reading operation status'),
)
FIELDS_UK = (
    ('location', 'Поточна позиція джерела та стан перевірки'),
    ('text', 'Повна сторінка джерела або текстовий сегмент'),
    ('status', 'Стан операції читання'),
)
STATUS_UK = {
    'loaded': 'Позицію джерела завантажено. Позицію продовження збережено. Натисніть F1, щоб відкрити посібник зі скорочень читача.',
    'where': 'Поточну позицію джерела перевірено.',
    'boundary': 'Введіть позицію читання від 1 до 2.',
}
STATUS_EN = {
    'loaded': 'Source location loaded. Page-level resume saved. Use F1 for reader shortcuts.',
    'where': 'Current source location checked.',
    'boundary': 'Enter a reading position from 1 to 2.',
}
VALUE_METHODS = (
    'IUIAutomationTextPattern.DocumentRange.GetText',
    'IUIAutomationValuePattern.CurrentValue',
    'IUIAutomationLegacyIAccessiblePattern.CurrentValue',
)


def run(report, source_commit, timeout):
    language = report.get('language', 'en')
    fields = FIELDS_UK if language == 'uk' else FIELDS
    status_text = STATUS_UK if language == 'uk' else STATUS_EN
    if sys.flags.isolated != 1 or not sys.dont_write_bytecode:
        raise AssertionError('Run this source probe with the exact -I -B interpreter flags.')
    try:
        importlib.metadata.distribution('universal-research-library')
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError('This source probe requires an environment without an installed product distribution.')
    report['source_admission'] = dict(isolated=True, bytecode_disabled=True, installed_distribution=False)
    import ctypes
    from ctypes import wintypes
    import wx

    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    actual = subprocess.check_output(
        ['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
        cwd=CHECKOUT, text=True, timeout=10).strip()
    if actual != source_commit:
        raise AssertionError('The checkout differs from the required source commit.')
    sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT)]
    import carr_library.application as app_module
    import carr_library.reader.reading_desk as desk_module
    import carr_library.reader.reading_state as state_module
    import carr_library.ui.reading_desk as ui_module
    from carr_library.application import LibraryApp
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.reading_desk import ReadingDialog, location_text
    from carr_library.ui.keyboard_settings import KeyboardManager

    helper = Path(__file__).with_name('probe_literature_matrix_providers.py')
    spec = importlib.util.spec_from_file_location('reader_native_observer', helper)
    observer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(observer)
    report['provider_helpers_sha256'] = {
        name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')}
    report['origins'] = {module.__name__: dict(
        path=str(Path(module.__file__).resolve()),
        sha256=sha256(Path(module.__file__).read_bytes()).hexdigest())
        for module in (app_module, desk_module, state_module, ui_module)}
    if not all(Path(item['path']).is_relative_to(CHECKOUT / 'src') for item in report['origins'].values()):
        raise AssertionError('Reader modules must load from this exact source checkout.')

    application = wx.App(False)
    native_loop = wx.GUIEventLoop()
    loop_activation = wx.EventLoopActivator(native_loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + timeout
    report['wx'] = wx.version()

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        report['checks'].append(name)

    def pump(predicate, seconds=10):
        end = min(deadline, monotonic() + seconds)
        while monotonic() < end:
            application.Yield()
            if predicate():
                return
            wx.MilliSleep(10)
        raise TimeoutError('The actual reader did not reach the expected state before its deadline.')

    def press(key, modifiers=wx.MOD_NONE):
        foreground = user32.GetForegroundWindow()
        owner_pid = wintypes.DWORD()
        owner_thread = user32.GetWindowThreadProcessId(foreground, ctypes.byref(owner_pid))
        check('key input is restricted to the live owned foreground reader',
              monotonic() < deadline and reader is not None and not reader.closed
              and not reader.dialog.IsBeingDeleted()
              and foreground == int(reader.dialog.GetHandle())
              and owner_thread != 0 and owner_pid.value == os.getpid())
        check('native key injection accepted', simulator.Char(key, modifiers))

    with TemporaryDirectory(prefix='res02-reader-providers-') as temporary:
        library = LibraryApp(Path(temporary) / 'library')
        workspace = library.create_workspace('Synthetic reader accessibility')
        pages = ('First source {literal} & AT&T.\nУкраїнський абзац 🚂.\n',
                 'Second source <tag> & Slovenská citácia.\nKeep braces {raw}.')
        original = '\f'.join(pages)
        book = library.add_text(workspace, 'Reader {literal} & AT&T — Джерело', original,
                                authors=('Author & literal',))
        originals = {path.name: sha256(path.read_bytes()).hexdigest()
                     for path in library.assets_dir.iterdir() if path.is_file()}
        state = ReadingState(library.root)
        parent = wx.Frame(None, title='Synthetic Reader provider workflow', size=(980, 800))
        parent.ui_language = language
        parent.keyboard_commands = KeyboardManager(parent)
        note_value = 'Unsaved host note & {private} — keep exactly.'
        note = wx.TextCtrl(parent, value=note_value)
        parent.Show()
        reader = None
        try:
            reader = ReadingDialog(parent, ReadingDesk(library, workspace, book['edition']),
                                   state, lambda: None)
            reader.dialog.Show()
            reader.dialog.Raise()
            reader._run('Opening synthetic source', reader.controller.start, reader._page)
            pump(lambda: not reader.busy and reader.controller.current is not None)
            pump(lambda: wx.Window.FindFocus() == reader.text)
            check('first full source value remains literal', reader.text.GetValue() == pages[0])
            check('existing reader shortcuts remain configured',
                  reader.keyboard.shortcut('reader.next') == 'Ctrl+PageDown'
                  and reader.keyboard.shortcut('reader.previous') == 'Ctrl+PageUp'
                  and reader.keyboard.shortcut('reader.where') == 'Ctrl+Shift+L')
            children = reader.dialog.GetChildren()
            for key, name in fields:
                edit, label = getattr(reader, key), getattr(reader, key + '_label')
                index = children.index(edit)
                check(key + ' has its visible native label immediately before it',
                      index > 0 and children[index - 1] == label
                      and isinstance(label, wx.StaticText) and label.GetLabelText() == name
                      and not label.AcceptsFocusFromKeyboard())
                check(key + ' retains read-only multiline style',
                      isinstance(edit, wx.TextCtrl)
                      and bool(edit.GetWindowStyleFlag() & wx.TE_READONLY)
                      and bool(edit.GetWindowStyleFlag() & wx.TE_MULTILINE))

            def observe(phase, focus, expected_status):
                expected = dict(location=location_text(reader.controller.current, parent),
                                text=pages[reader.controller.current.ordinal - 1],
                                status=expected_status)
                targets = [dict(
                    control=key, hwnd=int(getattr(reader, key).GetHandle()),
                    expected_name=name, expected_value=expected[key],
                    expected_focus=(key == focus), value_pattern='multiline')
                    for key, name in fields]
                record = dict(phase=phase, status='FAIL', targets=targets, rows=[])
                report['provider_stages'].append(record)
                remaining = min(15.0, deadline - monotonic())
                if remaining <= 0:
                    raise TimeoutError('No time remains for the independent provider observation.')
                record['rows'] = observer.observe(application, targets, remaining)
                check(phase + ' reader remains alive after provider event pumping',
                      not reader.closed and not reader.dialog.IsBeingDeleted())
                for target, row in zip(targets, record['rows'], strict=True):
                    key = target['control']
                    check(phase + ' ' + key + ' response identifies the actual requested HWND',
                          row.get('hwnd') == target['hwnd'] and row.get('control') == key)
                    uia, msaa = row['uia'], row['msaa']
                    check(phase + ' ' + key + ' UIA name, edit role and focus are exact',
                          uia.get('result') == 'OBSERVED' and uia.get('name') == target['expected_name']
                          and uia.get('role') == 50004 and uia.get('enabled') is True
                          and uia.get('focusable') is True
                          and uia.get('has_focus') is target['expected_focus'])
                    native_state = msaa.get('state')
                    check(phase + ' ' + key + ' MSAA name, edit role, readonly state and focus are exact',
                          msaa.get('result') == 'OBSERVED' and msaa.get('name') == target['expected_name']
                          and msaa.get('role') == 42 and type(native_state) is int
                          and not native_state & 1 and bool(native_state & 0x100000)
                          and bool(native_state & 0x40)
                          and bool(native_state & 4) is target['expected_focus'])
                    for layer, observation in (('uia', uia), ('msaa', msaa)):
                        value = observation.get('value_observation', {})
                        if layer == 'uia':
                            attempts = value.get('attempts', [])
                            check(phase + ' ' + key + ' UIA preserves every attempted value API',
                                  isinstance(attempts, list) and 1 <= len(attempts) <= len(VALUE_METHODS)
                                  and all(type(item) is dict for item in attempts)
                                  and tuple(item.get('method') for item in attempts) == VALUE_METHODS[:len(attempts)]
                                  and all(item.get('result') == 'UNAVAILABLE' for item in attempts[:-1])
                                  and attempts[-1] == {k: v for k, v in value.items() if k != 'attempts'})
                            method = VALUE_METHODS[len(attempts) - 1]
                        else:
                            method = 'IAccessible.accValue(CHILDID_SELF)'
                        check(phase + ' ' + key + ' ' + layer + ' exposes the complete literal value',
                              value.get('result') == 'OBSERVED' and value.get('complete') is True
                              and value.get('method') == method and type(value.get('value')) is str
                              and value['value'].replace('\r\n', '\n') == target['expected_value'])
                record['status'] = 'PASS'

            observe('initial-source', 'text', status_text['loaded'])
            reader.location.SetFocus()
            pump(lambda: wx.Window.FindFocus() == reader.location)
            press(wx.WXK_TAB)
            pump(lambda: wx.Window.FindFocus() == reader.text)
            press(wx.WXK_TAB, wx.MOD_SHIFT)
            pump(lambda: wx.Window.FindFocus() == reader.location)
            check('actual Tab and Shift+Tab skip the static labels', True)
            press(wx.WXK_TAB)
            pump(lambda: wx.Window.FindFocus() == reader.text)
            press(wx.WXK_PAGEDOWN, wx.MOD_CONTROL)
            pump(lambda: not reader.busy and reader.controller.current.ordinal == 2)
            pump(lambda: wx.Window.FindFocus() == reader.text)
            check('actual next shortcut displays the exact second source', reader.text.GetValue() == pages[1])
            check('actual next shortcut persists the correct source position',
                  state.resume(workspace, book['edition']).index == 2)
            press(ord('L'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            pump(lambda: not reader.busy and wx.Window.FindFocus() == reader.location)
            observe('where-second-source', 'location', status_text['where'])
            check('source metadata retains ampersands and literal braces',
                  'Reader {literal} & AT&T — Джерело' in reader.location.GetValue()
                  and 'Author & literal' in reader.location.GetValue())
            press(wx.WXK_PAGEUP, wx.MOD_CONTROL)
            pump(lambda: not reader.busy and reader.controller.current.ordinal == 1)
            pump(lambda: wx.Window.FindFocus() == reader.text)
            press(wx.WXK_PAGEUP, wx.MOD_CONTROL)
            pump(lambda: not reader.busy and wx.Window.FindFocus() == reader.status)
            check('boundary navigation reports the existing literal error',
                  reader.status.GetValue() == status_text['boundary']
                  and reader.controller.current.ordinal == 1)
            observe('navigation-boundary-status', 'status', status_text['boundary'])
            close = next(child for child in reader.dialog.GetChildren()
                         if isinstance(child, wx.Button) and child.GetId() == wx.ID_CANCEL)
            press(wx.WXK_TAB)
            pump(lambda: wx.Window.FindFocus() == close)
            check('actual status Tab skips the label and disabled cancel control', True)
            check('close control retains localized accessible name',
                  close.GetName() == ('Закрити читач' if language == 'uk' else 'Close reader'))
            check('cancel control retains localized accessible name',
                  reader.cancel.GetName() == ('Скасувати операцію читання' if language == 'uk' else 'Cancel reader operation'))
            check('Reader location identifies the logical segment in the selected locale',
                  ('Сегмент 1 (без поділу на сторінки)' if language == 'uk'
                   else 'Segment 1 (unpaginated)') in reader.location.GetValue())
            check('host unsaved note is unchanged', note.GetValue() == note_value)
            check('original source bytes are unchanged', originals == {
                path.name: sha256(path.read_bytes()).hexdigest()
                for path in library.assets_dir.iterdir() if path.is_file()})
            check('reading creates no quotation selection evidence', library._selections == {})
            check('failed navigation preserves the last accepted resume position',
                  state.resume(workspace, book['edition']).index == 1)
            reader.close()
            check('reader closes its keyboard adapter and worker ownership',
                  reader.closed and reader.cancelled.is_set() and reader.keyboard._disposed)
            report['status'] = 'PASS'
        finally:
            if reader is not None:
                if not reader.dialog.IsBeingDeleted():
                    report['last_reader_state'] = dict(
                        closed=reader.closed, busy=reader.busy,
                        ordinal=reader.controller.current.ordinal if reader.controller.current else None,
                        values={key: getattr(reader, key).GetValue() for key, _ in fields})
                reader.close()
                reader.executor.shutdown(wait=True, cancel_futures=True)
                reader.dialog.Destroy()
            parent.Destroy()
            application.Yield()
    # Keep the native GUI event-loop activator alive through all OS events.
    del loop_activation


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=90)
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9a-f]{40}', args.source_commit) or not 1 <= args.timeout <= 300:
        parser.error('Use an exact source commit and a timeout between 1 and 300 seconds.')
    report = dict(status='FAIL', source_commit=args.source_commit, language=args.language, checks=[], provider_stages=[],
                  native_keyboard='wx.UIActionSimulator', physical_keyboard='NOT_RUN',
                  nvda='NOT_RUN', speech='NOT_RUN', installed_package='NOT_RUN',
                  value_normalization='CRLF to LF only; no trimming',
                  location_expectation='Production location formatter parity; source and status literals are independent',
                  probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    if sys.platform != 'win32':
        report.update(status='NOT_RUN', reason='An actual Windows wx desktop is required.')
    else:
        try:
            run(report, args.source_commit, args.timeout)
        except BaseException:
            report.update(status='FAIL', error=traceback.format_exc())
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # Keep console JSON lossless on legacy Windows code pages; the file remains UTF-8.
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 77 if report['status'] == 'NOT_RUN' else 1


if __name__ == '__main__':
    raise SystemExit(main())
