"""Actual source-only EN/UK reading editor, native input and provider receipts.

All dialogs, text controls, project/recovery storage and guards are production
objects. Only the original document is a synthetic local fixture. Keyboard
events are injected into owned native windows; physical input and NVDA are not
qualified by this probe.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
TITLE = 'Save All {title} & Київ'
ORIGINAL = 'Cancel {original} & Україна.\r\nSecond literal line.\r\n'
ADDITION = ' Added {reading} & text.'
RECOVERY = ' Recovery {draft} & raw.'
FIELDS = {
    'en': (
        'Original source and reading-copy status', 'Original text (read only)',
        '&Editable reading copy (not quotation evidence)', 'Reading-copy save and operation status',
    ),
    'uk': (
        'Початкове джерело й стан копії для читання', 'Початковий текст (лише читання)',
        'Редагована копія для читання (не джерело цитат) (&C)', 'Стан збереження копії та поточної операції',
    ),
}
BUTTONS = {
    'en': (
        '&Save project (Ctrl+S)', 'Save &as (Ctrl+Shift+S)', '&Undo revision (Ctrl+Z)',
        '&Redo revision (Ctrl+Y)', 'Normalize s&pacing', '&Add pronunciation',
        'Pronunciation &dictionary', 'Preview pro&nunciation', '&Find and replace',
        'Compare &original', '&Export UTF-8 text', 'Save and open Audio S&tudio',
        'Save all open drafts', 'Import dictionary...', 'Export dictionary...',
        'Read current copy aloud...', 'Review spelling...', 'Reader appearance...',
        'Paced reading...', 'Prepare speech text...', 'Find in current copy (Ctrl+F)',
        'Find next (F3)', 'Cancel preview', 'C&lose',
    ),
    'uk': (
        'Зберегти проєкт (Ctrl+S) (&S)', 'Зберегти як (Ctrl+Shift+S) (&A)',
        'Скасувати ревізію (Ctrl+Z) (&U)', 'Повторити ревізію (Ctrl+Y) (&R)',
        'Нормалізувати пробіли (&P)', 'Додати вимову (&V)', 'Словник вимови (&D)',
        'Переглянути вимову (&N)', 'Пошук і заміна (&F)', 'Порівняти з оригіналом (&O)',
        'Експортувати текст UTF-8 (&E)', 'Зберегти й відкрити аудіостудію (&T)',
        'Зберегти всі відкриті чернетки', 'Імпортувати словник...', 'Експортувати словник...',
        'Читати поточну копію вголос...', 'Перевірити правопис...', 'Вигляд читалки...',
        'Читання в заданому темпі...', 'Підготувати текст для озвучення...',
        'Знайти в поточній копії (Ctrl+F)', 'Знайти далі (F3)', 'Скасувати перегляд',
        'Закрити (&L)',
    ),
}
CAPTIONS = {
    'en': (
        'Reading copy — ', 'Find in the current reading copy', 'Text to find',
        'Save reading project as', 'Name of the new reading project',
        'Unsaved reading copy', 'Open reading copy', 'Recover reading draft',
        'Edit the reading copy. Ctrl+S saves; Ctrl+Shift+S creates a new copy.',
        'Reading project saved. Original source unchanged.',
        'Enter up to 256 characters on one line to find in the current copy.',
    ),
    'uk': (
        'Копія для читання — ', 'Пошук у поточній копії для читання', 'Текст для пошуку',
        'Зберегти проєкт читання як', 'Назва нового проєкту читання',
        'Незбережена копія для читання', 'Відкрити копію для читання', 'Відновити чернетку читання',
        'Редагуйте копію для читання. Ctrl+S зберігає її, Ctrl+Shift+S створює нову копію.',
        'Проєкт читання збережено. Початкове джерело не змінено.',
        'Введіть до 256 символів в одному рядку для пошуку в поточній копії.',
    ),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def accessible_name(label):
    return label[:-5] if label.endswith(')') and label[-5:-2] == ' (&' else label.replace('&', '')


def run_native(report, timeout):
    import ctypes
    from ctypes import wintypes
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.narration import NarrationStore, new_project
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.narration_editor import open_narration_editor, show_narration_projects

    require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
    language = report['language']
    captions, field_labels, button_labels = CAPTIONS[language], FIELDS[language], BUTTONS[language]
    title = captions[0] + TITLE
    provider_path = ROOT / 'tests/ui/probe_literature_matrix_providers.py'
    spec = importlib.util.spec_from_file_location('narration_provider_observer', provider_path)
    observer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(observer)
    report['provider_helpers_sha256'] = {
        name: sha256((provider_path.parent / name).read_bytes()).hexdigest()
        for name in ('probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')
    }
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    errors, timers, returned = [], [], []

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + timeout
    active = dict(done=False, case='initialization')
    report.update(wx=wx.version(), native_keyboard='EXECUTED')

    def check(message, condition):
        require(condition, message)
        report['checks'].append(message)

    def owned(window):
        handle, pid = user.GetForegroundWindow(), wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return bool(handle and handle == int(window.GetHandle()) and pid.value == os.getpid())

    def key(window, code, modifiers=wx.MOD_NONE):
        require(owned(window), 'Native input requires the exact owned foreground dialog.')
        require(simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        report['keyboard_events'].append(dict(key=code, modifiers=modifiers,
            hwnd=int(window.GetHandle()), title=window.GetTitle()))

    def type_text(window, text):
        require(owned(window) and text.isascii(), 'Native text input requires an owned window and ASCII fixture.')
        require(simulator.Text(text.encode('ascii')), 'Windows refused the injected native text.')
        report['keyboard_events'].append(dict(text=text, hwnd=int(window.GetHandle()), title=window.GetTitle()))

    def wait(predicate, message, seconds=15):
        until = min(deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not errors, '\n'.join(errors))
            result = predicate()
            if result:
                return result
            yield
        raise TimeoutError(message)

    def modal(caption):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                     and window.IsShown() and window.IsModal() and window.GetTitle() == caption), None)

    def children(window):
        result = []
        for child in window.GetChildren():
            result.append(child)
            result.extend(children(child))
        return result

    def editor_fields(dialog):
        values = {control.GetName(): control for control in children(dialog) if isinstance(control, wx.TextCtrl)}
        expected = [accessible_name(label) for label in field_labels]
        check('four exact current-locale editor field names', set(values) == set(expected))
        return dict(zip(('origin', 'original', 'editor', 'status'), (values[name] for name in expected), strict=True))

    def focus(dialog, control):
        control.SetFocus()
        yield from wait(lambda: control.HasFocus() and owned(dialog), 'The native editor did not own focus.')

    def providers(phase, dialog, fields, values, focused, *, include_buttons=False):
        targets = []
        order = dialog.GetChildren()
        for index, (name, control) in enumerate(fields.items()):
            label = field_labels[('origin', 'original', 'editor', 'status').index(name)]
            preceding = order[order.index(control) - 1]
            check('visible native label immediately precedes ' + name,
                  isinstance(preceding, wx.StaticText) and preceding.GetLabel() == label)
            targets.append(dict(control=name, hwnd=int(control.GetHandle()), expected_name=label.replace('&', ''),
                expected_uia_role=50004, expected_msaa_role=42, expected_value=values[name],
                expected_focus=(name == focused), expected_enabled=True, expected_readonly=(name != 'editor'),
                value_pattern='multiline'))
        if include_buttons:
            buttons = [control for control in dialog.GetChildren() if isinstance(control, wx.Button)]
            check('all 24 visible editor action captions use the selected language',
                  [button.GetLabel() for button in buttons] == list(button_labels))
            check('all editor button wx names omit only native mnemonic markers',
                  [button.GetName() for button in buttons] == [accessible_name(label) for label in button_labels])
            for index, (button, label) in enumerate(zip(buttons, button_labels, strict=True)):
                targets.append(dict(control='button_' + str(index), hwnd=int(button.GetHandle()),
                    expected_name=label.replace('&', ''), expected_uia_role=50000, expected_msaa_role=43,
                    expected_focus=False, expected_enabled=(index != 22)))
        stage = dict(phase=phase, status='FAIL', targets=targets, rows=[])
        report['provider_stages'].append(stage)
        stage['rows'] = observer.observe(app, targets, min(25, max(1, deadline - monotonic())))
        for target, row in zip(targets, stage['rows'], strict=True):
            require(row['control'] == target['control'] and row['hwnd'] == target['hwnd'], 'Provider target identity changed.')
            for layer in ('uia', 'msaa'):
                data = row[layer]
                require(data['result'] == 'OBSERVED' and data['name'] == target['expected_name'], repr(row))
                require(data['role'] == target['expected_' + layer + '_role'], repr(row))
                if 'expected_value' in target:
                    value = data['value_observation']
                    require(value['result'] == 'OBSERVED' and value['complete'] is True, repr(row))
                    require(value['value'].replace('\r\n', '\n') == target['expected_value'], repr(row))
            require(row['uia']['enabled'] is target['expected_enabled'], repr(row))
            require(row['uia']['has_focus'] is target['expected_focus'], repr(row))
            state = row['msaa']['state']
            require(type(state) is int and bool(state & 1) is (not target['expected_enabled']), repr(row))
            require(bool(state & 4) is target['expected_focus'], repr(row))
            if 'expected_readonly' in target:
                require(row['uia']['focusable'] is True and bool(state & 0x100000), repr(row))
                require(bool(state & 0x40) is target['expected_readonly'], repr(row))
        stage['status'] = 'PASS'

    def text_prompt(caption, label, value, *, cancel=False):
        prompt = yield from wait(lambda: modal(caption), 'The localized text prompt did not open: ' + caption)
        fields = [control for control in children(prompt) if isinstance(control, wx.TextCtrl)]
        check('nested text prompt has its exact translated field name', len(fields) == 1 and fields[0].GetName() == label)
        check('nested OK and Cancel names follow the editor language',
              prompt.FindWindow(wx.ID_OK).GetName() == ('Гаразд' if language == 'uk' else 'OK')
              and prompt.FindWindow(wx.ID_CANCEL).GetName() == ('Скасувати' if language == 'uk' else 'Cancel'))
        yield from focus(prompt, fields[0])
        if not cancel:
            key(prompt, ord('A'), wx.MOD_CONTROL)
            type_text(prompt, value)
            yield
        key(prompt, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
        yield from wait(lambda: modal(caption) is None, 'The native text prompt did not close.')

    def choice(caption, expected, index, *, cancel=False):
        prompt = yield from wait(lambda: modal(caption), 'The localized choice did not open: ' + caption)
        lists = [control for control in children(prompt) if isinstance(control, wx.ListBox)]
        check('native choice preserves exact ordered literal options', len(lists) == 1 and lists[0].GetStrings() == expected)
        yield from focus(prompt, lists[0])
        key(prompt, wx.WXK_HOME)
        for _ in range(index):
            key(prompt, wx.WXK_DOWN)
        yield from wait(lambda: lists[0].GetSelection() == index, 'Native arrows did not select the expected option.')
        key(prompt, wx.WXK_ESCAPE if cancel else wx.WXK_RETURN)
        yield from wait(lambda: modal(caption) is None, 'The native choice did not close.')

    with TemporaryDirectory(prefix='res02-narration-locale-') as temporary:
        private = Path(temporary).resolve(strict=True)
        source = private / 'Original {literal}.txt'
        original_bytes = ORIGINAL.encode('utf-8')
        source.write_bytes(original_bytes)
        library = LibraryApp(private / 'library')
        workspace = library.create_workspace('Synthetic native editor')
        store = NarrationStore(library.root)
        project = new_project(ORIGINAL, title=TITLE, original_path=str(source))
        frame = DesktopFrame(library, ui_language=language)
        app.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame._open_workspace(workspace)
        expected_original = ORIGINAL.replace('\r\n', '\n')
        expected_edited, expected_recovered = expected_original + ADDITION, expected_original + ADDITION + RECOVERY
        provenance = (
            f'Копію для читання імпортовано з {source}. Початковий файл залишається незмінним. Відредагований текст не є перевіреною цитатою.'
            if language == 'uk' else
            f'Reading copy imported from {source}. The original file stays unchanged. Edited text is not a verified quotation.'
        )

        def guard():
            require(frame.library is library and frame.active == (workspace, None) and not frame._closing,
                    'The native editor owner changed.')

        def invoke(recover=False):
            try:
                returned.append(show_narration_projects(frame, store, guard=guard) if recover
                                else open_narration_editor(frame, store, project, guard=guard))
            except BaseException:
                errors.append(traceback.format_exc())
                active['done'] = True

        def complete(case, count):
            check('original source file remains byte-identical: ' + case, source.read_bytes() == original_bytes)
            check('actual reading-project count: ' + case, len(store.list_projects()) == count)
            report['cases'].append(dict(case=case, status='PASS', projects=count,
                                       source_sha256=sha256(source.read_bytes()).hexdigest()))

        def saved(text):
            try:
                value, digest = store.load(project.id)
            except FileNotFoundError:
                return False
            return value.current_text == text and value.original_text == ORIGINAL and value.original_sha256 == sha256(original_bytes).hexdigest()

        def scenario():
            yield from wait(lambda: frame.IsEnabled() and not frame.working and not frame.busy
                            and frame.active == (workspace, None), 'The actual desktop library did not settle.')
            wx.CallAfter(invoke)
            dialog = yield from wait(lambda: modal(title), 'The localized reading editor did not open.')
            check('actual editor inherits current UI language and owned desktop', dialog.ui_language == language and dialog.GetParent() is frame)
            fields = editor_fields(dialog)
            yield from wait(lambda: fields['editor'].HasFocus() and owned(dialog), 'The actual editor lacked initial text focus.')
            values = dict(origin=provenance, original=expected_original, editor=expected_original, status=captions[8])
            check('original and provenance are readonly; the copy is independently editable',
                  not fields['origin'].IsEditable() and not fields['original'].IsEditable()
                  and not fields['status'].IsEditable() and fields['editor'].IsEditable())
            providers('initial', dialog, fields, values, 'editor', include_buttons=True)
            complete('editor.open', 0)

            key(dialog, wx.WXK_TAB)
            yield from wait(fields['status'].HasFocus, 'Tab did not leave the editable multiline text.')
            key(dialog, wx.WXK_TAB, wx.MOD_SHIFT)
            yield from wait(fields['editor'].HasFocus, 'Shift Tab did not return to the editor.')
            key(dialog, ord('F'), wx.MOD_CONTROL)
            yield from text_prompt(captions[1], captions[2], '', cancel=True)
            yield from focus(dialog, fields['editor'])
            key(dialog, ord('F'), wx.MOD_CONTROL)
            yield from text_prompt(captions[1], captions[2], 'Cancel')
            yield from wait(lambda: fields['editor'].HasFocus() and fields['editor'].GetStringSelection() == 'Cancel',
                            'The actual find dialog did not select the exact original word.')
            complete('editor.keyboard', 0)

            key(dialog, ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: saved(ORIGINAL), 'The initial native save changed original CRLF bytes.')
            yield from focus(dialog, fields['editor'])
            key(dialog, wx.WXK_END, wx.MOD_CONTROL)
            type_text(dialog, ADDITION)
            yield from wait(lambda: fields['editor'].GetValue() == expected_edited, 'Native text input did not edit the reading copy.')
            key(dialog, ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: saved(expected_edited), 'Native Ctrl+S did not durably save the edited copy.')
            key(dialog, ord('Z'), wx.MOD_CONTROL)
            yield from wait(lambda: fields['editor'].GetValue() == expected_original, 'Native Undo did not restore the original revision.')
            key(dialog, ord('Y'), wx.MOD_CONTROL)
            yield from wait(lambda: fields['editor'].GetValue() == expected_edited, 'Native Redo did not restore the edited revision.')
            key(dialog, ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: saved(expected_edited) and fields['status'].GetValue() == captions[9], 'Native saved status was not localized.')
            key(dialog, ord('S'), wx.MOD_CONTROL | wx.MOD_SHIFT)
            yield from text_prompt(captions[3], captions[4], '', cancel=True)
            check('cancelled Save As retains the literal original project identity', [row['project'].id for row in store.list_projects()] == [project.id])
            complete('editor.save_revision', 1)

            key(dialog, ord('F'), wx.MOD_CONTROL)
            yield from text_prompt(captions[1], captions[2], ' ')
            yield from wait(lambda: fields['status'].HasFocus() and fields['status'].GetValue() == captions[10],
                            'Invalid find input did not receive localized status focus.')
            check('validation refusal preserves the current reading text and durable project',
                  fields['editor'].GetValue() == expected_edited and saved(expected_edited))
            providers('validation', dialog, {'status': fields['status']}, {'status': captions[10]}, 'status')
            complete('editor.validation', 1)

            yield from focus(dialog, fields['editor'])
            key(dialog, wx.WXK_END, wx.MOD_CONTROL)
            type_text(dialog, RECOVERY)
            yield from wait(lambda: fields['editor'].GetValue() == expected_recovered, 'Native recovery edit was not visible.')
            options = (['Зберегти проєкт і закрити', 'Зберегти чернетку для відновлення й закрити', 'Продовжити редагування']
                       if language == 'uk' else ['Save project and close', 'Keep recovery draft and close', 'Keep editing'])
            key(dialog, wx.WXK_ESCAPE)
            yield from choice(captions[5], options, 0, cancel=True)
            check('native close cancellation preserves the open unsaved edit',
                  modal(title) is dialog and fields['editor'].GetValue() == expected_recovered and saved(expected_edited))
            key(dialog, wx.WXK_ESCAPE)
            yield from choice(captions[5], options, 1)
            yield from wait(lambda: modal(title) is None and len(returned) == 1, 'Keep recovery draft did not finish the actual editor.')
            draft, _ = store.load(project.id, draft=True)
            check('actual durable recovery retains exact edited text and original source',
                  draft.current_text == expected_recovered and draft.original_text == ORIGINAL and saved(expected_edited))
            complete('editor.close_cancel', 1)

            wx.CallAfter(invoke, True)
            suffix = ' — доступна чернетка для відновлення' if language == 'uk' else ' — recovery draft available'
            yield from choice(captions[6], [TITLE + suffix + ' — ' + project.id], 0)
            recovery_options = (['Відновити збережену чернетку', 'Відкрити останній збережений проєкт', 'Скасувати']
                                if language == 'uk' else ['Recover saved draft', 'Open last saved project', 'Cancel'])
            yield from choice(captions[7], recovery_options, 0)
            reopened = yield from wait(lambda: modal(title), 'The explicitly chosen recovery editor did not reopen.')
            current = editor_fields(reopened)
            yield from wait(lambda: current['editor'].HasFocus() and owned(reopened), 'Recovered editor did not own focus.')
            values = dict(origin=provenance, original=expected_original, editor=expected_recovered, status=captions[8])
            providers('recovered', reopened, current, values, 'editor')
            check('reopened native editor keeps exact recovery text', current['editor'].GetValue() == expected_recovered)
            key(reopened, ord('S'), wx.MOD_CONTROL)
            yield from wait(lambda: saved(expected_recovered), 'Recovered native text was not durably saved.')
            check('confirmed recovered save clears only its actual recovery draft', store.list_projects()[0]['draft'] is False)
            key(reopened, wx.WXK_ESCAPE)
            yield from wait(lambda: modal(title) is None and len(returned) == 2, 'The saved recovered editor did not close.')
            complete('editor.recover', 1)
            report['saved_and_reopened_projects'] = 1
            report['original_sha256'] = sha256(original_bytes).hexdigest()

        procedure = scenario()

        def drive():
            if active['done']:
                return
            try:
                require(monotonic() < deadline, 'The native narration probe exceeded its deadline.')
                next(procedure)
            except StopIteration:
                active['done'] = True
                return
            except BaseException:
                errors.append(traceback.format_exc())
                active['done'] = True
                for window in wx.GetTopLevelWindows():
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                return
            timers.append(wx.CallLater(25, drive))

        try:
            wx.CallAfter(drive)
            while not active['done']:
                app.Yield()
                wx.MilliSleep(10)
            require(not errors, '\n'.join(errors))
            check('all six native editor lifecycle cases completed', len(report['cases']) == 6)
        finally:
            active['done'] = True
            for timer in timers:
                timer.Stop()
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            frame.Destroy()
            app.Yield()
            del activation


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
                  checks=[], cases=[], keyboard_events=[], provider_stages=[],
                  nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_language_acceptance='NOT_RUN',
                  application_build='NOT_RUN', application_install='NOT_RUN', application_installed=False)
    settled = Event()

    def watchdog():
        if not settled.wait(args.timeout + 30):
            report.update(status='FAIL', error='The actual native modal workflow exceeded its watchdog.')
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'This required source probe runs on Windows with -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')), 'The application must remain uninstalled.')
        require(0 < args.timeout <= 300, 'The native timeout must be between 1 and 300 seconds.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The editor probe differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        run_native(report, args.timeout)
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [
            name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')])
        report['probe_sha256'] = sha256(script.read_bytes()).hexdigest()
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
