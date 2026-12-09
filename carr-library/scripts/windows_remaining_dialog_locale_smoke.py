"""Source-only native EN/UK qualification of four existing dialog groups.

Real DesktopFrame menu bindings, native dialogs, foreground injected keys,
cross-process UIA/MSAA providers, production workers and disposable stores.
Only authored PDF/book material and own-key signed test authority are used.
Source approvals below are synthetic control tests, never independent human
review. The configured renewal transport and protected anchor are explicit
synthetic fixtures; no production authority or network is represented.
Book Stop/close uses the actual view worker lifecycle with a declared held
fixture operation. No live speech, engine qualification, NVDA, physical keys,
human listening, application build or application installation is claimed.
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
CASES = {
    'source': ('source_cancel', 'source_confirmation', 'source_record', 'source_revoke_cancel',
               'source_revoke', 'source_revoked'),
    'trust': ('trust_private', 'trust_import_cancel', 'trust_review_cancel', 'trust_import',
              'trust_refresh', 'trust_renew', 'trust_renew_cancel', 'trust_repository_cancel',
              'trust_update_cancel', 'trust_update_download'),
    'book': ('book_open', 'book_review', 'book_prepare', 'book_saved_cancel', 'book_reopen',
             'book_measured_cancel', 'book_stop', 'book_close'),
    'portable': ('portable_open', 'portable_folder_cancel', 'portable_refresh', 'portable_invalid',
                 'portable_publish_cancel', 'portable_publish', 'portable_verify',
                 'portable_revoke_preview', 'portable_restore_cancel', 'portable_restore'),
}
COMMANDS = {
    'source': {'source.review': 4, 'source.revoke': 2},
    'trust': {'delivery.trust_status': 10},
    'book': {'audio.book-batch': 1},
    'portable': {'library.portable_snapshots': 1},
}
PROVIDER_COUNTS = {
    'source': (4, 6, 5, 1, 1, 5),
    'trust': (1, 1, 3, 3, 1, 1, 1, 1, 2, 2),
    'book': (44, 1, 1, 1, 1, 1, 1, 2),
    'portable': (5, 2, 2, 1, 2, 2, 3, 2, 2, 2),
}
HELPERS = (
    'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py',
    'tests/ui/probe_portable_sync_native.py', 'tests/ui/native_application_recovery_smoke.py',
    'tests/security/conftest.py',
)
SOURCE_LABELS = {
    'en': ('Independent PDF text review', 'Independent review instructions', 'Full extracted PDF page text',
           "Independent reviewer's name or reference", 'Source review status',
           'Independent comparison completed; the full extracted text is exact',
           '&Record independent text review', 'Revoke selected PDF page review'),
    'uk': ('Незалежна перевірка тексту PDF', 'Вказівки щодо незалежної перевірки', 'Повний вилучений текст сторінки PDF',
           'Ім’я або посилання на незалежного рецензента', 'Стан перевірки джерела',
           'Незалежне порівняння завершено; весь вилучений текст точний',
           'Записати незалежну перевірку тексту (&R)', 'Відкликати перевірку вибраної сторінки PDF'),
}
TRUST_LABELS = {
    'en': ('License and signed updates', 'License and update status', 'Refresh license status',
           'Import signed permission file', 'Check renewal now', 'Check offline update repository',
           'Choose the signed permission file', 'Review signed permission', 'Signed permission and owner terms',
           'I reviewed the permission and terms above', 'Import this signed permission',
           'Choose the signed offline repository folder', 'Review signed update', 'Verified update details',
           'Download verified package'),
    'uk': ('Ліцензія та підписані оновлення', 'Стан ліцензії та оновлень', 'Оновити стан ліцензії',
           'Імпортувати файл підписаного дозволу', 'Перевірити поновлення зараз', 'Перевірити офлайн-сховище оновлень',
           'Виберіть файл підписаного дозволу', 'Перегляд підписаного дозволу', 'Підписаний дозвіл та умови власника',
           'Я переглянув дозвіл та умови вище', 'Імпортувати цей підписаний дозвіл',
           'Виберіть папку підписаного офлайн-сховища', 'Перегляд підписаного оновлення', 'Відомості про перевірене оновлення',
           'Завантажити перевірений пакет'),
}
BOOK_FIELDS = {
    'en': ('Batch title', 'Reviewed books in execution order', 'Explicit local voice for the next review',
           'Language for the next review', 'Speech rate from -10 to 10', 'Speech pitch from -10 to 10',
           'Speech volume from 0 to 1', 'Stereo position from -1 left to 1 right', 'Split mode for the next review',
           'Characters per part when using characters mode', 'Isolated regular expression when using regex mode',
           'Ignore case for regex', 'Part filename template', 'Output format for the next review',
           'Sample rate for the next review', 'First source position; blank means first',
           'Last source position; blank means last', 'Completed part number for measured splitting',
           'Maximum measured part duration in milliseconds', 'Measured PCM part filename template',
           'Explicit measured publication ZIP path', 'Exact review, progress and retained result'),
    'uk': ('Назва добірки', 'Переглянуті книги в порядку виконання', 'Явно вибраний локальний голос для наступного перегляду',
           'Мова для наступного перегляду', 'Темп мовлення від -10 до 10', 'Висота голосу від -10 до 10',
           'Гучність мовлення від 0 до 1', 'Стереопозиція від -1 ліворуч до 1 праворуч', 'Режим поділу для наступного перегляду',
           'Символів у частині для поділу за символами', 'Ізольований регулярний вираз для режиму regex',
           'Ігнорувати регістр для регулярного виразу', 'Шаблон назви файлу частини', 'Формат результату для наступного перегляду',
           'Частота дискретизації для наступного перегляду', 'Перша позиція джерела; порожнє поле означає початок',
           'Остання позиція джерела; порожнє поле означає кінець', 'Номер завершеної частини для виміряного поділу',
           'Максимальна виміряна тривалість частини в мілісекундах', 'Шаблон назви файлу виміряної частини PCM',
           'Явний шлях ZIP виміряної публікації', 'Точний перегляд, перебіг і збережений результат'),
}
BOOK_BUTTONS = {
    'en': ('Refresh local voices', 'Add selected library book', 'Replace selected review', 'Move up', 'Move down',
           'Remove reviewed book', 'Choose output for selected book', 'Choose output for all books',
           'Preview exact batch', 'Prepare managed parts', 'Run or resume', 'Pause', 'Cancel invocation',
           'Choose new measured ZIP', 'Preview measured PCM parts', 'Publish reviewed measured parts',
           'Verify measured publication', 'Open saved batch', 'New batch', 'Open selected part in Audio Studio', 'Help', 'Close'),
    'uk': ('Оновити локальні голоси', 'Додати вибрану книгу бібліотеки', 'Замінити вибраний перегляд', 'Перемістити вгору',
           'Перемістити вниз', 'Вилучити переглянуту книгу', 'Вибрати місце виведення для вибраної книги',
           'Вибрати місце виведення для всіх книг', 'Переглянути точну добірку', 'Підготувати керовані частини',
           'Запустити або продовжити', 'Пауза', 'Скасувати запуск', 'Вибрати новий виміряний ZIP',
           'Переглянути виміряні частини PCM', 'Опублікувати переглянуті виміряні частини', 'Перевірити виміряну публікацію',
           'Відкрити збережену добірку', 'Нова добірка', 'Відкрити вибрану частину в аудіостудії', 'Довідка', 'Закрити'),
}
PORTABLE_LABELS = {
    'en': ('Portable library snapshots', 'Complete data-folder backup scope',
           'Verified snapshot preview and transfer receipt', 'Portable snapshot operation status',
           'Snapshot folder (local portable history)', 'Choose snapshot folder…', 'Cancel operation', 'Close',
           'Choose a local snapshot folder', 'Publish all saved libraries in this data folder?', 'Snapshot password',
           'Restore the verified snapshot into a new folder?', 'Restore to new folder…'),
    'uk': ('Переносні знімки бібліотеки', 'Повний обсяг резервної копії папки даних',
           'Перевірений перегляд знімка та квитанція перенесення', 'Стан операції перенесення знімка',
           'Папка знімків (локальна історія перенесення)', 'Вибрати папку знімків…', 'Скасувати операцію', 'Закрити',
           'Виберіть локальну папку знімків', 'Опублікувати всі збережені бібліотеки в цій папці даних?', 'Пароль знімка',
           'Відновити перевірений знімок у нову папку?', 'Відновити в нову папку…'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_helper(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Probe:
    def __init__(self, report, timeout, root):
        import wx
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame
        self.wx, self.report, self.root = wx, report, root
        self.language, self.group = report['language'], report['group']
        self.deadline, self.errors, self.timers = monotonic() + timeout, [], []
        self.done, self.case, self.release = False, 'initialization', Event()
        outer = self
        class App(wx.App):
            def OnExceptionInMainLoop(self):
                outer.errors.append(traceback.format_exc())
                outer.release.set()
                return False
        self.app = App(False)
        self.loop = wx.GUIEventLoop()
        self.activation = wx.EventLoopActivator(self.loop)
        self.simulator = wx.UIActionSimulator()
        self.observer = load_helper(ROOT / HELPERS[0], 'remaining_dialog_provider')
        self.confirm_helper = load_helper(ROOT / HELPERS[2], 'remaining_dialog_confirmation')
        self.folder_helper = load_helper(ROOT / HELPERS[3], 'remaining_dialog_folder')
        self.native = self.folder_helper.Foreground()
        self.library = LibraryApp(root / 'library')
        self.workspace = self.library.create_workspace('Synthetic {workspace} & Україна')
        self.frame = DesktopFrame(self.library, ui_language=self.language)
        self.app.SetTopWindow(self.frame)
        self.frame.Show()
        self.frame.Raise()
        self.frame._open_workspace(self.workspace)
        self.originals = {}
        self.disposers = []
        self.report.update(wx=wx.version(), native_keyboard='EXECUTED', menu_dispatch='REAL_BOUND_WX_MENU_EVENTS',
            file_picker_system_chrome='host OS language; application-owned captions localized',
            helper_sha256={path: sha256((ROOT / path).read_bytes()).hexdigest() for path in HELPERS})

    def check(self, message, condition):
        require(condition, message)
        self.report['checks'].append(dict(case=self.case, check=message))

    def wait(self, predicate, message, seconds=20):
        until = min(self.deadline, monotonic() + seconds)
        while monotonic() < until:
            yield
            require(not self.errors, '\n'.join(self.errors))
            value = predicate()
            if value:
                return value
        raise TimeoutError(message)

    def owned(self, window=None):
        handle, pid = self.native.owner()
        expected = window if isinstance(window, int) else int(window.GetHandle()) if window is not None else None
        return bool(handle and pid == os.getpid() and (expected is None or handle == expected))

    def key(self, window, code, modifiers=0):
        require(self.owned(window), 'Native input requires the exact owned foreground window.')
        require(self.simulator.Char(code, modifiers), 'Windows refused the injected native key.')
        self.report['keyboard_events'].append(dict(case=self.case, key=code, modifiers=modifiers, hwnd=self.native.owner()[0]))

    def type_text(self, text):
        require(self.owned() and text.isascii(), 'Native text input requires an owned window and ASCII fixture.')
        require(self.simulator.Text(text.encode('ascii')), 'Windows refused native text input.')
        self.report['keyboard_events'].append(dict(case=self.case, text=text, hwnd=self.native.owner()[0]))

    def focus(self, window, control):
        control.SetFocus()
        yield from self.wait(lambda: control.HasFocus() and self.owned(window), 'The native target did not receive owned focus.')

    def click(self, window, button):
        self.check('native action is enabled', button.IsEnabled())
        yield from self.focus(window, button)
        self.key(window, self.wx.WXK_SPACE)
        yield

    def children(self, window):
        rows = []
        for child in window.GetChildren():
            rows.append(child)
            rows.extend(self.children(child))
        return rows

    def modal(self, title):
        return next((window for window in self.wx.GetTopLevelWindows()
            if isinstance(window, self.wx.Dialog) and not window.IsBeingDeleted()
            and window.IsShown() and window.IsModal() and window.GetTitle() == title), None)

    def settled(self):
        return self.frame.IsEnabled() and not self.frame.working and not self.frame.busy

    def invoke(self, command):
        binding = self.frame.keyboard_commands.bindings[command]
        require(binding.item.IsEnabled(), 'The real registered command is unavailable.')
        self.report['menu_events'].append(dict(case=self.case, command=command, native_id=binding.item.GetId()))
        event = self.wx.CommandEvent(self.wx.EVT_MENU.typeId, binding.item.GetId())
        event.SetEventObject(self.frame)
        require(self.frame.GetEventHandler().ProcessEvent(event), 'The real menu command was not handled.')

    def begin(self, case, command=None):
        self.case = case
        if command:
            self.wx.CallAfter(self.invoke, command)

    def finish(self, **values):
        originals = {path.relative_to(self.root).as_posix(): dict(before=digest,
            after=sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
            for path, digest in self.originals.items()}
        self.check('all original fixture files remain byte-identical',
            all(row['before'] == row['after'] for row in originals.values()))
        self.report['cases'].append(dict(id=self.case, status='PASS', original_sha256=originals, **values))

    def field(self, key, control, name, value=None, *, focused=False, enabled=True, readonly=True, role='text'):
        roles = {'text': (50004, 42), 'button': (50000, 43), 'check': (50002, 44), 'choice': (50003, 46), 'list': (50008, 33)}
        target = dict(control=key, hwnd=int(control.GetHandle()), expected_name=name,
            expected_uia_role=roles[role][0], expected_msaa_role=roles[role][1],
            expected_focus=focused, expected_enabled=enabled)
        if role == 'text':
            # Native EDIT retains its focusability capability when disabled;
            # enabled state and actual keyboard focus are separate properties.
            target.update(expected_value=value, expected_readonly=readonly,
                expected_focusable=True, value_pattern='multiline')
        return target

    def providers(self, targets):
        stage = dict(case=self.case, status='FAIL', targets=targets, rows=[])
        self.report['provider_stages'].append(stage)
        stage['rows'] = self.observer.observe(self.app, targets, min(30, max(1, self.deadline - monotonic())))
        for target, row in zip(targets, stage['rows'], strict=True):
            require(row['control'] == target['control'] and row['hwnd'] == target['hwnd'], 'Observed provider target changed.')
            for layer in ('uia', 'msaa'):
                data = row[layer]
                require(data['result'] == 'OBSERVED' and data['name'] == target['expected_name'], repr(row))
                require(data['role'] == target['expected_' + layer + '_role'], repr(row))
                if 'expected_value' in target:
                    value = data['value_observation']
                    require(value['result'] == 'OBSERVED' and value['complete'] is True, repr(row))
                    require(value['value'].replace('\r\n', '\n') == target['expected_value'], repr(row))
            require(row['uia']['enabled'] is target['expected_enabled'] and row['uia']['has_focus'] is target['expected_focus'], repr(row))
            state = row['msaa']['state']
            require(type(state) is int and bool(state & 1) is (not target['expected_enabled'])
                    and bool(state & 4) is target['expected_focus'], repr(row))
            if 'expected_readonly' in target:
                require(bool(state & 0x40) is target['expected_readonly'], repr(row))
                require(row['uia']['focusable'] is target['expected_focusable']
                        and bool(state & 0x100000) is target['expected_focusable'], repr(row))
        stage['status'] = 'PASS'

    def status_provider(self, value):
        self.check('owned status has the exact expected completed message', self.frame.status.GetValue() == value)
        self.providers([self.field('status', self.frame.status,
            'Library operation status' if self.language == 'en' else 'Стан операцій бібліотеки', value, focused=True)])

    def pick_file(self, title, path=None):
        hwnd = yield from self.wait(lambda: self.native.title(title), 'The real native file picker did not open: ' + title)
        if path is None:
            self.key(hwnd, self.wx.WXK_ESCAPE)
        else:
            self.key(hwnd, ord('N'), self.wx.MOD_ALT)
            yield
            self.key(hwnd, ord('A'), self.wx.MOD_CONTROL)
            yield
            require(self.native.title(title) == hwnd, 'The native file picker lost its exact owned title before typing.')
            self.type_text(str(path))
            yield from self.wait(lambda: self.native.title(title) == hwnd
                and self.native.text(self.native.focus()) == str(path),
                'The exact chosen filename was not delivered to the owned native field.')
            self.key(hwnd, self.wx.WXK_RETURN)
        yield from self.wait(lambda: not self.native.title(title), 'The real native file picker did not close.')

    def pick_folder(self, title, path=None):
        hwnd = yield from self.wait(lambda: self.native.title(title), 'The real native folder picker did not open: ' + title)
        if path is None:
            self.key(hwnd, self.wx.WXK_ESCAPE)
        else:
            class AddressActions:
                def append(inner, value):
                    self.report['keyboard_events'].append(dict(case=self.case, hwnd=hwnd, **value))
            observation = yield from self.folder_helper.native_folder_address(self.simulator, self.native,
                hwnd=hwnd, title=title, destination=path, alt_key=self.wx.WXK_ALT, control_key=self.wx.WXK_CONTROL,
                enter_key=self.wx.WXK_RETURN, type_text=self.type_text, actions=AddressActions(), wait=self.wait)
            targets = [dict(hwnd=row['hwnd']) for row in self.native.children(hwnd)
                       if row['class_name'] == 'ToolbarWindow32' and row['visible']]
            require(targets and len(targets) <= 16, 'The native shell address is unavailable or unbounded.')
            observed = self.observer.observe(self.app, targets, min(15, max(1, self.deadline - monotonic())))
            observation['shell_address'] = self.folder_helper.selected_folder_address(observed, str(path))
            observation['provider_observations'] = observed
            self.report.setdefault('directory_addresses', []).append(dict(case=self.case, title=title, **observation))
            for _ in range(60):
                buttons = [row for row in self.native.children(hwnd) if row['class_name'] == 'Button'
                    and row['visible'] and row['enabled'] and row['text'].replace('&', '') in ('Select Folder', 'OK', 'Open')]
                require(len(buttons) == 1, 'Cannot identify the owned native folder confirmation button.')
                if self.native.focus() == buttons[0]['hwnd']:
                    break
                self.key(hwnd, self.wx.WXK_TAB)
                yield
            else:
                raise AssertionError('The native folder confirmation cannot be reached by Tab.')
            self.key(hwnd, self.wx.WXK_RETURN)
        yield from self.wait(lambda: not self.native.title(title), 'The real native folder picker did not close.')

    def confirm(self, owner, title, accepted):
        confirmations = self.confirm_helper.WindowsConfirmations(task_dialog_titles=(title,))
        try:
            yield from self.wait(lambda: confirmations.reply(int(owner.GetHandle()), title, accept=accepted),
                                 'The owned native confirmation did not accept its real common button.')
            yield from self.wait(lambda: not self.native.title(title), 'The native confirmation remained open.')
            self.report.setdefault('confirmations', []).append(dict(case=self.case, owner=int(owner.GetHandle()),
                title=title, accepted=accepted, closed=True, method='EXISTING_OWNED_NATIVE_COMMON_BUTTON_HELPER'))
        finally:
            confirmations.close()

    def run(self, procedure):
        def drive():
            if self.done:
                return
            try:
                require(monotonic() < self.deadline, 'The native group exceeded its finite deadline.')
                next(procedure)
            except StopIteration:
                self.done = True
                return
            except BaseException:
                self.errors.append(traceback.format_exc())
                self.done = True
                self.release.set()
                for window in self.wx.GetTopLevelWindows():
                    if isinstance(window, self.wx.Dialog) and not isinstance(window, self.wx.FileDialog) and window.IsModal():
                        window.EndModal(self.wx.ID_CANCEL)
                return
            self.timers.append(self.wx.CallLater(30, drive))
        self.wx.CallAfter(drive)
        try:
            while not self.done:
                self.app.Yield()
                self.wx.MilliSleep(15)
            require(not self.errors, '\n'.join(self.errors))
            require(tuple(row['id'] for row in self.report['cases']) == CASES[self.group], 'Not every declared native case completed.')
            require(tuple(len(stage['targets']) for stage in self.report['provider_stages']) == PROVIDER_COUNTS[self.group],
                    'The complete declared native provider observation set did not execute.')
        finally:
            self.release.set()
            self.done = True
            for timer in self.timers:
                timer.Stop()
            self.frame._closing = True
            self.frame.cancel_event.set()
            for dispose in reversed(self.disposers):
                dispose()
            self.frame.executor.shutdown(wait=True, cancel_futures=True)
            self.frame.Destroy()
            self.app.Yield()
            del self.activation


def source_scenarios(p):
    from reportlab.pdfgen.canvas import Canvas
    from carr_library.ui.source_review import PdfReviewSession
    wx, labels = p.wx, SOURCE_LABELS[p.language]
    pdf = p.root / 'synthetic-source.pdf'
    document = Canvas(str(pdf))
    document.drawString(72, 700, 'Exact synthetic railway statement for native controls.')
    document.save()
    imported = p.library.import_file(p.workspace, pdf, title='Original {PDF} & Україна', authors=('Synthetic author',))
    require(imported['state'] == 'complete', repr(imported))
    p.originals[pdf] = sha256(pdf.read_bytes()).hexdigest()
    for source in p.library.assets_dir.rglob('*'):
        if source.is_file():
            p.originals[source] = sha256(source.read_bytes()).hexdigest()
    p.frame._open_workspace(p.workspace)
    yield from p.wait(lambda: p.settled() and p.frame.active == (p.workspace, None), 'Synthetic PDF scope did not open.')
    panel = p.frame.book.GetPage(0)
    reviewer = 'Synthetic reviewer {literal} & sample'

    def stored():
        with p.library.read(p.workspace) as db:
            return [tuple(row) for row in db.execute('SELECT reviewer,active FROM source_page_review')]

    def search():
        panel.query.SetValue('railway')
        yield from p.click(p.frame, panel.go)
        yield from p.wait(lambda: p.settled() and panel.model.row_count() == 1, 'The real PDF search did not return one source.')
        panel.grid.select_rows([0])
        panel.grid.focus_row(0)
        hit = panel.selected()
        p.check('real search binds the exact physical PDF source', hit.workspace == p.workspace)
        return PdfReviewSession(p.library, p.workspace, hit.ref, hit.revision)

    def fields(dialog):
        values = {control.GetName(): control for control in p.children(dialog) if isinstance(control, wx.TextCtrl)}
        require(set(values) == set(labels[1:5]), 'The full review dialog has different localized field names.')
        for control in values.values():
            siblings = control.GetParent().GetChildren()
            previous = siblings[siblings.index(control) - 1]
            p.check('review visible label precedes its actual native text control', isinstance(previous, wx.StaticText)
                    and previous.GetLabel() == control.GetName())
        return tuple(values[label] for label in labels[1:5])

    def targets(dialog, current, extra=(), *, focused='guidance'):
        guidance, text, identity, status = fields(dialog)
        p.check('complete extracted source remains literal', text.GetValue() == current.page.preview)
        return [p.field(key, control, label, control.GetValue(), focused=(key == focused),
                    enabled=(key != 'reviewer' or current.page.state == 'unverified'), readonly=(key != 'reviewer'))
                for key, control, label in zip(('guidance', 'source', 'reviewer', 'status'),
                    (guidance, text, identity, status), labels[1:5], strict=True)] + list(extra)

    p.begin('source_cancel')
    current = yield from search()
    p.begin('source_cancel', 'source.review')
    dialog = yield from p.wait(lambda: p.modal(labels[0]), 'The native review dialog did not open.')
    guidance, _, _, _ = fields(dialog)
    yield from p.wait(guidance.HasFocus, 'The review instructions did not initially receive focus.')
    p.providers(targets(dialog, current))
    p.key(dialog, wx.WXK_TAB)
    yield
    p.key(dialog, wx.WXK_TAB, wx.MOD_SHIFT)
    yield from p.wait(guidance.HasFocus, 'Shift+Tab did not return to native review instructions.')
    p.key(dialog, wx.WXK_ESCAPE)
    yield from p.wait(lambda: p.modal(labels[0]) is None and p.settled(), 'Review cancellation did not return to the desktop.')
    p.check('review cancellation records no synthetic approval', stored() == [])
    p.finish()

    p.begin('source_confirmation', 'source.review')
    dialog = yield from p.wait(lambda: p.modal(labels[0]), 'The confirmation-bound review did not open.')
    guidance, text, identity, status = fields(dialog)
    checkbox = next(c for c in p.children(dialog) if isinstance(c, wx.CheckBox))
    record = next(c for c in p.children(dialog) if isinstance(c, wx.Button) and c.GetLabel() == labels[6])
    yield from p.focus(dialog, checkbox)
    p.key(dialog, wx.WXK_SPACE)
    yield from p.wait(checkbox.GetValue, 'The native comparison checkbox did not change.')
    p.check('record still needs an independent reviewer identity', not record.IsEnabled() and identity.GetValue() == '')
    p.providers(targets(dialog, current, (
        p.field('confirmed', checkbox, labels[5], focused=True, role='check'),
        p.field('record', record, labels[6].replace('&', ''), enabled=False, role='button')), focused=None))
    p.key(dialog, wx.WXK_ESCAPE)
    yield from p.wait(lambda: p.modal(labels[0]) is None and p.settled(), 'Unrecorded confirmation did not cancel.')
    p.check('checkbox alone records no review', stored() == [])
    p.finish()

    p.begin('source_record', 'source.review')
    dialog = yield from p.wait(lambda: p.modal(labels[0]), 'The recording review did not open.')
    _, _, identity, _ = fields(dialog)
    checkbox = next(c for c in p.children(dialog) if isinstance(c, wx.CheckBox))
    record = next(c for c in p.children(dialog) if isinstance(c, wx.Button) and c.GetLabel() == labels[6])
    yield from p.focus(dialog, identity)
    p.type_text(reviewer)
    yield from p.wait(lambda: identity.GetValue() == reviewer and identity.HasFocus() and p.owned(dialog),
        'The complete literal reviewer identity was not delivered before leaving its native field.')
    yield from p.focus(dialog, checkbox)
    p.key(dialog, wx.WXK_SPACE)
    yield from p.wait(record.IsEnabled, 'Explicit identity and comparison did not enable recording.')
    yield from p.focus(dialog, record)
    p.providers(targets(dialog, current,
        (p.field('record', record, labels[6].replace('&', ''), focused=True, role='button'),), focused=None))
    p.key(dialog, wx.WXK_SPACE)
    yield from p.wait(lambda: p.modal(labels[0]) is None and p.settled() and stored() == [(reviewer, 1)],
                      'The actual review worker did not persist its synthetic control fixture.', 40)
    p.check('printed page numbering remains unapproved', 'Printed page numbering was not approved.' in p.frame.status.GetValue()
            if p.language == 'en' else 'Друковану нумерацію сторінок не схвалено.' in p.frame.status.GetValue())
    p.finish(human_review='NOT_RUN', synthetic_review=reviewer)

    current = yield from search()
    p.begin('source_revoke_cancel', 'source.revoke')
    yield from p.confirm(p.frame, labels[7], False)
    yield from p.wait(p.settled, 'Declined revocation did not settle.')
    expected = 'Review left unchanged.' if p.language == 'en' else 'Перевірку залишено без змін.'
    p.frame.status.SetFocus()
    yield from p.wait(p.frame.status.HasFocus, 'The retained review status cannot receive focus.')
    p.status_provider(expected)
    p.check('declined revocation keeps the same synthetic reviewer', stored() == [(reviewer, 1)])
    p.finish()

    p.begin('source_revoke', 'source.revoke')
    yield from p.confirm(p.frame, labels[7], True)
    yield from p.wait(lambda: p.settled() and stored() == [(reviewer, 0)], 'The real revocation worker did not settle.')
    expected = ('Independent text review revoked. Search again to load its current status. Existing source text and notes were kept.'
        if p.language == 'en' else 'Незалежну перевірку тексту відкликано. Повторіть пошук, щоб завантажити її поточний стан. Наявний текст джерела та нотатки збережено.')
    p.status_provider(expected)
    p.finish()

    current = yield from search()
    p.begin('source_revoked', 'source.review')
    dialog = yield from p.wait(lambda: p.modal(labels[0]), 'The revoked source review did not reopen.')
    record = next(c for c in p.children(dialog) if isinstance(c, wx.Button) and c.GetLabel() == labels[6])
    p.check('revoked review cannot be replaced from this dialog', not record.IsEnabled())
    p.providers(targets(dialog, current, (p.field('record', record, labels[6].replace('&', ''), enabled=False, role='button'),)))
    _, _, identity, status = fields(dialog)
    p.check('readonly review status participates in native keyboard traversal',
        bool(status.GetWindowStyleFlag() & wx.TE_READONLY) and status.AcceptsFocusFromKeyboard())
    import ctypes
    from ctypes import wintypes
    get_style = p.native.user.GetWindowLongW
    get_style.argtypes = [wintypes.HWND, ctypes.c_int]
    get_style.restype = wintypes.LONG
    reviewer_style = int(get_style(int(identity.GetHandle()), -16)) & 0xffffffff
    p.check('disabled reviewer retains WS_TABSTOP without accepting input',
        bool(reviewer_style & 0x10000) and bool(reviewer_style & 0x08000000)
        and not identity.IsEnabled() and not identity.HasFocus())
    siblings = list(dialog.GetChildren())
    previous = next(control for control in reversed(siblings[:siblings.index(identity)])
        if isinstance(control, wx.Button))
    yield from p.focus(dialog, previous)
    p.key(dialog, wx.WXK_TAB)
    yield from p.wait(lambda: status.HasFocus() and p.owned(dialog),
        'Native Tab did not skip the disabled reviewer and comparison checkbox.')
    p.check('native Tab skips the disabled reviewer', not identity.HasFocus() and not identity.IsEnabled())
    tab_destination = p.native.focus()
    p.key(dialog, wx.WXK_TAB, wx.MOD_SHIFT)
    yield from p.wait(lambda: previous.HasFocus() and p.owned(dialog),
        'Native Shift+Tab did not skip the disabled reviewer and comparison checkbox.')
    p.check('native Shift+Tab skips the disabled reviewer', not identity.HasFocus() and not identity.IsEnabled())
    disabled_reviewer = dict(hwnd=int(identity.GetHandle()), native_style=reviewer_style,
        enabled=identity.IsEnabled(), has_focus=identity.HasFocus(),
        tab_from_hwnd=int(previous.GetHandle()), tab_to_hwnd=tab_destination,
        shift_tab_to_hwnd=p.native.focus(), input='NATIVE_TAB_AND_SHIFT_TAB')
    p.key(dialog, wx.WXK_ESCAPE)
    yield from p.wait(lambda: p.modal(labels[0]) is None, 'The revoked review did not close.')
    p.check('revoked review remains revoked after keyboard navigation', stored() == [(reviewer, 0)])
    p.finish(disabled_reviewer=disabled_reviewer)


def trust_scenarios(p):
    from datetime import datetime, timezone
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from carr_library.delivery_contract import IntegrationContext
    from carr_library.security.controller import TrustController, release_text
    from carr_library.security.entitlements import EntitlementStore, PublicKey, TrustPolicy
    from carr_library.security.refresh import RefreshWorker
    from carr_library.security.updates import LocalRepositoryClient
    wx, labels = p.wx, TRUST_LABELS[p.language]
    fixtures = load_helper(ROOT / HELPERS[4], 'remaining_dialog_signed_fixtures')
    p.report.update(authority='SYNTHETIC_OWN_KEY_FIXTURE',
        protected_store='EXPLICIT_MEMORY_ANCHOR_TEST_FIXTURE',
        renewal_transport='EXPLICIT_SYNTHETIC_IN_PROCESS_PROVIDER',
        signed_package_activation='NOT_RUN')

    def button(dialog, caption):
        return next(c for c in p.children(dialog) if isinstance(c, wx.Button) and c.GetLabel() == caption)

    def open_status(case):
        p.begin(case, 'delivery.trust_status')
        dialog = yield from p.wait(lambda: p.modal(labels[0]), 'The registered signed-status dialog did not open.')
        yield from p.wait(lambda: dialog.text.HasFocus() and p.owned(dialog), 'The native signed status did not receive focus.')
        return dialog

    def close_status(dialog):
        p.key(dialog, wx.WXK_ESCAPE)
        yield from p.wait(lambda: p.modal(labels[0]) is None and p.settled(), 'Signed status did not close.')

    def status_target(dialog):
        return p.field('license_status', dialog.text, labels[1], dialog.text.GetValue(), focused=True)

    dialog = yield from open_status('trust_private')
    private_workspace = p.library.workspaces()
    expected_private = (
        'Private perpetual installation. Local operation does not require an account or periodic connection. '
        'Reading, export, backups, recovery and existing outputs remain available.\n\n'
        'No signed update source has been configured for this installation.\n\n'
        'Updates and renewal never remove access to reading, export, backups, recovery or prior outputs.'
        if p.language == 'en' else
        'Приватне безстрокове встановлення. Локальна робота не потребує облікового запису або періодичного підключення. '
        'Читання, експорт, резервні копії, відновлення та наявні результати залишаються доступними.\n\n'
        'Для цього встановлення не налаштовано джерело підписаних оновлень.\n\n'
        'Оновлення та поновлення ніколи не забирають доступу до читання, експорту, резервних копій, відновлення чи попередніх результатів.')
    p.check('private operation is exact and has no invented authority actions',
        dialog.text.GetValue() == expected_private and dialog.buttons == [])
    p.providers([status_target(dialog)])
    yield from close_status(dialog)
    p.check('private status leaves the original workspace metadata unchanged', p.library.workspaces() == private_workspace)
    p.finish()

    clock, signer = fixtures.Clock(), Ed25519PrivateKey.generate()
    terms = 'Original owner terms {literal} & Україна.\nRefresh license status\nNo production authority is represented.'
    terms_digest = sha256(terms.encode('utf-8')).hexdigest()
    policy = TrustPolicy('carr-test', 'synthetic-subject', 'synthetic-device',
        (PublicKey(signer.public_key().public_bytes_raw()),), frozenset({'policy-1'}), frozenset({'render'}))
    store = EntitlementStore(p.root / 'signed-client', policy, fixtures.MemoryAnchor(), clock=clock)
    path = p.root / 'permission.json'
    path.write_bytes(fixtures.envelope(signer, fixtures.grant(clock, terms_sha256=terms_digest)))
    p.originals[path] = sha256(path.read_bytes()).hexdigest()
    class Transport(fixtures.RenewalProvider):
        def __init__(self):
            self.hold, self.entered, self.cancelled = False, Event(), Event()
        def renew(self, request, cancelled):
            self.entered.set()
            if self.hold:
                while not cancelled.wait(.02):
                    if p.release.is_set():
                        raise InterruptedError('Synthetic fixture released for cleanup.')
                self.cancelled.set()
                raise InterruptedError('Synthetic renewal transport observed cancellation.')
            return fixtures.envelope(signer, fixtures.grant(clock,
                sequence=request.after_sequence + 1, request_nonce=request.nonce, terms_sha256=terms_digest))
    transport = Transport()
    worker = RefreshWorker(store, transport, fixtures.REFERENCE, profile_id='trust-test', clock=clock,
        jitter=lambda: .5, timeout_seconds=30)
    p.disposers.append(lambda: worker.close(timeout=3))
    repository = fixtures.Repository(p.root / 'signed-repository')
    package_bytes = fixtures.bundle()
    repository.publish(package_bytes, custom={'notes': 'Original signed release {notes} & Україна.'})
    for source in repository.root.rglob('*'):
        if source.is_file():
            p.originals[source] = sha256(source.read_bytes()).hexdigest()
    updates = LocalRepositoryClient(p.root / 'verified-package-cache', repository.policy())
    controller = TrustController(entitlement=store, refresh=worker, updates=updates, target=repository.target_path,
        terms={terms_digest: terms}, context=IntegrationContext('carr-test', 'synthetic-native', 'stable'))
    p.frame.trust_controller = controller
    expected_review = controller.preview_file(path).description
    expected_release = controller.check_repository(repository.root)
    original_active, original_library = p.frame.active, p.frame.library

    dialog = yield from open_status('trust_import_cancel')
    initial_status = dialog.text.GetValue()
    yield from p.click(dialog, button(dialog, labels[3]))
    yield from p.pick_file(labels[6])
    yield from p.focus(dialog, dialog.text)
    p.check('cancelled native file choice preserves the same status and authority state',
        dialog.text.GetValue() == initial_status and store.current() is None)
    p.providers([status_target(dialog)])
    yield from close_status(dialog)
    p.finish()

    def choose_permission(case):
        current = yield from open_status(case)
        yield from p.click(current, button(current, labels[3]))
        yield from p.pick_file(labels[6], path)
        review = yield from p.wait(lambda: p.modal(labels[7]), 'The actual verified permission review did not open.')
        yield from p.wait(review.text.HasFocus, 'The signed document did not receive initial focus.')
        p.check('the entire signed document and owner terms are displayed literally',
            review.text.GetValue() == expected_review and terms in review.text.GetValue())
        p.check('review begins unaccepted with Import unavailable',
            review.accepted.GetValue() is False and not review.import_button.IsEnabled())
        return review

    def review_targets(review, *, accepted):
        return [p.field('permission_document', review.text, labels[8], expected_review, focused=not accepted),
            p.field('permission_acceptance', review.accepted, labels[9], role='check'),
            p.field('permission_import', review.import_button, labels[10], role='button',
                enabled=accepted, focused=accepted)]

    dialog = yield from choose_permission('trust_review_cancel')
    p.providers(review_targets(dialog, accepted=False))
    p.key(dialog, wx.WXK_ESCAPE)
    yield from p.wait(lambda: p.modal(labels[7]) is None and p.settled(), 'Unaccepted permission review did not close.')
    p.check('closing the original signed review does not grant authority', store.current() is None)
    p.finish()

    dialog = yield from choose_permission('trust_import')
    yield from p.focus(dialog, dialog.accepted)
    p.key(dialog, wx.WXK_SPACE)
    yield from p.wait(dialog.import_button.IsEnabled, 'The actual acceptance checkbox did not enable Import.')
    yield from p.focus(dialog, dialog.import_button)
    p.providers(review_targets(dialog, accepted=True))
    p.key(dialog, wx.WXK_SPACE)
    yield from p.wait(lambda: p.modal(labels[7]) is None and p.settled()
        and store.current() is not None and store.current().sequence == 1, 'The real reviewed import did not commit.')
    expected_import = ('The reviewed signed permission was imported. Use Help, License and signed updates to read its current status.'
        if p.language == 'en' else 'Переглянутий підписаний дозвіл імпортовано. Відкрийте «Довідка», «Ліцензія та підписані оновлення», щоб прочитати його поточний стан.')
    p.check('successful permission import reports exact owned localized text', p.frame.status.GetValue() == expected_import)
    p.finish(sequence=1, terms_sha256=terms_digest)

    dialog = yield from open_status('trust_refresh')
    yield from p.click(dialog, button(dialog, labels[2]))
    replacement = yield from p.wait(lambda: (value if (value := p.modal(labels[0])) is not None
        and value is not dialog else None), 'Refresh did not reopen an actual verified status dialog.')
    yield from p.wait(replacement.text.HasFocus, 'Refreshed native status did not receive focus.')
    valid_until = datetime.fromtimestamp(clock.now + 30 * 86400, timezone.utc).isoformat()
    expected = ('The signed entitlement is valid.\n\nGrant sequence: 1\n\nValid until: ' + valid_until
        + '\n\nRenewal review acknowledged. The last verified entitlement is retained.\n\n'
        'Signed offline update checks are available.\n\n'
        'Updates and renewal never remove access to reading, export, backups, recovery or prior outputs.'
        if p.language == 'en' else
        'Підписаний дозвіл чинний.\n\nПорядковий номер дозволу: 1\n\nЧинний до: ' + valid_until
        + '\n\nПерегляд поновлення підтверджено. Останній перевірений дозвіл збережено.\n\n'
        'Перевірки підписаних офлайн-оновлень доступні.\n\n'
        'Оновлення та поновлення ніколи не забирають доступу до читання, експорту, резервних копій, відновлення чи попередніх результатів.')
    p.check('refreshed status localizes owned paragraphs and preserves the exact signed sequence/date',
        replacement.text.GetValue() == expected)
    p.providers([status_target(replacement)])
    yield from close_status(replacement)
    p.finish(sequence=1)

    dialog = yield from open_status('trust_renew')
    yield from p.click(dialog, button(dialog, labels[4]))
    yield from p.wait(lambda: p.settled() and not worker.running and store.current().sequence == 2,
        'The actual renewal worker did not commit its own-key synthetic response.', 40)
    expected = expected.replace('sequence: 1', 'sequence: 2').replace('номер дозволу: 1', 'номер дозволу: 2')
    expected = expected.replace('Renewal review acknowledged. The last verified entitlement is retained.',
        'The signed entitlement was refreshed without changing accepted terms.').replace(
        'Перегляд поновлення підтверджено. Останній перевірений дозвіл збережено.',
        'Підписаний дозвіл поновлено без зміни прийнятих умов.')
    p.status_provider(expected)
    p.check('renewal keeps exactly the previously accepted terms', store.current().terms_sha256 == terms_digest)
    p.finish(sequence=2)

    transport.hold = True
    transport.entered.clear()
    dialog = yield from open_status('trust_renew_cancel')
    yield from p.click(dialog, button(dialog, labels[4]))
    yield from p.wait(lambda: transport.entered.is_set() and p.frame.working and p.frame.cancel_button.IsEnabled(),
        'The real cancellable renewal worker was not entered.')
    yield from p.click(p.frame, p.frame.cancel_button)
    yield from p.wait(lambda: transport.cancelled.is_set() and not worker.running and p.settled(),
        'Actual native Cancel did not settle the real renewal worker.', 40)
    expected_cancel = ('Renewal was cancelled or unavailable. The last verified permission and access to existing work are retained.'
        if p.language == 'en' else 'Поновлення скасовано або воно недоступне. Останній перевірений дозвіл і доступ до наявної роботи збережено.')
    p.status_provider(expected_cancel)
    p.check('cancelled renewal retains the same verified grant and accepted terms',
        store.current().sequence == 2 and store.current().terms_sha256 == terms_digest)
    p.finish(sequence=2)

    dialog = yield from open_status('trust_repository_cancel')
    initial_status = dialog.text.GetValue()
    yield from p.click(dialog, button(dialog, labels[5]))
    yield from p.pick_folder(labels[11])
    yield from p.focus(dialog, dialog.text)
    p.check('cancelled repository choice keeps status and downloads unchanged',
        dialog.text.GetValue() == initial_status and not any(updates.downloads.iterdir()))
    p.providers([status_target(dialog)])
    yield from close_status(dialog)
    p.finish()

    def choose_update(case):
        current = yield from open_status(case)
        yield from p.click(current, button(current, labels[5]))
        yield from p.pick_folder(labels[11], repository.root)
        review = yield from p.wait(lambda: p.modal(labels[12]), 'The actual signed update review did not open.', 40)
        text = next(c for c in p.children(review) if isinstance(c, wx.TextCtrl))
        yield from p.wait(text.HasFocus, 'The original signed release did not receive initial focus.')
        expected_document = release_text(expected_release)
        p.check('signed update review preserves the full signed release and opaque notes',
            text.GetValue() == expected_document and expected_release.notes in text.GetValue())
        p.providers([p.field('update_document', text, labels[13], expected_document, focused=True),
            p.field('update_download', review.FindWindow(wx.ID_OK), labels[14], role='button')])
        return review

    dialog = yield from choose_update('trust_update_cancel')
    p.key(dialog, wx.WXK_ESCAPE)
    yield from p.wait(lambda: p.modal(labels[12]) is None and p.settled(), 'Signed update review did not cancel.')
    p.check('cancelled update review creates no prepared package', not any(updates.downloads.iterdir()))
    p.finish()

    dialog = yield from choose_update('trust_update_download')
    yield from p.click(dialog, dialog.FindWindow(wx.ID_OK))
    prefix = 'Verified update package prepared: ' if p.language == 'en' else 'Перевірений пакет оновлення підготовлено: '
    yield from p.wait(lambda: p.settled() and p.frame.status.GetValue().startswith(prefix),
        'The real signed package download did not complete.', 40)
    package_path = Path(p.frame.status.GetValue().split('\n', 1)[0][len(prefix):])
    suffix = ('\nThe running application and open work are unchanged. Use the owner-provided installation procedure for activation.'
        if p.language == 'en' else '\nЗапущену програму та відкриту роботу не змінено. Для активації скористайтеся процедурою встановлення від власника.')
    p.check('completed update status preserves its exact destination and localized explanation',
        p.frame.status.GetValue() == prefix + str(package_path) + suffix)
    p.check('real verified package is byte-identical and confined to the declared private cache',
        package_path.is_relative_to(updates.downloads) and package_path.read_bytes() == package_bytes)
    p.check('the signed package was not installed or substituted for the open application',
        p.frame.library is original_library and p.frame.active == original_active)
    p.finish(package_sha256=sha256(package_bytes).hexdigest(), activation='NOT_RUN')


def book_scenarios(p):
    from carr_library.audio.book_plan import capture_plan, SplitOptions
    from carr_library.audio.models import Role
    from carr_library.reader.narration_text import NarrationDraft
    wx, labels = p.wx, BOOK_FIELDS[p.language]
    source_texts = ('Exact first book {literal} & Україна.', 'Exact second book.\nSecond paragraph.')
    imported = [p.library.add_text(p.workspace, 'Original book %d {literal}' % index, text,
        authors=('Synthetic author',), language='uk') for index, text in enumerate(source_texts, 1)]
    plans = tuple(capture_plan(p.library, p.workspace, value['edition'], options=SplitOptions(),
        role=Role('Narrator', voice='fixture:uk', language='uk'), sample_rate=8000) for value in imported)
    for source in p.library.assets_dir.rglob('*'):
        if source.is_file():
            p.originals[source] = sha256(source.read_bytes()).hexdigest()
    p.report.update(book_plan_setup='ACTUAL_CAPTURED_SOURCE_PLANS_WITH_DECLARED_FIXTURE_VOICE_ID',
        book_delay_fixture='DECLARED_HELD_OPERATION_USING_REAL_VIEW_AND_FRAME_EXECUTORS',
        synthesis='NOT_RUN', measured_pcm_publication='NOT_RUN', engine_qualification='NOT_RUN')
    yield from p.wait(p.settled, 'The fixture library is not idle.')
    p.begin('book_open', 'audio.book-batch')
    view = yield from p.wait(lambda: next((item for item in p.frame.book_batch_actions.views
        if item.alive and item.dialog.IsShown()), None), 'The registered ordered book workspace did not open.')
    p.disposers.append(view.dispose)
    dialog = view.dialog
    p.check('the actual ordered book caption uses the captured language', dialog.GetTitle() == (
        'Reviewed books — ordered audio batch' if p.language == 'en' else 'Переглянуті книги — впорядкована аудіодобірка'))
    yield from p.wait(lambda: view.selected.HasFocus() and p.owned(dialog), 'The ordered book list did not initially receive focus.')
    field_keys = ('title', 'selected', 'voice', 'language', 'voice_rate', 'pitch', 'volume', 'pan', 'mode',
        'characters', 'pattern', 'ignore_case', 'template', 'format', 'rate', 'first', 'last',
        'duration_index', 'duration_ms', 'duration_template', 'duration_output', 'report_box')
    initial_values = {'title': 'Book audio batch', 'language': 'uk', 'voice_rate': '0', 'pitch': '0',
        'volume': '1', 'pan': '0', 'characters': '10000', 'pattern': '', 'template': '{index:04d} - {book} - {part}',
        'first': '', 'last': '', 'duration_index': '1', 'duration_ms': '600000',
        'duration_template': '{index:04d} - {book} - {part}', 'duration_output': ''}
    roles = {'selected': 'list', 'voice': 'choice', 'mode': 'choice', 'format': 'choice', 'rate': 'choice', 'ignore_case': 'check'}
    targets = []
    for key, label in zip(field_keys, labels, strict=True):
        control = getattr(view, key)
        siblings = control.GetParent().GetChildren()
        previous = siblings[siblings.index(control) - 1]
        p.check('every actual book field has its exact preceding localized caption',
            isinstance(previous, wx.StaticText) and previous.GetLabel() == label and control.GetName() == label)
        role = roles.get(key, 'text')
        value = initial_values.get(key, control.GetValue() if role == 'text' else None)
        if role == 'text':
            p.check('book initial user data stays literal', control.GetValue() == value)
        if key == 'ignore_case':
            label = 'Explicit case-insensitive matching' if p.language == 'en' else 'Явний пошук без урахування регістру'
        targets.append(p.field(key, control, label, value, focused=(key == 'selected'), readonly=(key == 'report_box'), role=role))
    p.check('the initial native help describes review and explicit preparation', view.report_box.GetValue().startswith(
        'Select a retained source in Books and Collections' if p.language == 'en' else 'Виберіть збережене джерело в розділі'))
    disabled = {'prepare', 'run', 'pause', 'cancel', 'duration_publish'}
    for (key, button), label in zip(view.buttons.items(), BOOK_BUTTONS[p.language], strict=True):
        p.check('every actual book action has its exact localized caption and name',
            button.GetLabel() == label and button.GetName() == label)
        targets.append(p.field('button_' + key, button, label, role='button', enabled=key not in disabled))
    p.providers(targets)
    p.finish()

    def report_target(*, focused=True):
        return p.field('book_report', view.report_box, labels[-1], view.report_box.GetValue(), focused=focused)

    p.begin('book_review')
    # Ordinary immutable plans from actual authored sources, not a discovery or
    # synthesis double. Native order/output/review actions below use production.
    for plan in plans:
        view.state.add(plan)
    view.render(plans[0].id)
    batch_title = 'Native ordered books {literal} & sample'
    yield from p.focus(dialog, view.title)
    p.key(dialog, ord('A'), wx.MOD_CONTROL)
    yield
    p.type_text(batch_title)
    yield from p.wait(lambda: view.state.title == batch_title, 'The native literal batch title was not captured.')
    yield from p.click(dialog, view.buttons['down'])
    yield from p.wait(lambda: tuple(view.displayed) == (plans[1].id, plans[0].id), 'Move down did not retain exact book identity.')
    p.check('native reordering keeps the selected book identity', view.selection() == plans[0].id)
    yield from p.click(dialog, view.buttons['up'])
    yield from p.wait(lambda: tuple(view.displayed) == tuple(plan.id for plan in plans), 'Move up did not restore the reviewed order.')
    output = p.root / 'book-exports'
    output.mkdir()
    yield from p.click(dialog, view.buttons['all_outputs'])
    yield from p.pick_folder('Choose an existing external export parent' if p.language == 'en'
        else 'Виберіть наявну зовнішню батьківську папку експорту', output)
    p.check('native destination choice binds every exact reviewed book',
        all(Path(row['output']) == output for row in view.state.rows))
    yield from p.click(dialog, view.buttons['preview'])
    yield from p.wait(lambda: p.settled() and not view.busy and view.state.reviewed is not None,
        'The actual ordered batch review did not settle.', 40)
    p.check('preview reports exact ordered sources and destination identity',
        view.report_box.GetValue().startswith('PREVIEW — no audio has started.' if p.language == 'en'
            else 'ПОПЕРЕДНІЙ ПЕРЕГЛЯД — аудіо не запущено.')
        and view.state.reviewed.fingerprint in view.report_box.GetValue()
        and all(plan.source['title'] in view.report_box.GetValue() for plan in plans)
        and str(output) in view.report_box.GetValue())
    p.check('preview alone creates neither managed output audio nor prepared authority',
        not view.state.reviewed.prepared and not any(output.iterdir()) and not view.buttons['run'].IsEnabled())
    p.providers([report_target()])
    p.finish(plan_ids=[plan.id for plan in plans])

    p.begin('book_prepare')
    yield from p.click(dialog, view.buttons['prepare'])
    yield from p.wait(lambda: p.settled() and not view.busy and view.state.reviewed is not None
        and view.state.reviewed.prepared, 'The real managed part preparation did not settle.', 40)
    retained = {}
    for plan, original in zip(plans, source_texts, strict=True):
        for index in range(1, len(plan.parts) + 1):
            _, document_path, _ = view.books.managed.paths(plan.job_id(index))
            data = json.loads(document_path.read_text(encoding='utf-8'))
            p.check('prepared ordinary Studio project preserves its exact literal source range',
                NarrationDraft.from_dict(data['draft']).text == original[plan.parts[index - 1].start:plan.parts[index - 1].end])
            retained[document_path] = sha256(document_path.read_bytes()).hexdigest()
    p.originals.update(retained)
    p.check('actual preparation enables a separate Run and retains no synthesized file',
        view.buttons['run'].IsEnabled() and not any(output.iterdir()))
    p.providers([report_target()])
    saved_identity = view.state.batch.id
    p.finish(managed_documents=len(retained), batch_id=saved_identity)

    saved_caption = 'Saved ordered book batches' if p.language == 'en' else 'Збережені впорядковані добірки книг'
    p.begin('book_saved_cancel')
    yield from p.click(dialog, view.buttons['saved'])
    chooser = yield from p.wait(lambda: p.modal(saved_caption), 'The real saved batch chooser did not open.')
    p.check('saved chooser retains the literal user batch title',
        any(isinstance(c, wx.ListBox) and c.GetStrings() == [batch_title] for c in p.children(chooser)))
    p.key(chooser, wx.WXK_ESCAPE)
    yield from p.wait(lambda: p.modal(saved_caption) is None and not view.busy and p.settled(), 'Saved batch choice did not cancel.')
    p.check('cancelled saved choice keeps the prepared current batch',
        view.state.batch.id == saved_identity and view.state.reviewed.prepared)
    p.providers([report_target()])
    p.finish()

    p.begin('book_reopen')
    yield from p.click(dialog, view.buttons['new'])
    yield from p.wait(lambda: view.state.rows == [], 'New batch did not release its current rows.')
    yield from p.click(dialog, view.buttons['saved'])
    chooser = yield from p.wait(lambda: p.modal(saved_caption), 'The real retained batch chooser did not reopen.')
    listing = next(c for c in p.children(chooser) if isinstance(c, wx.ListBox))
    yield from p.focus(chooser, listing)
    p.key(chooser, wx.WXK_HOME)
    yield
    p.key(chooser, wx.WXK_RETURN)
    yield from p.wait(lambda: p.modal(saved_caption) is None and p.settled() and not view.busy
        and view.state.batch is not None and view.state.batch.id == saved_identity, 'The real saved plans did not reopen.', 40)
    expected_reopen = ('Saved reviews opened. Explicitly choose new output parents and Preview before Run.'
        if p.language == 'en' else 'Збережені перегляди відкрито. Перед запуском явно виберіть нові батьківські папки результатів і виконайте перегляд.')
    p.check('saved plans reopen literally without retaining previous output authority',
        view.title.GetValue() == batch_title and tuple(view.displayed) == tuple(plan.id for plan in plans)
        and all(row['output'] is None for row in view.state.rows) and view.state.reviewed is None
        and not view.buttons['prepare'].IsEnabled() and not view.buttons['run'].IsEnabled()
        and view.report_box.GetValue() == expected_reopen)
    p.providers([report_target()])
    p.finish()

    p.begin('book_measured_cancel')
    yield from p.click(dialog, view.buttons['duration_choose'])
    yield from p.pick_file('Choose a new measured PCM archive' if p.language == 'en' else 'Виберіть новий виміряний архів PCM')
    yield from p.focus(dialog, view.duration_output)
    p.check('cancelled native measured destination grants no publication authority',
        view.duration_output.GetValue() == '' and view.measured is None and not view.buttons['duration_publish'].IsEnabled())
    p.providers([p.field('measured_output', view.duration_output, labels[-2], '', readonly=False, focused=True)])
    p.finish()

    def held_operation(entered):
        entered.set()
        require(p.release.wait(40), 'The declared held worker was not released within its finite budget.')
        return 'Fixture worker returned without an output'

    p.begin('book_stop')
    p.release.clear()
    entered, accepted = Event(), []
    yield from p.focus(dialog, view.buttons['preview'])
    view.begin('Reviewing exact ordered book destinations', lambda: held_operation(entered), accepted.append)
    yield from p.wait(lambda: entered.is_set() and view.busy and view.report_box.HasFocus(),
        'Busy capability transition did not hand native focus to its enabled report.')
    p.check('busy state preserves its actual Stop, Pause and Close controls',
        view.buttons['cancel'].IsEnabled() and view.buttons['pause'].IsEnabled() and view.buttons['close'].IsEnabled()
        and not view.buttons['preview'].IsEnabled() and not view.title.IsEnabled())
    yield from p.click(dialog, view.buttons['cancel'])
    yield from p.wait(view.cancel.is_set, 'Native Cancel did not request the owned operation stop.')
    p.release.set()
    yield from p.wait(lambda: p.settled() and not view.busy and view.report_box.HasFocus(), 'The real cancelled view worker did not settle.')
    expected_stop = ('The operation stopped. Existing managed parts and accepted exports are retained.'
        if p.language == 'en' else 'Операцію зупинено. Наявні керовані частини та прийняті експорти збережено.')
    p.check('stopped worker does not accept a late result or discard retained managed parts',
        accepted == [] and view.report_box.GetValue() == expected_stop)
    p.providers([report_target()])
    p.finish(worker_fixture='EXPLICIT_HELD_OPERATION')

    p.begin('book_close')
    p.release.clear()
    entered.clear()
    yield from p.focus(dialog, view.buttons['preview'])
    view.begin('Reviewing exact ordered book destinations', lambda: held_operation(entered), accepted.append)
    yield from p.wait(lambda: entered.is_set() and view.busy, 'The close-settlement fixture did not enter the real view worker.')
    yield from p.focus(dialog, view.buttons['close'])
    p.providers([report_target(focused=False), p.field('book_close', view.buttons['close'], BOOK_BUTTONS[p.language][-1],
        role='button', focused=True)])
    p.key(dialog, wx.WXK_SPACE)
    yield from p.wait(lambda: view.closing and view.cancel.is_set() and view.alive,
        'Native Close did not wait for the owned worker to settle.')
    p.release.set()
    yield from p.wait(lambda: not view.alive and p.settled(), 'The real view did not close after its worker settled.')
    p.check('close releases the actual book service after stopping and retains prepared source documents',
        view.books._closed.is_set() and accepted == [])
    p.finish(worker_fixture='EXPLICIT_HELD_OPERATION', managed_documents=len(retained))


def portable_scenarios(p):
    from carr_library.application import LibraryApp
    wx, labels = p.wx, PORTABLE_LABELS[p.language]
    original_text = 'Exact retained portable book {literal} & Україна.'
    p.library.add_text(p.workspace, 'Original portable title {literal}', original_text, authors=('Synthetic author',))
    for source in p.library.assets_dir.rglob('*'):
        if source.is_file():
            p.originals[source] = sha256(source.read_bytes()).hexdigest()
    original_active, original_library = p.frame.active, p.frame.library
    expected_workspaces = p.library.workspaces()
    p.begin('portable_open', 'library.portable_snapshots')
    view = yield from p.wait(lambda: p.frame.portable_sync_actions.window, 'The registered portable snapshot window did not open.')
    dialog, controller = view.window, view.controller
    def dispose():
        view.close_window()
        controller.executor.shutdown(wait=True, cancel_futures=True)
    p.disposers.append(dispose)
    yield from p.wait(lambda: view.folder.HasFocus() and p.owned(dialog), 'Portable snapshot folder did not receive initial focus.')
    p.check('the actual portable snapshot window retains its captured language', dialog.GetTitle() == labels[0])
    scope = next(c for c in p.children(dialog) if isinstance(c, wx.TextCtrl) and c.GetName() == labels[1])
    for control, label in ((scope, labels[1]), (view.preview, labels[2]), (view.status, labels[3])):
        siblings = control.GetParent().GetChildren()
        previous = siblings[siblings.index(control) - 1]
        p.check('readonly portable information has its exact visible preceding label',
            isinstance(previous, wx.StaticText) and previous.GetLabel() == label and control.GetName() == label)
    p.check('portable scope contains the current literal data path', str(p.library.root) in scope.GetValue())
    expected_initial = ('Choose a snapshot folder and refresh its history. No network service is used.'
        if p.language == 'en' else 'Виберіть папку знімків та оновіть її історію. Мережеві служби не використовуються.')
    p.check('portable initial status has exact localized instructions', view.status.GetValue() == expected_initial)
    p.providers([p.field('scope', scope, labels[1], scope.GetValue()),
        p.field('preview', view.preview, labels[2], ''), p.field('status', view.status, labels[3], expected_initial),
        p.field('cancel', view.cancel_button, labels[6], role='button', enabled=False),
        p.field('close', view.close_button, labels[7], role='button')])
    p.finish()

    def report_targets(*, focused=True):
        return [p.field('status', view.status, labels[3], view.status.GetValue(), focused=focused),
            p.field('preview', view.preview, labels[2], view.preview.GetValue())]

    def replace(control, value):
        yield from p.focus(dialog, control)
        p.key(dialog, ord('A'), wx.MOD_CONTROL)
        yield
        p.type_text(value)
        yield from p.wait(lambda: control.GetValue() == value, 'Exact portable fixture text was not delivered to its native field.')

    p.begin('portable_folder_cancel')
    yield from p.click(dialog, view.browse)
    yield from p.pick_folder(labels[8])
    yield from p.focus(dialog, view.browse)
    p.check('cancelled folder choice leaves portable inputs and authority empty',
        view.folder.GetValue() == '' and controller.history_folder is None and controller.inspection is None)
    p.providers([p.field('folder', view.folder, labels[4], '', readonly=False),
        p.field('browse', view.browse, labels[5], role='button', focused=True)])
    p.finish()

    p.begin('portable_refresh')
    snapshots = p.root / 'portable-snapshots'
    snapshots.mkdir()
    yield from replace(view.folder, str(snapshots))
    yield from p.click(dialog, view.refresh_button)
    expected_history = ('0 snapshot(s) listed. History is unverified; enter a separately obtained transfer code to verify or restore.'
        if p.language == 'en' else 'У списку знімків: 0. Історію не перевірено; для перевірки або відновлення введіть код перенесення, отриманий окремо.')
    yield from p.wait(lambda: not controller.running and controller.history_folder == snapshots
        and view.status.GetValue() == expected_history, 'The real local snapshot history did not finish.')
    p.check('empty portable history grants neither a transfer code nor restore authority',
        controller.history == () and controller.expected_head is None and not view.restore_button.IsEnabled())
    p.providers([p.field('status', view.status, labels[3], expected_history, focused=True),
        p.field('folder', view.folder, labels[4], str(snapshots), readonly=False)])
    p.finish()

    p.begin('portable_invalid')
    yield from replace(view.token, 'incomplete')
    yield from p.click(dialog, view.verify_button)
    expected_invalid = ('Enter the complete 64-character transfer code obtained separately from the snapshot folder.'
        if p.language == 'en' else 'Введіть повний 64-символьний код перенесення, отриманий окремо від папки знімків.')
    yield from p.wait(lambda: not controller.running and view.status.GetValue() == expected_invalid,
        'The owned invalid-input message was not displayed.')
    p.check('ordinary incomplete input cannot enable Restore', controller.inspection is None and not view.restore_button.IsEnabled())
    p.providers([p.field('status', view.status, labels[3], expected_invalid, focused=True)])
    p.finish()

    p.begin('portable_publish_cancel')
    yield from replace(view.label, 'Snapshot {literal} & sample')
    yield from p.click(dialog, view.publish_button)
    yield from p.confirm(dialog, labels[9], False)
    yield from p.wait(lambda: p.owned(dialog), 'Declined snapshot publication did not return to the owned window.')
    p.check('declined native publication leaves the actual history and source unchanged',
        not controller.running and controller.expected_head is None and controller.service.list(snapshots) == [])
    p.providers(report_targets(focused=False))
    p.finish()

    p.begin('portable_publish')
    yield from p.click(dialog, view.publish_button)
    yield from p.confirm(dialog, labels[9], True)
    expected_publish = ('Snapshot published. Its transfer code is displayed for manual copying; nothing was placed on the clipboard.'
        if p.language == 'en' else 'Знімок опубліковано. Код перенесення показано для ручного копіювання; до буфера обміну нічого не додано.')
    yield from p.wait(lambda: not controller.running and controller.expected_head is not None
        and view.status.GetValue() == expected_publish, 'The real portable publication did not complete.', 60)
    transfer_code = controller.expected_head
    p.check('actual published receipt carries the exact separate transfer code without restore approval',
        len(transfer_code) == 64 and transfer_code in view.preview.GetValue()
        and controller.inspection is None and not view.restore_button.IsEnabled())
    p.providers(report_targets())
    p.finish(transfer_code=transfer_code, receipt_sha256=sha256(view.preview.GetValue().encode('utf-8')).hexdigest())

    def verify_published():
        yield from replace(view.token, transfer_code)
        yield from p.click(dialog, view.verify_button)
        password = yield from p.wait(lambda: p.modal(labels[10]), 'The real operation-only snapshot password dialog did not open.')
        field = next(c for c in p.children(password) if isinstance(c, wx.TextCtrl))
        p.check('unencrypted published snapshot has no retained password', field.GetValue() == '')
        # Empty input is explicitly supported for this unencrypted fixture.
        # Never capture a password value or replace the real modal result.
        yield from p.click(password, password.FindWindow(wx.ID_OK))
        yield from p.wait(lambda: not controller.running and controller.inspection is not None
            and controller.inspection.get('verified') is True, 'The real published snapshot inspection did not complete.', 60)
        p.check('independent exact transfer-code verification enables the real restore action',
            controller.inspected_input == (snapshots, transfer_code) and view.restore_button.IsEnabled())

    p.begin('portable_verify')
    yield from verify_published()
    p.providers(report_targets() + [p.field('restore', view.restore_button, labels[12], role='button')])
    p.finish(verified_transfer_code=transfer_code)

    p.begin('portable_revoke_preview')
    yield from p.focus(dialog, view.restore_button)
    # This explicit native text event models an external input update while the
    # action owns focus. It is not described as a physical keyboard gesture.
    view.token.SetValue('changed')
    yield from p.wait(lambda: controller.inspection is None and not view.restore_button.IsEnabled()
        and view.status.HasFocus(), 'Revoking preview did not transfer focus before disabling Restore.')
    p.check('changing the transfer input clears its actual verified preview', view.preview.GetValue() == '')
    p.providers([p.field('status', view.status, labels[3], view.status.GetValue(), focused=True),
        p.field('restore', view.restore_button, labels[12], role='button', enabled=False)])
    p.finish(input_change='EXPLICIT_NATIVE_TEXT_CONTROL_EVENT_WHILE_RESTORE_FOCUSED')
    yield from verify_published()

    restored_root = p.root / 'restored-library'
    p.begin('portable_restore_cancel')
    yield from replace(view.destination, str(restored_root))
    yield from p.click(dialog, view.restore_button)
    yield from p.confirm(dialog, labels[11], False)
    yield from p.wait(lambda: p.owned(dialog), 'Declined restore did not return to the portable window.')
    p.check('declined native restoration creates no destination and retains the reviewed scope',
        not restored_root.exists() and controller.inspected_input == (snapshots, transfer_code))
    p.providers(report_targets(focused=False))
    p.finish()

    p.begin('portable_restore')
    yield from p.click(dialog, view.restore_button)
    yield from p.confirm(dialog, labels[11], True)
    expected_restore = ('Restore completed into the new folder. The current library and notebook remain open.'
        if p.language == 'en' else 'Відновлення в нову папку завершено. Поточна бібліотека та нотатник залишаються відкритими.')
    yield from p.wait(lambda: not controller.running and restored_root.is_dir()
        and view.status.GetValue() == expected_restore, 'The real separate-folder snapshot restoration did not settle.', 60)
    restored = LibraryApp(restored_root)
    p.check('the restored database retains the exact original workspace identities',
        restored.workspaces() == expected_workspaces)
    for source, digest in p.originals.items():
        destination = restored.assets_dir / source.relative_to(p.library.assets_dir)
        p.check('the verified restored source asset is byte-identical',
            destination.is_file() and sha256(destination.read_bytes()).hexdigest() == digest)
    p.check('restore receipt preserves literal destination and transfer code without switching the current folder',
        str(restored_root) in view.preview.GetValue() and transfer_code in view.preview.GetValue()
        and p.frame.library is original_library and p.frame.active == original_active)
    p.providers(report_targets())
    yield from p.click(dialog, view.close_button)
    yield from p.wait(lambda: not view._window_alive and not controller.alive, 'The completed portable window did not close.')
    p.finish(restored_sources=len(p.originals), transfer_code=transfer_code)


def execute(report, timeout):
    require(sys.platform == 'win32', 'Actual Windows native execution is required; this gate cannot skip.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Source-only execution requires -I -B.')
    require(30 <= timeout <= 600, 'Native timeout must remain finite and bounded.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
        'Application installation is prohibited in this source-only gate.')
    admission = load_helper(ROOT / 'scripts/windows_incremental_backup_smoke.py', 'remaining_dialog_source_admission')
    context = admission.source_checkout(ROOT / 'src', report['source_commit'])
    expected_paths = ('scripts/windows_remaining_dialog_locale_smoke.py', *HELPERS)
    for relative in expected_paths:
        path = ROOT / relative
        require(admission._blob(path.read_bytes()) == context['inventory'].get(path.relative_to(context['repository']).as_posix()),
            'The native probe/helper differs from its admitted source bytes: ' + relative)
    report.update(source_tree=context['tree'], application_installed=False,
        source_admission_sha256=context['script_sha256'], probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
    procedures = {'source': source_scenarios, 'trust': trust_scenarios, 'book': book_scenarios, 'portable': portable_scenarios}
    with TemporaryDirectory(prefix='res02-remaining-native-') as temporary:
        probe = Probe(report, timeout, Path(temporary).resolve())
        probe.run(procedures[report['group']](probe))
    require(tuple(stage['case'] for stage in report['provider_stages']) == CASES[report['group']],
        'Every native route must retain its independent complete provider stage.')
    from collections import Counter
    require(dict(Counter(row['command'] for row in report['menu_events'])) == COMMANDS[report['group']],
        'The complete registered native menu dispatch set did not execute.')
    report['source_modules'] = admission.source_module_proof(context,
        (name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')))
    final = admission.source_checkout(ROOT / 'src', report['source_commit'])
    require(final['tree'] == context['tree'] and final['inventory'] == context['inventory'],
        'The actual native route changed its admitted source checkout.')
    report['status'] = 'PASS'


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--group', choices=tuple(CASES), required=True)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=240)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', group=args.group, language=args.language, source_commit=args.source_commit,
        checks=[], cases=[], keyboard_events=[], menu_events=[], provider_stages=[],
        nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_review='NOT_RUN', human_listening='NOT_RUN',
        language_quality='NOT_RUN', engine_qualification='NOT_RUN', application_build='NOT_RUN', application_install='NOT_RUN')
    stopped = Event()
    def save():
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    def watchdog():
        if not stopped.wait(max(1, args.timeout) + 30):
            report.update(status='FAIL', error='The finite native watchdog expired; partial evidence retained.')
            save()
            print(json.dumps(report, ensure_ascii=True), flush=True)
            os._exit(124)
    Thread(target=watchdog, name='remaining-dialog-native-watchdog', daemon=True).start()
    try:
        execute(report, args.timeout)
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    finally:
        stopped.set()
    save()
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
