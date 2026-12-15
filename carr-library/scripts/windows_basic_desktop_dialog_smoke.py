"""Actual source-only EN/UK Help, original-text, import and topic-export routes.

The production DesktopFrame dispatches its bound commands and real workers.
Only disposable fixture setup uses direct data/focus APIs. Modal decisions,
typing and format selection use owned foreground Windows keyboard input. A
separate process observes complete UIA/MSAA values. Python profiling records
actual worker returns without replacing any worker, translator or renderer.
Physical keyboard, NVDA speech, final build/install and human review are NOT_RUN.
"""
from argparse import ArgumentParser
from base64 import b64encode
import ctypes
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, sleep
import traceback

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {
    'keyboard': 'help.keyboard', 'installation': 'help.installation',
    'formats': 'menu.dd036d3b519c11356543e856', 'credits': 'delivery.pdfium_credits',
    'add': 'library.add_text', 'import': 'library.import', 'export': 'research.export_topic',
}
CASES = ('help_keyboard', 'help_installation', 'help_formats', 'help_credits',
         'add_title_cancel', 'add_body_cancel', 'add_save', 'import_cancel',
         'import_txt', 'import_markdown', 'export_cancel', 'export_markdown',
         'export_ris', 'export_existing_no', 'export_private_refused', 'export_extension_refused')
