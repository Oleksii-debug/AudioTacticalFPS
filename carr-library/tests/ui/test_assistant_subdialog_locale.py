"""Actual nested assistant handlers with finite EN/UK native-widget seams.

No GUI/native/model qualification is claimed. The real template store, plan,
export writer, and existing deterministic borrowed-executor fixture are used.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.schedule_model import ScheduleView
from carr_library.research.export_file import ExportReceipt
from carr_library.ui import assistant_schedule, assistant_templates
from tests.assistant.test_workflow_template_handlers import Executor, Sizer, Widget


class NativeWidgets:
    """Only widgets/event delivery are finite; product handlers stay real."""
    def __init__(self, language):
        self.language = language
        self.in_worker = False
        self.controls, self.dialogs, self.pickers, self.messages, self.deliveries = [], [], [], [], []
        self.on_show = lambda dialog: None
        self.before_picker = lambda: None
        self.next_name = 'Close {name} & literal'
        self.next_path = ''
        names = ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                 'ALL', 'EXPAND', 'LB_EXTENDED', 'LB_SINGLE', 'TE_MULTILINE',
                 'TE_READONLY', 'EVT_BUTTON', 'EVT_CLOSE', 'EVT_LISTBOX',
                 'ID_OK', 'ID_CANCEL', 'ID_CLOSE', 'ID_ANY', 'OK', 'ICON_ERROR',
                 'YES_NO', 'NO_DEFAULT', 'ICON_QUESTION', 'YES', 'NO',
                 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'FD_SAVE')
        self.wx = wx = SimpleNamespace(**{name: 1 << index for index, name in enumerate(names)})
        self.picker_result, self.message_result = wx.ID_OK, wx.YES
        scene = self

        class Control(Widget):
            kind = 'control'
            def __init__(self, parent=None, *args, **kwargs):
                assert not scene.in_worker, 'A native widget was created from the borrowed worker.'
                super().__init__(parent, *args, **kwargs)
                self.parent, self.children = parent, []
                self.title = kwargs.get('title', '')
                self.identity = kwargs.get('id', wx.ID_ANY)
                self.selection, self.modal_result = -1, None
                self.destroyed, self.modal = False, False
                if hasattr(parent, 'children'):
                    parent.children.append(self)
                scene.controls.append(self)
                if self.kind == 'dialog':
                    scene.dialogs.append(self)
            def SetLabel(self, value): self.label = value
            def GetLabel(self): return self.label
            def GetParent(self):
                assert not scene.in_worker, 'A worker reread the owning native language.'
                return self.parent
            def GetSelection(self): return self.selection
            def SetSelection(self, index): self.selection = index
            def SetEscapeId(self, identity): self.escape_id = identity
            def FindWindow(self, identity):
                return next((item for item in self.children if item.identity == identity), None)
            def IsModal(self): return self.modal
            def EndModal(self, identity): self.modal_result, self.modal = identity, False
            def ShowModal(self):
                self.modal = True
                scene.on_show(self)
                return self.modal_result if self.modal_result is not None else wx.ID_CANCEL

        for public, kind in (('Dialog', 'dialog'), ('StaticText', 'label'), ('TextCtrl', 'text'),
                             ('Button', 'button'), ('ListBox', 'list')):
            setattr(wx, public, type(public, (Control,), {'kind': kind}))

        class Picker(Control):
            kind = 'picker'
            mode = None
            def __init__(self, parent, *args, **kwargs):
                if self.mode == 'text':
                    message, title, value = args
                    super().__init__(parent, value=value, title=title)
                    self.message = message
                else:
                    super().__init__(parent, title=args[0], **kwargs)
                    self.message = None
                self.kwargs = kwargs
                for identity, label in ((wx.ID_OK, 'Original OK'), (wx.ID_CANCEL, 'Original Cancel')):
                    wx.Button(self, id=identity, label=label)
                scene.pickers.append(self)
            def ShowModal(self):
                assert not scene.in_worker
                scene.before_picker()
                return scene.picker_result
            def GetValue(self): return scene.next_name
            def GetPath(self): return scene.next_path

        wx.TextEntryDialog = type('TextEntryDialog', (Picker,), {'mode': 'text'})
        wx.FileDialog = type('FileDialog', (Picker,), {'mode': 'file'})
        wx.BoxSizer = Sizer
        wx.CallAfter = lambda callback, *args: scene.deliveries.append((callback, args))
        def message_box(message, caption, style, parent):
            assert not scene.in_worker
            scene.messages.append((message, caption, style, parent))
            return scene.message_result
        wx.MessageBox = message_box

        class Owner:
            @property
            def ui_language(self):
                assert not scene.in_worker, 'A worker read mutable UI language.'
                return scene.language
        self.owner = Owner()
        self.parent = Control(self.owner)

    def press(self, control):
        control.bindings[self.wx.EVT_BUTTON](None)

    def children(self, dialog, kind):
        return [item for item in dialog.children if item.kind == kind]

    def drain(self):
        while self.deliveries:
            callback, args = self.deliveries.pop(0)
            callback(*args)


@pytest.fixture
def native_widgets(monkeypatch, language):
    scene = NativeWidgets(language)
    monkeypatch.setitem(sys.modules, 'wx', scene.wx)
    return scene


class TemplateScene:
    def __init__(self, root, widgets):
        self.widgets = widgets
        self.app, self.executor, self.active = LibraryApp(root), Executor(), True
        self.service = AssistantService(self.app)
        self.store = self.service.workflow_templates()
        self.plan = Plan(Scope(), (Step('library.list'),))
        self.dialog = assistant_templates.create_templates_dialog(
            widgets.parent, self.service, executor=self.executor, is_current=lambda: self.active,
            current_plan=self.plan, wx_module=widgets.wx)
        self.controls, self.handlers = self.dialog.template_controls, self.dialog.template_handlers

    def finish(self):
        self.widgets.in_worker = True
        try:
            self.executor.complete()
        finally:
            self.widgets.in_worker = False
        self.widgets.drain()

    def select(self, *indexes):
        self.controls['rows'].selections = indexes


@pytest.fixture
def templates(tmp_path, native_widgets):
    native_widgets.next_path = str(tmp_path / 'Close-{literal}-template.json')
    value = TemplateScene(tmp_path / 'library', native_widgets)
    try:
        yield value
    finally:
        value.handlers['close']()
        value.dialog.Destroy()


def selected_language(language, english, ukrainian):
    return ukrainian if language == 'uk' else english


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_schedule_time_keeps_exact_json_hash_and_utc_result(native_widgets, language):
    scene = native_widgets
    plan = {'summary': 'Cancel {name} & literal', 'scope': {'document_ids': ['Close']},
            'steps': [{'tool': 'library.list', 'input': {'path': r'C:\Close\literal.json'}}]}
    original = json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False)
    digest = 'a' * 64
    def review(dialog):
        assert dialog.title == selected_language(language, 'Schedule this exact reviewed plan',
                                                 'Запланувати саме цей переглянутий план')
        assert dialog.ui_language == language
        fields = scene.children(dialog, 'text')
        assert fields[0].GetValue() == original and fields[1].GetValue() == digest
        assert fields[0].GetName() == selected_language(language, 'Exact reviewed plan and scope',
                                                       'Точний переглянутий план і межі дозволів')
        fields[2].ChangeValue('2030-01-02T03:04:05Z')
        fields[3].ChangeValue('3600')
        # The captured dialog language remains stable across a parent setting change.
        scene.language = 'en' if language == 'uk' else 'uk'
        button = dialog.FindWindow(scene.wx.ID_OK)
        assert button.GetLabel() == selected_language(language, 'Save time only', 'Лише зберегти час')
        assert button.GetName() == button.GetLabel()
        scene.press(button)
    scene.on_show = review
    value = assistant_schedule.choose_time(scene.parent, plan, digest)
    assert value == (datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc), 3600)
    assert json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) == original
    assert scene.dialogs[-1].destroyed and not scene.messages


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_schedule_time_cancel_preserves_no_result_and_destroys(native_widgets, language):
    scene = native_widgets
    def review(dialog):
        button = dialog.FindWindow(scene.wx.ID_CANCEL)
        assert button.GetLabel() == selected_language(language, 'Cancel', 'Скасувати')
        assert dialog.escape_id == scene.wx.ID_CANCEL
        scene.press(button)
    scene.on_show = review
    assert assistant_schedule.choose_time(scene.parent, {'literal': 'Cancel'}, 'b' * 64) is None
    assert scene.dialogs[-1].destroyed and not scene.messages


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['owned_allowance', 'raw_backend_collision'])
def test_schedule_validation_localizes_owned_error_but_preserves_raw_backend(
        native_widgets, language, kind, monkeypatch):
    scene = native_widgets
    if kind == 'raw_backend_collision':
        def backend(value):
            raise ValueError('Cancel')
        monkeypatch.setattr(assistant_schedule, 'utc', backend)
    def review(dialog):
        fields = scene.children(dialog, 'text')
        fields[2].ChangeValue('2030-01-02T03:04:05+00:00')
        fields[3].ChangeValue('0' if kind == 'owned_allowance' else '3600')
        scene.press(dialog.FindWindow(scene.wx.ID_OK))
        assert dialog.modal_result is None
        message, caption, _, owner = scene.messages[-1]
        assert owner is dialog
        assert caption == selected_language(language, 'Schedule time needs review', 'Перевірте час запуску')
        if kind == 'raw_backend_collision':
            assert message == 'Cancel'
        else:
            assert message == selected_language(language, 'Choose a start-window allowance from one second to one day.',
                                                'Виберіть допустиме вікно запуску від однієї секунди до однієї доби.')
        scene.press(dialog.FindWindow(scene.wx.ID_CANCEL))
    scene.on_show = review
    assert assistant_schedule.choose_time(scene.parent, {'literal': 'Close'}, 'c' * 64) is None
    assert scene.dialogs[-1].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('action', ['arm', 'disable', 'refused_arm'])
def test_schedule_review_preserves_raw_state_message_and_exact_action(native_widgets, language, action):
    scene = native_widgets
    view = ScheduleView(id='Close {id}', due='2030-01-02T03:04:05+00:00', expires='2030-01-02T04:04:05+00:00',
        plan_sha256='d' * 64, schedule_sha256='e' * 64,
        state='attention' if action == 'disable' else 'pending', job_status='queued',
        message='Close review', local_binding_valid=action != 'refused_arm')
    plan = {'summary': 'Cancel', 'scope': {'literal': 'Close {id}'}, 'steps': []}
    original = assistant_schedule.plan_text(plan)
    def review(dialog):
        assert dialog.title == selected_language(language, 'Local schedules — foreground arming',
                                                 'Локальний розклад — запуск у відкритому вікні')
        choices, = scene.children(dialog, 'list')
        detail, = scene.children(dialog, 'text')
        assert view.id in choices.choices[0] and view.state in choices.choices[0] and view.due in choices.choices[0]
        assert selected_language(language, 'armed in this window',
                                 'автоматичний запуск у цьому вікні дозволено') in choices.choices[0]
        assert detail.GetValue().endswith(view.message + '\n\n' + original)
        for literal in (view.id, view.state, view.job_status, view.due, view.expires, view.plan_sha256, view.schedule_sha256):
            assert literal in detail.GetValue()
        arm, disable, close = scene.children(dialog, 'button')
        assert arm.IsEnabled() == (view.state == 'pending' and view.local_binding_valid)
        assert disable.IsEnabled()
        if action == 'refused_arm':
            scene.press(arm)
            assert dialog.modal_result is None
            scene.press(close)
        else:
            scene.press(arm if action == 'arm' else disable)
    scene.on_show = review
    value = assistant_schedule.choose_schedule(scene.parent, [(view, plan)], armed=(view.id,))
    assert value == (None if action == 'refused_arm' else (action, view.id, view.schedule_sha256))
    assert scene.dialogs[-1].destroyed and assistant_schedule.plan_text(plan) == original


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['empty', 'oversize'])
def test_schedule_owned_refusal_is_localized_without_changing_default_api(native_widgets, language, kind):
    scene = native_widgets
    if kind == 'empty':
        with pytest.raises(ValueError) as caught:
            assistant_schedule.choose_schedule(scene.parent, ())
        assert str(caught.value) == selected_language(language,
            'No local schedules have been saved. Preview a plan, then choose Schedule reviewed plan.',
            'Локальних розкладів ще немає. Виберіть «Переглянути план», а потім заплануйте переглянутий план.')
    else:
        plan = {'summary': 'x' * (assistant_schedule.MAX_REVIEW_CHARACTERS + 1)}
        with pytest.raises(ValueError, match='review allowance'):
            assistant_schedule.plan_text(plan)
        with pytest.raises(ValueError) as caught:
            assistant_schedule.choose_time(scene.parent, plan, 'f' * 64)
        assert str(caught.value) == selected_language(language,
            'This plan exceeds the native review allowance. Review it with the existing assistant CLI.',
            'Цей план завеликий для перегляду в цьому вікні. Перегляньте його через наявний інтерфейс командного рядка помічника.')
    assert scene.dialogs == []


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_templates_capture_owner_language_before_worker_and_keep_raw_errors(templates, language, monkeypatch):
    e, w = templates, templates.widgets
    assert e.dialog.title == selected_language(language, 'Saved workflow templates', 'Шаблони робочих процесів')
    assert e.dialog.ui_language == language
    button = e.controls['buttons']['load']
    assert button.GetLabel() == selected_language(language, '&Load selected as draft', 'Завантажити вибране як чернетку (&L)')
    assert button.GetName() == selected_language(language, 'Load selected as draft', 'Завантажити вибране як чернетку')
    assert e.controls['status'].GetName() == selected_language(language, 'Workflow template status and review',
                                                             'Стан і перегляд шаблонів робочих процесів')
    w.language = 'en' if language == 'uk' else 'uk'
    e.finish()
    assert e.controls['status'].GetValue() == selected_language(language,
        '0 saved workflows. Loading does not execute or approve a plan.',
        'Збережених робочих процесів: 0. Завантаження не виконує й не погоджує план.')
    def failed(self, *, cancelled):
        assert w.in_worker and self.root == e.store.root
        raise OSError('&Close')
    monkeypatch.setattr(type(e.store), 'list', failed)
    e.handlers['refresh']()
    e.finish()
    assert e.controls['status'].GetValue() == '&Close'
    assert e.service.jobs() == () and not e.executor.shutdowns


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_template_loading_preserves_literal_batch_and_never_grants_permissions(templates, language):
    e = templates
    first = e.store.save('A Close {first}', e.plan)
    second = e.store.save('B Cancel & second', Plan(Scope(), (Step('library.list'), Step('library.list'))))
    e.finish()
    assert e.controls['rows'].choices == [
        selected_language(language, 'A Close {first}; revision 1; 1 steps', 'A Close {first}; версія 1; кроків: 1'),
        selected_language(language, 'B Cancel & second; revision 1; 2 steps', 'B Cancel & second; версія 1; кроків: 2')]
    e.select(1, 0)
    e.handlers['load']()
    assert e.dialog.template_result is None and e.service.jobs() == ()
    e.finish()
    draft = json.loads(e.dialog.template_result)
    assert draft['summary'] == first.name + '\n' + second.name
    assert draft['steps'] == first.draft['steps'] + second.draft['steps']
    assert 'scope' not in draft and e.service.jobs() == ()
    assert e.store.get(first.id) == first and e.store.get(second.id) == second
    assert not e.executor.shutdowns


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_template_save_localizes_native_picker_and_preserves_literal_name(templates, language):
    e, w = templates, templates.widgets
    e.finish()
    e.handlers['save']()
    picker = w.pickers[-1]
    assert picker.message == selected_language(language, 'Workflow name (1 to 120 characters)',
                                               'Назва робочого процесу (від 1 до 120 символів)')
    assert picker.title == selected_language(language, 'Save workflow template', 'Зберегти шаблон робочого процесу')
    assert picker.FindWindow(w.wx.ID_OK).GetName() == selected_language(language, 'OK', 'Гаразд')
    assert picker.FindWindow(w.wx.ID_CANCEL).GetName() == selected_language(language, 'Cancel', 'Скасувати')
    assert picker.destroyed and e.store.list() == () and e.service.jobs() == ()
    e.finish()
    e.finish()
    saved, = e.store.list()
    assert saved.name == w.next_name
    assert 'scope' not in saved.to_dict()['draft'] and e.service.jobs() == ()
    assert saved.name in e.controls['status'].GetValue()
    assert selected_language(language, 'Saved ', 'Збережено ') in e.controls['status'].GetValue()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('operation', ['rename', 'import', 'export', 'remove', 'cancel'])
def test_template_native_actions_keep_names_paths_exports_and_exact_receipts(
        templates, language, operation, monkeypatch):
    e, w = templates, templates.widgets
    saved = e.store.save('Close {literal} & original', e.plan)
    e.finish()
    e.select(0)
    if operation == 'rename':
        e.handlers['rename']()
        assert w.pickers[-1].title == selected_language(language, 'Rename workflow template',
                                                       'Перейменувати шаблон робочого процесу')
        e.finish()
        e.finish()
        updated = e.store.get(saved.id)
        assert updated.name == w.next_name and updated.draft == saved.draft
        assert w.next_name in e.controls['status'].GetValue()
    elif operation == 'import':
        path = Path(w.next_path)
        path.write_text(e.store.export_json(saved), encoding='utf-8')
        original = path.read_bytes()
        e.handlers['import']()
        picker = w.pickers[-1]
        assert picker.title == selected_language(language, 'Import a workflow as a new template',
                                                 'Імпортувати робочий процес як новий шаблон')
        assert picker.kwargs['defaultFile'] == 'workflow-template.json'
        assert picker.kwargs['wildcard'] == 'JSON (*.json)|*.json'
        e.finish()
        assert w.pickers[-1].title == selected_language(language, 'Name imported workflow template',
                                                       'Назва імпортованого шаблону робочого процесу')
        assert len(e.store.list()) == 1
        e.finish()
        e.finish()
        added = next(row for row in e.store.list() if row.id != saved.id)
        assert added.name == w.next_name and added.draft == saved.draft
        assert path.read_bytes() == original and e.store.get(saved.id) == saved
    elif operation == 'export':
        actual = assistant_templates.write_export
        def with_literal_cleanup(path, payload, **kwargs):
            receipt = actual(path, payload, **kwargs)
            return ExportReceipt(receipt.path, '&Close')
        monkeypatch.setattr(assistant_templates, 'write_export', with_literal_cleanup)
        e.handlers['export']()
        assert w.pickers[-1].title == selected_language(language, 'Export workflow template',
                                                       'Експортувати шаблон робочого процесу')
        assert not Path(w.next_path).exists()
        e.finish()
        assert json.loads(Path(w.next_path).read_bytes()) == saved.to_dict()
        status = e.controls['status'].GetValue()
        assert status.startswith(selected_language(language, 'Exported ', 'Експортовано '))
        assert saved.name in status and status.endswith(' &Close')
        assert e.store.get(saved.id) == saved
    elif operation == 'remove':
        w.message_result = w.wx.NO
        e.handlers['remove']()
        message, caption, _, owner = w.messages[-1]
        assert saved.name in message and owner is e.dialog
        assert caption == selected_language(language, 'Remove workflow template', 'Видалити шаблон робочого процесу')
        assert not e.executor.pending and e.store.get(saved.id) == saved
        w.message_result = w.wx.YES
        e.handlers['remove']()
        e.finish()
        e.finish()
        assert e.store.list() == ()
    else:
        w.picker_result = w.wx.ID_CANCEL
        e.handlers['rename']()
        assert w.pickers[-1].destroyed
        assert not e.executor.pending and e.store.get(saved.id) == saved
    assert e.service.jobs() == () and not e.executor.shutdowns


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['selection', 'changed'])
def test_template_owned_refusals_remain_localized_and_do_not_mutate(templates, language, kind):
    e = templates
    saved = e.store.save('Original {literal}', e.plan)
    e.finish()
    if kind == 'selection':
        e.handlers['load']()
        assert e.controls['status'].GetValue() == selected_language(language,
            'Select one or more saved workflows.', 'Виберіть один або кілька збережених робочих процесів.')
        assert e.store.get(saved.id) == saved and not e.executor.pending
    else:
        e.select(0)
        e.handlers['load']()
        updated = e.store.save('Changed elsewhere', saved.draft, previous=saved)
        e.finish()
        assert e.controls['status'].GetValue() == selected_language(language,
            'A selected workflow changed. Refresh and review it again.',
            'Вибраний робочий процес змінився. Оновіть список і перегляньте його знову.')
        assert e.store.get(saved.id) == updated and e.dialog.template_result is None
    assert e.service.jobs() == ()