TITLE = 'Added original {title} & exact'
BODY = 'Exact added {source} & <literal>.\nSecond original line.\n'
QUOTE = 'Railway exact {source} & Україна.'
NOTE = 'PRIVATE SAVED NOTE {literal} & Україна'
DRAFT = 'UNSAVED DRAFT {literal} & Україна'
LABELS = {
    'en': dict(keyboard='Keyboard guide', installation='Installation check',
        credits='PDF renderer credits', add='Add original text', title='Source title',
        body='Original source text', body_prompt='Enter the original text exactly. Notes belong in Evidence and Notes.',
        import_title='Import locally owned books', import_details='Import details',
        imported='1 of 1 books imported. ', export_title='Export topic',
        export_saved='Topic exported with quotations and research notes kept separate.',
        ris_saved='Bibliography exported. Quotations and research notes are not included.',
        private_error='Export not completed: Choose an export destination outside the private library folder.',
        extension_error='Export not completed: The selected format needs a .html filename. Export again with the matching filename or file type.',
        replace='Replace export file', no='No', ok='OK', cancel='Cancel', close='Close',
        status='Library operation status',
        formats=('Markdown (*.md)', 'Plain text (*.txt)', 'RIS (*.ris)', 'BibTeX (*.bib)',
                 'CSV (*.csv)', 'Word document (*.docx)', 'HTML document (*.html)'),
        checks=('original import', 'scoped search', 'exact quotation', 'workspace isolation',
                'saved research', 'reopen persistence', 'academic reading list', 'bibliography export', 'backup and restore'),
        all_passed='All checks passed.', warning='Markdown notation is preserved as literal source text.'),
    'uk': dict(keyboard='Посібник з керування клавіатурою', installation='Перевірка встановлення',
        credits='Авторство компонентів PDF', add='Додати оригінальний текст', title='Назва джерела',
        body='Оригінальний текст джерела', body_prompt='Введіть оригінальний текст без змін. Нотатки додавайте в розділі «Цитати й нотатки».',
        import_title='Імпортувати локальні книжки', import_details='Подробиці імпорту',
        imported='Імпортовано книжок: 1 із 1. ', export_title='Експортувати тему',
        export_saved='Тему експортовано з цитатами окремо від дослідницьких нотаток.',
        ris_saved='Бібліографію експортовано. Цитати й дослідницькі нотатки не включено.',
        private_error='Експорт не завершено: Виберіть місце експорту поза приватною папкою бібліотеки.',
        extension_error='Експорт не завершено: Для вибраного формату потрібне розширення .html. Повторіть експорт із відповідним ім’ям або типом файла.',
        replace='Заміна файла експорту', no='Залишити наявний файл', ok='Гаразд (O)', cancel='Скасувати (C)', close='Закрити (C)',
        status='Стан операцій бібліотеки',
        formats=('Markdown (*.md)', 'Звичайний текст (*.txt)', 'RIS (*.ris)', 'BibTeX (*.bib)',
                 'CSV (*.csv)', 'Документ Word (*.docx)', 'Документ HTML (*.html)'),
        checks=('імпорт оригіналу', 'пошук у вибраній області', 'точна цитата', 'ізоляція бібліотек',
                'збережене дослідження', 'збереження даних після повторного відкриття', 'академічний список читання',
                'експорт бібліографії', 'резервне копіювання й відновлення'),
        all_passed='Усі перевірки пройдено.', warning='Розмітку Markdown збережено як буквальний текст джерела.'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def retained_bytes(raw):
    return dict(sha256=sha256(raw).hexdigest(), bytes=len(raw), content_base64=b64encode(raw).decode('ascii'))


def rich_value_matches(actual, expected, layer):
    # Match the entire native paragraph representation, retaining the raw value.
    # RichEdit TOM uses CR/CRLF paragraphs and an undeletable final CR in MSAA:
    # https://learn.microsoft.com/en-us/windows/win32/api/tom/nn-tom-itextrange
    # https://learn.microsoft.com/en-us/windows/win32/api/tom/nf-tom-itextrange-gettext
    # Never strip whitespace, remove formfeeds, or accept a truncated prefix.
    suffix = '\r' if layer == 'msaa' else ''
    return layer in ('uia', 'msaa') and actual in (
        expected + suffix, expected.replace('\n', '\r') + suffix,
        expected.replace('\n', '\r\n') + suffix)


def provider_conformance(target, row, *, allow_legacy_limit=False):
    """Validate actual providers without changing their original observations."""
    require(row['control'] == target['control'] and row['hwnd'] == target['hwnd'], 'Observed provider identity changed.')
    for layer in ('uia', 'msaa'):
        actual = row[layer]
        require(actual['result'] == 'OBSERVED' and actual['name'] == target['expected_name']
            and actual['role'] == target['expected_' + layer + '_role'], repr(row))
    state = row['msaa']['state']
    require(row['uia']['enabled'] is True and not state & 1
        and row['uia']['has_focus'] is target['expected_focus']
        and bool(state & 4) is target['expected_focus'], repr(row))
    if 'expected_readonly' in target:
        require(bool(state & 0x40) is target['expected_readonly']
            and row['uia']['focusable'] is True and bool(state & 0x100000), repr(row))
    if 'expected_value' not in target:
        return None
    expected, rich = target['expected_value'], target['value_pattern'] == 'text'
    coverage = dict(control=target['control'], hwnd=target['hwnd'])
    for layer in ('uia', 'msaa'):
        value = row[layer]['value_observation']
        require(value['result'] == 'OBSERVED' and value['complete'] is True, repr(row))
        raw = value['value']
        units = len(raw.encode('utf-16-le', errors='surrogatepass')) // 2
        require(value['utf16_units'] == units and value['limit'] == 65536 and units <= 65536, repr(row))
        if rich:
            require(value['method'] == ('IUIAutomationTextPattern.DocumentRange.GetText' if layer == 'uia'
                else 'IAccessible.accValue(CHILDID_SELF)'), repr(row))
            full = rich_value_matches(raw, expected, layer)
        else:
            full = raw.replace('\r\n', '\n') == expected
        if full:
            coverage[layer] = dict(result='OBSERVED_FULL_VALUE', complete=True, utf16_units=units)
            continue
        # A long RichEdit has full UIA TextPattern content, while its legacy
        # accValue can expose only 4095 UTF-16 units. This is limited evidence,
        # never a complete MSAA value. Bind it to the full independently read UIA
        # text, keep the raw row immutable, and require every prefix code unit.
        native_units = len(expected.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le', errors='surrogatepass')) // 2
        require(allow_legacy_limit and rich and layer == 'msaa' and target['expected_readonly'] is True
            and native_units > 4096 and units == 4095
            and target['native_class'].casefold() in ('richedit20w', 'richedit50w')
            and coverage['uia']['complete'] is True, repr(row))
        full_uia = row['uia']['value_observation']['value']
        full_native = (full_uia + '\r').encode('utf-16-le', errors='surrogatepass')
        require(len(full_native) > 4095 * 2 and raw.encode('utf-16-le', errors='surrogatepass') == full_native[:4095 * 2], repr(row))
        coverage[layer] = dict(result='OBSERVED_LIMITED_PREFIX', complete=False,
            utf16_units=units, provider_limit_utf16=4095,
            raw_sha256=sha256(raw.encode('utf-16-le', errors='surrogatepass')).hexdigest(),
            complete_text_source='IUIAutomationTextPattern.DocumentRange.GetText',
            full_uia_sha256=sha256(full_uia.encode('utf-16-le', errors='surrogatepass')).hexdigest())
    return coverage


def file_type_state_matches(state, *, dialog, combo, pid, dropped, index=None, label=None):
    """Admit only the declared owned combo/list and its observed keyboard state."""
    owned = (state['dialog_hwnd'] == state['foreground_hwnd'] == dialog
        and state['combo_hwnd'] == combo and state['combo_class'].casefold() == 'combobox'
        and state['foreground_pid'] == state['combo_pid'] == state['list_pid'] == pid
        and state['list_hwnd'] > 0 and state['combo_enabled'] is True
        and (not state['item_hwnd'] or state['item_pid'] == pid))
    focus = {combo, state['item_hwnd']} | ({state['list_hwnd']} if dropped else set())
    return (owned and state['focus_hwnd'] > 0 and state['focus_hwnd'] in focus
        and state['dropped'] is dropped and state['list_visible'] is dropped
        and 0 <= state['selected_index'] < 7
        and (index is None or state['selected_index'] == index)
        and (label is None or state['current_label'] == label))


def observe_native(app, targets, timeout):
    """Use the original real provider reader with a declared full-Help bound.

    Only this isolated client raises its local observation allowance to 65,536
    UTF-16 units. The shared reader and its refusal of incomplete/error values
    remain unchanged. No native provider or product method is replaced.
    """
    with TemporaryDirectory(prefix='res02-basic-providers-') as directory:
        out_path, err_path = Path(directory)/'out.json', Path(directory)/'err.txt'
        target_path = Path(directory)/'targets.json'
        raw_targets = json.dumps(targets, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        require(len(raw_targets) <= 1048576, 'The complete native provider request exceeds one MiB.')
        target_path.write_bytes(raw_targets)
        with out_path.open('w', encoding='utf-8') as out, err_path.open('w', encoding='utf-8') as err:
            process = subprocess.Popen([sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                '--provider-client', str(target_path), sha256(raw_targets).hexdigest()], stdout=out, stderr=err)
            try:
                until = monotonic() + timeout
                while process.poll() is None and monotonic() < until:
                    app.Yield()
                    sleep(.01)
                require(process.poll() is not None, 'The independent native provider observation exceeded its bound.')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
        require(process.returncode == 0, 'Provider client failed: ' + err_path.read_text(encoding='utf-8'))
        result = json.loads(out_path.read_text(encoding='utf-8'))
        require(result['client_pid'] != os.getpid() and len(result['rows']) == len(targets), 'Provider process/target identity differs.')
        return result['rows']


class Probe:
    def __init__(self, report, timeout):
        import wx
        require(wx.Platform == '__WXMSW__', 'Actual Windows native wx controls are required.')
        self.wx, self.report = wx, report
        self.labels = LABELS[report['language']]
        self.errors, self.timers, self.done, self.case = [], [], False, 'initialization'
        self.deadline, self.active_title = monotonic() + timeout, None
        self.native = load_helper('basic_foreground', ROOT / 'tests/ui/native_application_recovery_smoke.py').Foreground()
        probe = self

        class App(wx.App):
            def OnExceptionInMainLoop(self):
                probe.fail(traceback.format_exc())
                return False

        self.app, self.loop = App(False), wx.GUIEventLoop()
        self.activation, self.simulator = wx.EventLoopActivator(self.loop), wx.UIActionSimulator()
        report.update(wx=wx.version(), native_keyboard='EXECUTED', menu_dispatch='REAL_BOUND_WX_MENU_EVENTS',
            worker_observation='READ_ONLY_PYTHON_PROFILE_CALL_RETURN', product_pid=os.getpid(),
            provider_value_limit_utf16=65536,
            file_picker_system_chrome='host OS language; exact application-owned title and format labels')

    def save_progress(self):
        path = Path(self.report['report_path'])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_name(path.stem + '-progress.json').write_text(
            json.dumps(self.report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def wait(self, predicate, message, seconds=20):
        until = min(self.deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not self.errors, '\n'.join(self.errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(message)

    def key(self, title, code, modifiers=0):
        hwnd = self.native.title(title)
        require(hwnd and self.simulator.Char(code, modifiers), 'The exact owned foreground window refused native input.')
        self.report['keyboard_events'].append(dict(case=self.case, title=title, hwnd=hwnd, key=code, modifiers=modifiers))

    def type_text(self, title, value):
        hwnd = self.native.title(title)
        require(hwnd and value.isascii() and self.simulator.Text(value.encode('ascii')), 'Owned ASCII text input failed.')
        self.report['keyboard_events'].append(dict(case=self.case, title=title, hwnd=hwnd, text=value))

    def children(self, window):
        return [child for direct in window.GetChildren() for child in (direct, *self.children(direct))]

    def modal(self, title):
        return next((w for w in self.wx.GetTopLevelWindows() if isinstance(w, self.wx.Dialog)
            and not w.IsBeingDeleted() and w.IsShown() and w.IsModal() and w.GetTitle() == title), None)

    def target(self, control, name, *, value=None, rich=False):
        text = isinstance(control, self.wx.TextCtrl)
        row = dict(control=str(control.GetId()), hwnd=int(control.GetHandle()), expected_name=name,
            expected_uia_role=(50030 if rich else 50004) if text else 50000, expected_msaa_role=42 if text else 43,
            expected_focus=bool(control.HasFocus()), expected_enabled=True)
        if text:
            row.update(value_pattern='text' if rich else 'multiline', expected_value=value, expected_readonly=not control.IsEditable())
        if rich:
            require(text, 'A full RichEdit value requires an actual text control.')
            row['native_class'] = self.native.text(row['hwnd'], class_name=True)
            require(row['native_class'].casefold() in ('richedit20w', 'richedit50w'), 'The text document is not a native Unicode RichEdit.')
        return row

    def providers(self, phase, targets):
        stage = dict(case=self.case, phase=phase, status='FAIL', targets=targets, rows=[], content_conformance=[])
        self.report['provider_stages'].append(stage)
        stage['rows'] = observe_native(self.app, targets, min(25, max(1, self.deadline - monotonic())))
        for target, row in zip(targets, stage['rows'], strict=True):
            if target.get('value_pattern') == 'text':
                require(self.native.text(target['hwnd'], class_name=True) == target['native_class'],
                        'The observed RichEdit class changed.')
            coverage = provider_conformance(target, row, allow_legacy_limit=phase in ('full_body', 'import_warning'))
            if coverage is not None:
                stage['content_conformance'].append(coverage)
                if coverage['msaa']['complete'] is False:
                    self.report['msaa_value_limits'].append(dict(case=self.case, phase=phase,
                        control=target['control'], hwnd=target['hwnd'], **coverage['msaa']))
        stage['status'] = 'PASS'

    def settled(self):
        return self.frame.IsEnabled() and not self.frame.working and not self.frame.busy

    def tab_to(self, title, target):
        for _ in range(32):
            if target.HasFocus():
                return
            before = self.native.focus()
            self.key(title, self.wx.WXK_TAB)
            yield from self.wait(lambda: self.native.focus() != before, 'Native Tab did not move focus.', 3)
        raise AssertionError('The declared enabled control is unreachable by native Tab.')

    def text_entry(self, title, prompt, value, *, multiline=False, cancel=False):
        self.active_title = title
        dialog = yield from self.wait(lambda: self.modal(title), 'Actual text-entry dialog did not open: ' + title)
        fields = [c for c in self.children(dialog) if isinstance(c, self.wx.TextCtrl)]
        require(len(fields) == 1, 'Expected exactly one native source text field.')
        field = fields[0]
        require(field.IsEditable() and field.IsMultiLine() is multiline and field.GetValue() == '',
                'The real editable text-entry mode or initial value differs.')
        # Pinned wxWidgets 3.2.8 TextEntryDialog::Create adds TE_RICH2 to
        # multiline controls. Bind that actual style and its native class.
        require(bool(field.GetWindowStyleFlag() & self.wx.TE_RICH2) is multiline,
                'The real text-entry style differs from the declared multiline control.')
        require(any(isinstance(c, self.wx.StaticText) and c.GetLabel() == prompt for c in self.children(dialog)),
                'The exact localized visible source prompt is missing.')
        yield from self.wait(lambda: self.native.title(title) and field.HasFocus(), 'Native source field lacks initial focus.')
        if value is not None:
            self.type_text(title, value)
            yield from self.wait(lambda: self.native.title(title) and field.HasFocus() and field.GetValue() == value,
                                 'Native source text did not settle to every literal character.')
            self.report['text_inputs'].append(dict(case=self.case, title=title, prompt=prompt,
                hwnd=int(field.GetHandle()), value=field.GetValue(), exact_focus=True, multiline=multiline))
        self.providers('text_entry', [self.target(field, prompt, value=field.GetValue(), rich=multiline),
            self.target(dialog.FindWindow(self.wx.ID_OK), self.labels['ok']),
            self.target(dialog.FindWindow(self.wx.ID_CANCEL), self.labels['cancel'])])
        if cancel:
            self.key(title, self.wx.WXK_ESCAPE)
        else:
            yield from self.tab_to(title, dialog.FindWindow(self.wx.ID_OK))
            self.key(title, self.wx.WXK_RETURN)
        yield from self.wait(lambda: self.modal(title) is None, 'The actual text-entry dialog did not close.')

    def read_report(self, title, expected, *, phase='full_body'):
        self.active_title = title
        dialog = yield from self.wait(lambda: self.modal(title), 'Actual read-only report did not open: ' + title, 35)
        field, = [c for c in self.children(dialog) if isinstance(c, self.wx.TextCtrl)]
        yield from self.wait(lambda: self.native.title(title) and field.HasFocus(), 'The real full report did not receive initial focus.')
        require(not field.IsEditable() and field.IsMultiLine() and field.GetValue() == expected,
                'The actual complete report differs from its declared body.')
        native_units = len(expected.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le', errors='surrogatepass')) // 2
        rich = native_units > 4096
        require(bool(field.GetWindowStyleFlag() & self.wx.TE_RICH2) is rich,
                'The actual report control differs from the declared native value-length boundary.')
        close = dialog.FindWindow(self.wx.ID_CANCEL)
        require(close.GetLabel().replace('&', '') == self.labels['close'], 'The native close button is not localized.')
        self.providers(phase, [self.target(field, title, value=expected, rich=rich), self.target(close, self.labels['close'])])
        self.report['full_bodies'].append(dict(case=self.case, title=title, text=field.GetValue(),
            sha256=sha256(field.GetValue().encode('utf-8')).hexdigest(), readonly=True, multiline=True,
            rich=rich, native_crlf_utf16_units=native_units))
        self.key(title, self.wx.WXK_ESCAPE)
        yield from self.wait(lambda: self.modal(title) is None and self.settled(), 'Read-only report did not close normally.')

    def combo_items(self, hwnd):
        # Microsoft CB_GETLBTEXT requires a preceding bounded CB_GETLBTEXTLEN.
        # No CB_SETCURSEL or provider mutation is used; keyboard changes selection.
        from ctypes import wintypes
        user = self.native.user
        user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.SendMessageW.restype = ctypes.c_ssize_t
        user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user.GetWindowLongW.restype = ctypes.c_long
        style = user.GetWindowLongW(hwnd, -16)
        require(not style & 0x30 or style & 0x200, 'Owner-drawn combo lacks string storage.')
        count = user.SendMessageW(hwnd, 0x0146, 0, 0)
        if count != 7:
            return None
        items = []
        for index in range(count):
            length = user.SendMessageW(hwnd, 0x0149, index, 0)
            require(0 <= length <= 1024, 'Native format caption exceeds the admitted bound.')
            value = ctypes.create_unicode_buffer(length + 1)
            copied = user.SendMessageW(hwnd, 0x0148, index, ctypes.addressof(value))
            require(0 <= copied <= length and len(value.value) == copied, 'Native format caption changed during read.')
            items.append(value.value)
        return tuple(items)

    def combo_state(self, dialog, combo):
        # Read-only Win32 COMBOBOXINFO and CB_GET* queries. In the extended UI
        # Down opens the list; default UI uses F4. Never change the UI mode.
        # https://learn.microsoft.com/windows/win32/controls/cb-getextendedui
        # https://learn.microsoft.com/windows/win32/api/winuser/ns-winuser-comboboxinfo
        from ctypes import wintypes
        class ComboBoxInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('rcItem', wintypes.RECT), ('rcButton', wintypes.RECT),
                ('stateButton', wintypes.DWORD), ('hwndCombo', wintypes.HWND),
                ('hwndItem', wintypes.HWND), ('hwndList', wintypes.HWND)]
        user = self.native.user
        user.GetComboBoxInfo.argtypes = [wintypes.HWND, ctypes.POINTER(ComboBoxInfo)]
        user.GetComboBoxInfo.restype = wintypes.BOOL
        user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.SendMessageW.restype = ctypes.c_ssize_t
        user.IsWindow.argtypes = [wintypes.HWND]
        user.IsWindow.restype = wintypes.BOOL
        user.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        user.IsChild.restype = wintypes.BOOL
        def pid(window):
            value = wintypes.DWORD()
            if window: user.GetWindowThreadProcessId(window, ctypes.byref(value))
            return value.value
        require(user.IsWindow(dialog) and user.IsWindow(combo) and user.IsChild(dialog, combo)
            and pid(dialog) == pid(combo) == os.getpid() and self.native.title(self.active_title) == dialog
            and self.native.text(dialog, class_name=True) == '#32770'
            and self.native.text(combo, class_name=True).casefold() == 'combobox',
            'The original owned file-type control no longer exists in its admitted dialog.')
        info = ComboBoxInfo(); info.cbSize = ctypes.sizeof(info)
        require(user.GetComboBoxInfo(combo, ctypes.byref(info)) and int(info.hwndCombo or 0) == combo,
                'The actual file-type combo identity is unavailable.')
        foreground, foreground_pid = self.native.owner()
        item, popup = int(info.hwndItem or 0), int(info.hwndList or 0)
        return dict(dialog_hwnd=dialog, foreground_hwnd=foreground, foreground_pid=foreground_pid,
            combo_hwnd=combo, combo_pid=pid(combo), combo_class=self.native.text(combo, class_name=True),
            combo_enabled=bool(user.IsWindowEnabled(combo)), item_hwnd=item, item_pid=pid(item),
            list_hwnd=popup, list_pid=pid(popup), list_class=self.native.text(popup, class_name=True),
            list_visible=bool(user.IsWindowVisible(popup)), focus_hwnd=self.native.focus(),
            dropped=bool(user.SendMessageW(combo, 0x0157, 0, 0)),
            extended_ui=bool(user.SendMessageW(combo, 0x0156, 0, 0)),
            selected_index=int(user.SendMessageW(combo, 0x0147, 0, 0)),
            current_label=self.native.text(combo), button_state=int(info.stateButton))

    def select_file_type(self, title, hwnd, index):
        candidates = [(row, self.combo_items(row['hwnd'])) for row in self.native.children(hwnd)
            if row['class_name'].casefold() == 'combobox' and row['visible'] and row['enabled']]
        matches = [(row, items) for row, items in candidates if items == self.labels['formats']]
        require(len(matches) == 1, 'Exactly one native file-type combo must expose all seven localized formats: ' + repr(candidates))
        row, items = matches[0]
        combo = row['hwnd']
        receipt = dict(case=self.case, hwnd=hwnd, combo_hwnd=combo, items=list(items), requested_index=index,
            status='FAIL', states=[], method='NATIVE_TAB_OPEN_HOME_DOWN_ENTER_WITH_READ_ONLY_CB_QUERY')
        self.report['format_selections'].append(receipt)
        self.active_file_type = (hwnd, combo)
        for _ in range(32):
            if self.native.focus() == combo:
                break
            before = self.native.focus()
            self.key(title, self.wx.WXK_TAB)
            yield from self.wait(lambda: self.native.focus() != before, 'File-picker Tab did not advance.', 3)
        require(self.native.focus() == combo, 'Native file-type combo was not reached by Tab.')
        def observed(phase, dropped, selected=None, label=None, keyboard_index=None):
            state = self.combo_state(hwnd, combo)
            receipt['last_state'] = state
            if file_type_state_matches(state, dialog=hwnd, combo=combo, pid=os.getpid(),
                                       dropped=dropped, index=selected, label=label):
                receipt['states'].append(dict(phase=phase, state=state, keyboard_index=keyboard_index))
                return state
            return None
        initial = yield from self.wait(lambda: observed('focused', False), 'Owned file-type combo did not settle.')
        receipt['open_key'] = self.wx.WXK_DOWN if initial['extended_ui'] else self.wx.WXK_F4
        def press(code, dropped):
            receipt['pending_key'] = code
            receipt['last_state'] = self.combo_state(hwnd, combo)
            self.save_progress()
            require(self.native.title(title) == hwnd and file_type_state_matches(receipt['last_state'],
                dialog=hwnd, combo=combo, pid=os.getpid(), dropped=dropped),
                'The original file-type control lost its owned keyboard focus.')
            self.key(title, code)
            return len(self.report['keyboard_events']) - 1
        event = press(receipt['open_key'], False)
        yield
        yield from self.wait(lambda: observed('opened', True, keyboard_index=event), 'Native file-type list did not open.')
        event = press(self.wx.WXK_HOME, True)
        yield
        yield from self.wait(lambda: observed('home', True, 0, keyboard_index=event), 'Native Home did not select Markdown.')
        for value in range(1, index + 1):
            event = press(self.wx.WXK_DOWN, True)
            yield
            yield from self.wait(lambda: observed('down_' + str(value), True, value, keyboard_index=event),
                                 'Native Down did not select the intended open-list item.')
        event = press(self.wx.WXK_RETURN, True)
        yield
        final = yield from self.wait(lambda: observed('committed', False, index, items[index], event),
                                    'The file-type list did not commit its exact selected format.')
        require(self.combo_items(combo) == items, 'The complete file-type inventory changed during native selection.')
        receipt.update(status='PASS', index=final['selected_index'], label=final['current_label'], exact_focus=True)
        receipt.pop('pending_key')

    def pick(self, title, path, *, format_index=None):
        self.active_title = title
        self.active_file_type = None
        hwnd = yield from self.wait(lambda: self.native.title(title), 'Actual native file picker did not open: ' + title)
        require(not self.native.user.IsWindowEnabled(self.frame.GetHandle()), 'Native file picker does not own its modal parent.')
        if path is None:
            self.key(title, self.wx.WXK_ESCAPE)
        else:
            if format_index is not None:
                yield from self.select_file_type(title, hwnd, format_index)
            self.key(title, ord('N'), self.wx.MOD_ALT)
            yield from self.wait(lambda: self.native.title(title) == hwnd
                and self.native.text(self.native.focus(), class_name=True).casefold() == 'edit', 'Native filename edit did not receive focus.')
            edit = self.native.focus()
            self.key(title, ord('A'), self.wx.MOD_CONTROL)
            yield
            self.type_text(title, str(path))
            yield from self.wait(lambda: self.native.title(title) == hwnd and self.native.focus() == edit
                and self.native.text(edit) == str(path), 'The exact native filename was not delivered.')
            self.report['file_picker_inputs'].append(dict(case=self.case, title=title, hwnd=hwnd,
                edit_hwnd=edit, observed_path=self.native.text(edit), exact_focus=True))
            self.key(title, self.wx.WXK_RETURN)
        yield from self.wait(lambda: self.native.title(title) != hwnd, 'The actual file picker did not close or advance.')
        self.active_file_type = None

    def replacement_snapshot(self):
        from ctypes import wintypes
        title = self.labels['replace']
        hwnd = self.native.title(title)
        if not hwnd:
            return None
        require(self.native.text(hwnd, class_name=True) == '#32770', 'Expected native Windows message dialog.')
        self.native.user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.native.user.GetWindow.restype = wintypes.HWND
        owner, chain = self.native.user.GetWindow(hwnd, 4), []
        while owner and owner not in chain and len(chain) < 32:
            chain.append(int(owner))
            if owner == self.frame.GetHandle():
                break
            owner = self.native.user.GetWindow(owner, 4)
        require(int(self.frame.GetHandle()) in chain, 'Replacement prompt belongs to another window.')
        children, focus = self.native.children(hwnd), self.native.focus()
        matches = [row for row in children if row['class_name'].casefold() == 'button'
            and row['visible'] is True and row['enabled'] is True and row['text'].replace('&', '') == self.labels['no']]
        if len(matches) != 1 or matches[0]['hwnd'] != focus or self.native.title(title) != hwnd:
            return None
        return dict(case=self.case, hwnd=hwnd, owner=int(self.frame.GetHandle()), owner_chain=chain,
            pid=os.getpid(), caption=title, window_class='#32770', button=matches[0],
            expected_button_name=self.labels['no'], native_children=children, focused_hwnd=focus)

    def decline_existing(self, path):
        receipt = yield from self.wait(self.replacement_snapshot, 'Unique owned native No button does not hold focus.')
        hwnd, title, button = receipt['hwnd'], receipt['caption'], receipt['button']
        # TaskDialog semantic IDNO is a return value; raw child HWND IDs may be zero.
        target = dict(control='native_no', hwnd=button['hwnd'], expected_name=self.labels['no'],
            expected_uia_role=50000, expected_msaa_role=43, expected_enabled=True, expected_focus=True)
        self.providers('native_no', [target])
        row = self.report['provider_stages'][-1]['rows'][0]
        require(row['uia']['focusable'] is True and row['msaa']['state'] & 0x100000, 'Native No is not keyboard focusable.')
        require(self.replacement_snapshot() == receipt, 'Native No ownership/focus changed during observation.')
        raw = path.read_bytes()
        receipt.update(keyboard_index=len(self.report['keyboard_events']), method='OWNED_FOCUSED_NATIVE_NO_ENTER',
            default_observation='MSAA_DEFAULT' if row['msaa']['state'] & 0x100 else 'NOT_EXPOSED', before=retained_bytes(raw))
        self.report['replacement_refusal'] = receipt
        self.key(title, self.wx.WXK_RETURN)
        yield from self.wait(lambda: self.native.title(title) != hwnd and self.settled(), 'Native default-No did not close the prompt.')
        require(path.read_bytes() == raw, 'Declining replacement changed the existing file.')
        require(self.report['confirmation_returns'] == [dict(case=self.case, returned=False, destination=str(path),
            thread=threading.main_thread().ident, parent_hwnd=int(self.frame.GetHandle()))],
            'The unchanged actual production confirmation did not return False.')
        receipt.update(closed=True, after=retained_bytes(path.read_bytes()))

    def status(self, value):
        yield from self.wait(lambda: self.settled() and self.frame.status.HasFocus()
            and self.frame.status.GetValue() == value, 'Exact localized result and focus did not settle: ' + value)
        self.providers('status', [self.target(self.frame.status, self.labels['status'], value=value)])

    def cleanup_file_picker(self, hwnd, title):
        """Dismiss only the failed owned popup, then keyboard-activate Cancel."""
        receipt = dict(method='OWNED_POPUP_ESCAPE_THEN_FOCUSED_CANCEL_SPACE', hwnd=hwnd,
            pid=os.getpid(), title=title, actions=[], closed=False, timeout_seconds=8)
        self.report['failure_cleanup'] = receipt
        self.cleanup_running, self.done = True, False
        until, pending, tabs = monotonic() + 8, None, 0
        def finish():
            self.cleanup_running, self.done = False, True
            self.save_progress()
        def advance():
            nonlocal pending, tabs
            try:
                if not self.native.user.IsWindowVisible(hwnd):
                    receipt['closed'] = True
                    finish()
                    return
                require(monotonic() < until, 'Owned file-picker failure cleanup exceeded eight seconds.')
                owner, pid = self.native.owner()
                require(owner == hwnd and pid == os.getpid() and self.native.text(hwnd) == title
                    and self.native.text(hwnd, class_name=True) == '#32770',
                    'Failure cleanup refuses input outside its original owned file picker.')
                focus = self.native.focus()
                combo = getattr(self, 'active_file_type', None)
                state = self.combo_state(*combo) if combo and combo[0] == hwnd else None
                receipt.update(focus_hwnd=focus, last_combo_state=state)
                if pending is not None:
                    kind, before = pending
                    complete = ((kind == 'escape' and state is not None and not state['dropped'])
                        or (kind == 'tab' and focus != before))
                    if not complete:
                        self.timers.append(self.wx.CallLater(30, advance))
                        return
                    pending = None
                cancel = [row for row in self.native.children(hwnd) if row['class_name'].casefold() == 'button'
                    and row['control_id'] == 2 and row['visible'] and row['enabled']]
                require(len(cancel) == 1, 'The original native file-picker Cancel button is unavailable.')
                receipt['cancel_button'] = cancel[0]
                if state is not None and state['dropped']:
                    require(file_type_state_matches(state, dialog=hwnd, combo=combo[1], pid=os.getpid(), dropped=True),
                            'Failure cleanup refuses an unowned open file-type list.')
                    code, kind = self.wx.WXK_ESCAPE, 'escape'
                elif focus == cancel[0]['hwnd']:
                    code, kind = self.wx.WXK_SPACE, 'space'
                else:
                    require(tabs < 32, 'Native Cancel is unreachable within the owned file picker.')
                    tabs += 1
                    code, kind = self.wx.WXK_TAB, 'tab'
                require(self.native.title(title) == hwnd, 'The original file picker lost ownership before cleanup input.')
                if kind == 'space':
                    require(self.native.focus() == cancel[0]['hwnd']
                        and self.native.user.GetDlgCtrlID(cancel[0]['hwnd']) == 2
                        and self.native.user.IsWindowEnabled(cancel[0]['hwnd']),
                        'The actual native Cancel button lost focus before Space.')
                self.key(title, code)
                receipt['actions'].append(dict(key=code, focus_before=focus, hwnd=hwnd,
                    keyboard_index=len(self.report['keyboard_events']) - 1))
                pending = kind, focus
                self.save_progress()
                self.timers.append(self.wx.CallLater(30, advance))
            except BaseException:
                receipt.update(error=traceback.format_exc(), owned_probe_aborted=True)
                finish()
                # This is failure-only termination of this owned probe process,
                # preserving its first error rather than hanging in ShowModal.
                path = Path(self.report['report_path'])
                path.write_text(json.dumps(self.report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
                print(json.dumps(self.report, ensure_ascii=True), flush=True)
                os._exit(125)
        self.save_progress()
        self.timers.append(self.wx.CallLater(30, advance))

    def fail(self, reason):
        if self.done or getattr(self, 'cleanup_running', False):
            return
        self.errors.append(reason)
        self.report.setdefault('primary_error', reason)
        self.report.update(error='\n'.join(self.errors), last_case=self.case)
        hwnd, pid = 0, 0
        try:
            hwnd, pid = self.native.owner()
            self.report['failure_foreground'] = dict(hwnd=hwnd, pid=pid, title=self.native.text(hwnd),
                focused_hwnd=self.native.focus(), window_class=self.native.text(hwnd, class_name=True),
                children=self.native.children(hwnd) if pid == os.getpid() else [])
            combo = getattr(self, 'active_file_type', None)
            if combo and combo[0] == hwnd and pid == os.getpid():
                self.report['failure_file_type_state'] = self.combo_state(*combo)
        except BaseException:
            self.report['failure_foreground_error'] = traceback.format_exc()
        self.done = True
        self.save_progress()
        replacement = self.replacement_snapshot()
        if replacement is not None:
            self.report['failure_cleanup'] = dict(method='OWNED_FOCUSED_NATIVE_NO_ENTER', snapshot=replacement)
            self.key(replacement['caption'], self.wx.WXK_RETURN)
        elif (self.active_title in (self.labels['import_title'], self.labels['export_title'])
                and self.native.title(self.active_title) == hwnd and pid == os.getpid()
                and self.native.text(hwnd, class_name=True) == '#32770'):
            self.cleanup_file_picker(hwnd, self.active_title)
            return
        for window in list(self.wx.GetTopLevelWindows()):
            if isinstance(window, self.wx.Dialog) and not isinstance(window, (self.wx.FileDialog, self.wx.MessageDialog)) and window.IsModal():
                window.EndModal(self.wx.ID_CANCEL)
        if self.active_title != self.labels['replace'] and self.native.title(self.active_title):
            self.simulator.Char(self.wx.WXK_ESCAPE)

    def run(self):
        from carr_library.application import LibraryApp
        from carr_library.__main__ import self_test
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.extract.document_formats import supported_formats_text
        from carr_library.ui.pdfium_credits import pdfium_credits
        from carr_library.ui.desktop_dialog_labels import desktop_dialog_translator
        from carr_library.ui.import_center import row_details
        from carr_library.ui.export_destination import _confirm_replace

        report, wx, labels = self.report, self.wx, self.labels
        with TemporaryDirectory(prefix='res02-basic-native-') as temporary:
            private = Path(temporary).resolve(strict=True)
            originals = {
                'original.txt': (QUOTE + '\nSecond retained source line.\n').encode('utf-8'),
                'import.txt': b'\xef\xbb\xbf' + 'Native TXT {source} & Україна.\r\n'.encode('utf-8'),
                'import.md': '# Literal Markdown {source}\n\n**Quoted notation** & Україна.\n'.encode('utf-8'),
            }
            for name, raw in originals.items():
                (private / name).write_bytes(raw)
            report['originals'] = {name: retained_bytes(raw) for name, raw in originals.items()}
            library = LibraryApp(private / 'library')
            workspace = library.create_workspace('Native library {literal} & Україна')
            topic = library.create_topic(workspace, 'Native topic {literal} & Україна')
            imported = library.import_file(workspace, private / 'original.txt', title='Original {book} & Київ', authors=('Exact author',))
            require(imported['state'] == 'complete', 'The retained source fixture did not import.')
            hit, = library.search(workspace, QUOTE)
            require(hit.verified and hit.quote == QUOTE, 'The exact quotation fixture was not verified.')
            library.save_hit(workspace, topic, hit.ref, hit.revision, NOTE)
            evidence = library.evidence(workspace, topic)
            anchor = evidence[0].anchor
            report['saved_quotation'] = dict(quote=anchor.quote, start=anchor.start, end=anchor.end, raw_sha256=anchor.raw_sha256)
            report['saved_note'] = NOTE
            report['retained_draft'] = DRAFT
            worker_codes = {LibraryApp.add_text.__code__: 'add_text', LibraryApp.import_files.__code__: 'import_files',
                            LibraryApp.export_topic.__code__: 'export_topic', self_test.__code__: 'self_test'}
            def profile(frame, event, result):
                name = worker_codes.get(frame.f_code)
                if name is None or event not in ('call', 'return'):
                    return
                if name != 'self_test' and frame.f_locals.get('self') is not library:
                    return
                row = dict(case=self.case, name=name, event=event, thread=threading.get_ident(),
                    main_thread=threading.main_thread().ident)
                if event == 'return':
                    row['result'] = retained_bytes(result.encode('utf-8')) if isinstance(result, str) else result
                report['worker_events'].append(row)
            previous_profile = threading.getprofile()
            threading.setprofile(profile)
            frame = self.frame = DesktopFrame(library, ui_language=report['language'])
            report['desktop_hwnd'] = int(frame.GetHandle())
            self.app.SetTopWindow(frame)
            frame.SetSize((1200, 1000))
            frame.Show()
            frame.Raise()
            frame._open_workspace(workspace, topic)
            panel, note, origin_book = frame.book.GetPage(1), frame.evidence.note, frame.book
            output = private / 'outputs'
            output.mkdir()
            existing = output / 'existing.md'
            existing.write_bytes(b'Existing export remains literal.\r\n')
            expected_outputs = {'existing.md': existing.read_bytes()}
            prior_book_count = 1
            previous_main_profile = sys.getprofile()
            def main_profile(call_frame, event, result):
                if call_frame.f_code is _confirm_replace.__code__ and event == 'return':
                    parent = call_frame.f_locals.get('parent')
                    report['confirmation_returns'].append(dict(case=self.case, returned=result,
                        destination=str(call_frame.f_locals.get('destination')), thread=threading.get_ident(),
                        parent_hwnd=int(parent.GetHandle()) if parent is frame else None))
                if previous_main_profile is not None:
                    previous_main_profile(call_frame, event, result)

            def invoke(route):
                try:
                    binding = frame.keyboard_commands.bindings[COMMANDS[route]]
                    require(binding.item.IsEnabled(), 'Declared actual menu command is disabled.')
                    report['menu_events'].append(dict(case=self.case, command=COMMANDS[route], native_id=binding.item.GetId()))
                    event = wx.CommandEvent(wx.EVT_MENU.typeId, binding.item.GetId())
                    event.SetEventObject(frame)
                    require(frame.GetEventHandler().ProcessEvent(event), 'Real bound menu command was not handled.')
                except BaseException:
                    self.fail(traceback.format_exc())

            def begin(case, route):
                self.case = case
                report['last_case'] = case
                require(self.settled(), 'A prior actual worker is still running.')
                self.save_progress()
                wx.CallAfter(invoke, route)

            def finish(case, *, books):
                require(library.assets.resolve(imported['asset']).read_bytes() == originals['original.txt']
                    and all((private / name).read_bytes() == raw for name, raw in originals.items()), 'Original bytes changed.')
                require(library.evidence(workspace, topic) == evidence and frame.active == (workspace, topic)
                    and frame.book is origin_book and frame.evidence.note is note and note.GetValue() == DRAFT and frame._dirty(),
                    'Scope, saved quotation/note or actual unsaved draft changed.')
                require({p.name: p.read_bytes() for p in output.iterdir()} == expected_outputs, 'Unexpected export publication or changed file.')
                require(len(panel.book_ids) == books, 'Actual catalog count differs from accepted additions.')
                report['cases'].append(dict(id=case, status='PASS', book_count=books,
                    original_sha256={name: sha256((private/name).read_bytes()).hexdigest() for name in originals},
                    saved_evidence_unchanged=True, draft_sha256=sha256(note.GetValue().encode('utf-8')).hexdigest(),
                    exports={name: sha256(raw).hexdigest() for name, raw in expected_outputs.items()}))
                self.save_progress()

            def returns(case, name):
                return [r for r in report['worker_events'] if r['case'] == case and r['name'] == name and r['event'] == 'return']

            def scenario():
                yield from self.wait(lambda: self.settled() and self.native.owner() == (int(frame.GetHandle()), os.getpid())
                    and frame.IsShownOnScreen() and frame.evidence.displayed is not None
                    and panel.ready and len(panel.book_ids) == prior_book_count
                    and imported['edition'] in panel.book_ids
                    and note.GetValue() == frame.evidence.displayed.note == NOTE, 'Initial real evidence load did not settle.')
                # This is the one declared fixture edit, before all accepted UI cases.
                note.SetValue(DRAFT)
                frame.book.SetSelection(1)
                yield
                panel.books.SetSelection(panel.book_ids.index(imported['edition']))
                panel.books.SetFocus()
                yield from self.wait(lambda: self.settled() and panel.books.HasFocus() and frame._dirty(), 'Initial fixture focus/draft did not settle.')
                report['initial_anchor'] = dict(source='one synthetic fixture edit and initial catalog focus',
                    dirty=True, focus_hwnd=int(panel.books.GetHandle()), book_count=prior_book_count)
                keyboard_body = frame.keyboard_commands.help_text()
                formats_body = supported_formats_text(report['language'], reader_shortcut=frame.keyboard_commands.shortcut('reading.open'))
                credit_title, credit_body = pdfium_credits(report['language'])
                require(credit_title == labels['credits'] and len(keyboard_body) > 500 and len(formats_body) > 500,
                        'Expected complete Help bodies are absent.')
                bodies = {'keyboard': (labels['keyboard'], keyboard_body),
                    'installation': (labels['installation'], '\n'.join(labels['checks']) + '\n\n' + labels['all_passed']),
                    'formats': (formats_body.split('\n',1)[0], formats_body), 'credits': (credit_title, credit_body)}
                for route, (title, body) in bodies.items():
                    case = 'help_' + route
                    begin(case, route)
                    yield from self.read_report(title, body)
                    if route == 'installation':
                        rows = returns(case, 'self_test')
                        require(len(rows) == 1 and rows[0]['thread'] != rows[0]['main_thread']
                            and rows[0]['result']['status'] == 'PASS' and tuple(rows[0]['result']['checks']) == LABELS['en']['checks'],
                            'The actual background self_test did not complete all nine original checks.')
                    finish(case, books=prior_book_count)

                for case in ('add_title_cancel', 'add_body_cancel', 'add_save'):
                    begin(case, 'add')
                    yield from self.text_entry(labels['add'], labels['title'], None if case == 'add_title_cancel' else TITLE,
                                               cancel=case == 'add_title_cancel')
                    if case != 'add_title_cancel':
                        yield from self.text_entry(labels['body'], labels['body_prompt'], BODY if case == 'add_save' else None,
                                                   multiline=True, cancel=case == 'add_body_cancel')
                    yield from self.wait(self.settled, 'Actual original-text workflow did not settle.')
                    rows = returns(case, 'add_text')
                    if case == 'add_save':
                        require(len(rows) == 1 and rows[0]['result']['state'] == 'complete', 'Actual original-text worker did not return a committed source.')
                        added = rows[0]['result']
                        raw = library.assets.resolve(added['asset']).read_bytes()
                        require(raw == BODY.encode('utf-8') and library.edition_metadata(workspace, added['edition']).title == TITLE,
                                'Native original-text addition changed literal title or source text.')
                        report['added_source'] = dict(title=TITLE, source=retained_bytes(raw), edition=added['edition'])
                    else:
                        require(not rows, 'A cancelled original-text route started a source worker.')
                    finish(case, books=prior_book_count + (case == 'add_save'))

                for number, case in enumerate(('import_cancel', 'import_txt', 'import_markdown')):
                    begin(case, 'import')
                    name = 'import.txt' if case == 'import_txt' else 'import.md'
                    yield from self.pick(labels['import_title'], None if case == 'import_cancel' else private/name)
                    if case != 'import_cancel':
                        yield from self.wait(lambda: returns(case, 'import_files'), 'Actual import worker did not finish.')
                        row, = returns(case, 'import_files')[0]['result']
                        require(row['state'] == 'complete', 'The real source import did not complete.')
                        asset = library.edition_metadata(workspace, row['edition']).asset
                        require(library.assets.resolve(asset).read_bytes() == originals[name],
                                'Actual native import changed its retained original or failed.')
                        report['imports'].append(dict(case=case, result=row, asset=asset,
                            source=retained_bytes(library.assets.resolve(asset).read_bytes())))
                        if case == 'import_markdown':
                            require('markdown_markup_preserved' in row['warnings'], 'Actual Markdown import did not retain its fidelity warning.')
                            expected = row_details(dict(file=row['file'], state=row['state'], message=row.get('message',''), result=row),
                                                   tr=desktop_dialog_translator(frame))
                            require(labels['warning'] in expected and row['file'] == name and name in expected,
                                    'Localized Markdown warning or the literal original filename is missing.')
                            yield from self.read_report(labels['import_details'], expected, phase='import_warning')
                        yield from self.status(labels['imported'])
                    else:
                        yield from self.wait(self.settled, 'Import cancellation did not return.')
                        require(not returns(case, 'import_files'), 'Cancelled import started a worker.')
                    finish(case, books=prior_book_count + 1 + number)

                for case, filename, index in (
                    ('export_cancel', None, None), ('export_markdown', 'topic.md', 0), ('export_ris', 'topic.ris', 2),
                    ('export_existing_no', 'existing.md', 0), ('export_private_refused', 'private.md', 0),
                    ('export_extension_refused', 'wrong.txt', 6)):
                    begin(case, 'export')
                    target = (library.root / filename if case == 'export_private_refused' else output / filename) if filename else None
                    yield from self.pick(labels['export_title'], target, format_index=index)
                    if case == 'export_existing_no':
                        yield from self.decline_existing(target)
                    elif case == 'export_private_refused':
                        yield from self.status(labels['private_error'])
                        require(not target.exists(), 'Private-library refusal created an export.')
                    elif case == 'export_extension_refused':
                        yield from self.status(labels['extension_error'])
                        require(not target.exists(), 'Wrong-extension refusal created an export.')
                    elif case in ('export_markdown', 'export_ris'):
                        yield from self.status(labels['export_saved' if case == 'export_markdown' else 'ris_saved'])
                        raw = target.read_bytes()
                        rows = returns(case, 'export_topic')
                        require(len(rows) == 1 and rows[0]['result'] == retained_bytes(raw), 'Published bytes differ from the actual background export result.')
                        text = raw.decode('utf-8')
                        if case == 'export_markdown':
                            require(QUOTE in text and NOTE in text and DRAFT not in text and 'Original {book} & Київ' in text,
                                    'Markdown export lost the exact historical quotation or separate saved note.')
                        else:
                            require(text.startswith('TY  - ') and '\nER  -' in text and 'Original {book} & Київ' in text
                                and QUOTE not in text and NOTE not in text and DRAFT not in text,
                                'RIS export is not bibliography-only or lacks its original literal title.')
                        expected_outputs[filename] = raw
                        report['exports'][filename] = retained_bytes(raw)
                    else:
                        yield from self.wait(self.settled, 'Export cancellation did not return.')
                    if case not in ('export_markdown', 'export_ris'):
                        require(not returns(case, 'export_topic'), 'A cancelled/refused native export rendered content.')
                    finish(case, books=prior_book_count + 3)
                require(tuple(row['id'] for row in report['cases']) == CASES, 'Not every declared native case completed.')
                require({row['command'] for row in report['menu_events']} == set(COMMANDS.values()), 'A declared actual command did not run.')
                complete = [row for row in report['worker_events'] if row['event'] == 'return']
                require(len(complete) == 6 and all(row['thread'] != row['main_thread'] for row in complete),
                        'Exactly six real background self-test/add/import/export operations are required.')
                report['existing_export'] = retained_bytes(existing.read_bytes())

            procedure = scenario()
            def drive():
                if self.done:
                    return
                try:
                    require(monotonic() < self.deadline, 'Native basic workflow exceeded its deadline.')
                    next(procedure)
                except StopIteration:
                    self.done = True
                    return
                except BaseException:
                    self.fail(traceback.format_exc())
                    return
                self.timers.append(wx.CallLater(30, drive))
            try:
                sys.setprofile(main_profile)
                wx.CallAfter(drive)
                while not self.done:
                    self.app.Yield()
                    wx.MilliSleep(15)
                require(not self.errors, '\n'.join(self.errors))
            finally:
                self.done = True
                for timer in self.timers:
                    timer.Stop()
                frame._closing = True
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                threading.setprofile(previous_profile)
                sys.setprofile(previous_main_profile)
                for window in list(wx.GetTopLevelWindows()):
                    if isinstance(window, wx.Dialog) and not isinstance(window, wx.FileDialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                frame.Destroy()
                self.app.Yield()
                del self.activation
            report['owned_library_root'] = str(private)
        report['owned_library_removed'] = not private.exists()


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en','uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', language=args.language, source_commit=args.source_commit,
        report_path=str(args.report.resolve()), cases=[], keyboard_events=[], menu_events=[], provider_stages=[],
        text_inputs=[], file_picker_inputs=[], format_selections=[], full_bodies=[], worker_events=[], imports=[], exports={}, confirmation_returns=[], msaa_value_limits=[],
        nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_language_acceptance='NOT_RUN',
        application_build='NOT_RUN', application_install='NOT_RUN', application_installed=False)
    finished = threading.Event()
    def watchdog():
        if not finished.wait(args.timeout + 45):
            report.update(status='FAIL', watchdog_error='Native basic workflow exceeded its watchdog.')
            report.setdefault('error', report['watchdog_error'])
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)
    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode, 'Use Windows Python -I -B.')
        require(not list(importlib.metadata.distributions(name='universal-research-library')), 'The application must remain uninstalled.')
        require(0 < args.timeout <= 300, 'Timeout must be within 1..300 seconds.')
        threading.Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT/'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT/'src', args.source_commit)
        script = Path(__file__).resolve(strict=True)
        require(_blob(script.read_bytes()) == context['inventory'].get(script.relative_to(context['repository']).as_posix()),
                'The native helper differs from its admitted committed bytes.')
        sys.path[:0] = [str(ROOT/'src'), str(ROOT)]
        report['helper_sha256'] = {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in (
            'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py',
            'tests/ui/native_application_recovery_smoke.py', 'scripts/windows_incremental_backup_smoke.py')}
        Probe(report, args.timeout).run()
        require(source_checkout(context['source'], args.source_commit)['tree'] == context['tree'], 'Source tree changed during native execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [n for n in sys.modules if n == 'carr_library' or n.startswith('carr_library.')])
        report['probe_sha256'] = sha256(script.read_bytes()).hexdigest()
        report['status'] = 'PASS'
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    finally:
        finished.set()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--provider-client':
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode, 'Use an isolated Windows provider client.')
        with Path(sys.argv[2]).open('rb') as stream:
            raw_targets = stream.read(1048577)
        require(len(raw_targets) <= 1048576 and sha256(raw_targets).hexdigest() == sys.argv[3],
                'The bounded private provider request differs from its admitted bytes.')
        client = load_helper('basic_actual_provider_client', ROOT/'tests/ui/probe_catalog_quality_providers.py')
        client.MAX_VALUE_UNITS = 65536
        client.client(json.loads(raw_targets))
    else:
        raise SystemExit(main())
