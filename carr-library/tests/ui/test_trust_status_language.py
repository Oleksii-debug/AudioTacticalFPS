"""Headless presentation contracts; native Windows controls are checked separately."""
from copy import deepcopy
import importlib.util
from pathlib import Path
from string import Formatter
import sys
import threading
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.security.controller import TrustController
from carr_library.ui.studio_dialog_language import dialog_translator


@pytest.fixture
def ui(monkeypatch):
    """Run the actual UI module with explicit, synthetic native controls."""
    state = SimpleNamespace(created=[], modal_results=[], on_show=None, path='', focus=None)

    class Window:
        def __init__(self, parent=None, *args, **kwargs):
            self.parent = parent
            self.children = []
            self.identifier = args[0] if args and isinstance(args[0], int) else -1
            self.title = kwargs.get('title', args[0] if args and isinstance(args[0], str) else '')
            self.label = kwargs.get('label', '')
            self.name = ''
            self.value = kwargs.get('value', '')
            self.style = kwargs.get('style', 0)
            self.wildcard = kwargs.get('wildcard')
            self.enabled = True
            self.destroyed = False
            self.bindings = {}
            self.ended = None
            state.created.append(self)
            if hasattr(parent, 'children'):
                parent.children.append(self)

        def GetParent(self):
            return self.parent

        def SetName(self, value):
            self.name = value

        def SetLabel(self, value):
            self.label = value

        def SetValue(self, value):
            self.value = value

        def GetValue(self):
            return self.value

        def Enable(self, value=True):
            self.enabled = value

        def Disable(self):
            self.enabled = False

        def Bind(self, event, callback, *args):
            self.bindings[event] = callback

        def SetSizer(self, value):
            self.sizer = value

        def SetFocus(self):
            state.focus = self

        def IsShown(self):
            return not self.destroyed

        def IsEnabled(self):
            return self.enabled

        def ShowModal(self):
            if state.on_show is not None:
                state.on_show(self)
            return state.modal_results.pop(0) if state.modal_results else 5101

        def EndModal(self, result):
            self.ended = result

        def GetPath(self):
            return state.path

        def Destroy(self):
            self.destroyed = True

        def FindWindow(self, identifier):
            return next(item for item in self.children if item.identifier == identifier)

        def CreateStdDialogButtonSizer(self, flags):
            Button(self, 5100, label='OK')
            Button(self, 5101, label='Cancel')
            return Sizer(flags)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.Destroy()

    class Dialog(Window):
        pass

    class StaticText(Window):
        pass

    class TextCtrl(Window):
        pass

    class Button(Window):
        pass

    class CheckBox(Window):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.value = False

    class Sizer:
        def __init__(self, *args):
            self.children = []
        def Add(self, item, *args):
            self.children.append(item)

    wx = ModuleType('wx')
    for name, value in dict(Dialog=Dialog, TextCtrl=TextCtrl, StaticText=StaticText, Button=Button,
                           CheckBox=CheckBox, FileDialog=Dialog, DirDialog=Dialog,
                           BoxSizer=Sizer, Window=SimpleNamespace(FindFocus=lambda: state.focus)).items():
        setattr(wx, name, value)
    for number, name in enumerate(('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'TE_MULTILINE',
                                  'TE_READONLY', 'VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL',
                                  'ALIGN_RIGHT', 'FD_OPEN', 'FD_FILE_MUST_EXIST', 'OK', 'CANCEL')):
        setattr(wx, name, 1 << number)
    wx.ID_OK, wx.ID_CANCEL, wx.ID_ANY = 5100, 5101, -1
    wx.EVT_CHECKBOX, wx.EVT_BUTTON, wx.EVT_MENU = 'checkbox', 'button', 'menu'
    monkeypatch.setitem(sys.modules, 'wx', wx)
    package = importlib.util.find_spec('carr_library.ui')
    path = Path(package.origin).with_name('trust_status.py')
    spec = importlib.util.spec_from_file_location('carr_library.ui._trust_language_contract', path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return SimpleNamespace(module=module, wx=wx, state=state)


def frame(language):
    return SimpleNamespace(ui_language=language, children=[], cancel_event=threading.Event(),
                           run_job=Mock(), report=Mock())


def controller():
    return SimpleNamespace(entitlement=object(), refresh=object(), updates=object(),
        status_text=Mock(return_value='Original {owner} & status'),
        preview_file=Mock(), check_renewal=Mock(return_value='Completed {renewal}'),
        check_repository=Mock(), import_review=Mock(), download_review=Mock())


def release():
    return SimpleNamespace(product='Product {id}', channel='stable', version='1.{version}',
        build=2, source_commit='a' * 40, data_schema=6, target='Package {original}.zip',
        length=1234, sha256='b' * 64, notes='No expiry\nOriginal {notes} & умови.')


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_permission_controls_localize_but_require_explicit_acceptance(ui, language):
    host = frame(language)
    nested = SimpleNamespace(GetParent=lambda: host)
    review = SimpleNamespace(description='Product: {raw}\nExact owner terms & умови.')
    dialog = ui.module.GrantReviewDialog(nested, review)
    assert dialog.title == ('Перегляд підписаного дозволу' if language == 'uk' else 'Review signed permission')
    assert dialog.text.name == ('Підписаний дозвіл та умови власника'
        if language == 'uk' else 'Signed permission and owner terms')
    assert dialog.text.value == review.description
    assert isinstance(dialog.children[0], ui.wx.StaticText)
    assert dialog.children[0].label == dialog.text.name and dialog.children[1] is dialog.text
    assert dialog.text.style == ui.wx.TE_MULTILINE | ui.wx.TE_READONLY
    assert dialog.review is review and ui.state.focus is dialog.text
    assert not dialog.accepted.GetValue() and not dialog.import_button.enabled
    assert dialog.import_button.label == ('Імпортувати цей підписаний дозвіл'
        if language == 'uk' else 'Import this signed permission')
    for accepted in (True, False):
        dialog.accepted.SetValue(accepted)
        dialog.accepted.bindings[ui.wx.EVT_CHECKBOX](None)
        assert dialog.import_button.enabled is accepted
    assert dialog.FindWindow(ui.wx.ID_CANCEL).label == ('Скасувати' if language == 'uk' else 'Cancel')


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_private_status_is_localized_without_creating_a_managed_authority(ui, language):
    host = frame(language)
    actual = TrustController()
    dialog = ui.module.TrustStatusDialog(host, actual)
    assert dialog.title == ('Ліцензія й підписані оновлення' if language == 'uk' else 'License and signed updates')
    assert dialog.text.name == ('Стан ліцензії й оновлень' if language == 'uk' else 'License and update status')
    assert isinstance(dialog.children[0], ui.wx.StaticText)
    assert dialog.children[0].label == dialog.text.name and dialog.children[1] is dialog.text
    assert dialog.text.value.startswith('Приватна безстрокова версія.' if language == 'uk'
                                       else 'Private perpetual installation.')
    assert dialog.text.style == ui.wx.TE_MULTILINE | ui.wx.TE_READONLY
    assert not dialog.buttons and actual.entitlement is actual.refresh is actual.updates is None
    assert dialog.FindWindow(ui.wx.ID_CANCEL).label == ('Закрити' if language == 'uk' else 'Close')


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('prepared', [False, True])
def test_managed_dialog_does_not_read_the_vault_on_the_ui_thread(ui, language, prepared):
    host, authority = frame(language), controller()
    status = 'Original {verified} & text' if prepared else None
    dialog = ui.module.TrustStatusDialog(host, authority, status_text=status)
    authority.status_text.assert_not_called()
    if prepared:
        assert dialog.text.value == status
    else:
        assert dialog.text.value == ('Виберіть «Оновити стан ліцензії», щоб перевірити збережений дозвіл.'
            if language == 'uk' else 'Choose Refresh license status to verify the saved permission.')
    expected = (['Оновити стан ліцензії', 'Імпортувати файл підписаного дозволу',
                 'Перевірити поновлення зараз', 'Перевірити автономне сховище оновлень']
        if language == 'uk' else ['Refresh license status', 'Import signed permission file',
                                 'Check renewal now', 'Check offline update repository'])
    assert [item.label for item in dialog.buttons] == expected
    assert [item.name for item in dialog.buttons] == expected


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_status_read_stays_in_the_existing_job_and_returns_exact_snapshot(ui, monkeypatch, language):
    host, authority = frame(language), controller()
    display = Mock()
    monkeypatch.setattr(ui.module, '_display_status', display)
    ui.module._read_status(host, authority)
    authority.status_text.assert_not_called()
    label, work = host.run_job.call_args.args
    assert label == ('Читання стану підписаного клієнта' if language == 'uk' else 'Read signed client status')
    value = work()
    translator = authority.status_text.call_args.kwargs['translate']
    assert translator('No expiry') == ('Без обмеження строку' if language == 'uk' else 'No expiry')
    host.run_job.call_args.kwargs['done'](value)
    display.assert_called_once_with(host, authority, 'Original {owner} & status')
    host.run_job.call_args.kwargs['failed'](ValueError('PRIVATE diagnostic'))
    assert 'PRIVATE' not in host.report.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [False, True])
def test_permission_picker_keeps_cancel_filter_and_exact_file(ui, monkeypatch, language, accepted):
    host, authority = frame(language), controller()
    dialog = ui.module.TrustStatusDialog(host, authority)
    ui.state.path = str(Path('Permission {owner} & дані.json'))
    ui.state.modal_results = [ui.wx.ID_OK if accepted else ui.wx.ID_CANCEL]
    show = Mock()
    monkeypatch.setattr(ui.module, 'show_permission_review', show)
    dialog.on_import()
    chooser = ui.state.created[-1]
    assert chooser.title == ('Виберіть файл підписаного дозволу'
        if language == 'uk' else 'Choose the signed permission file')
    assert chooser.style == ui.wx.FD_OPEN | ui.wx.FD_FILE_MUST_EXIST
    assert chooser.wildcard.split('|')[1::2] == ['*.json']
    assert chooser.destroyed
    authority.preview_file.assert_not_called()
    if not accepted:
        host.run_job.assert_not_called()
        assert dialog.ended is None
        return
    assert dialog.ended == ui.wx.ID_OK
    label, work = host.run_job.call_args.args
    assert label == ('Перевірка файла підписаного дозволу' if language == 'uk' else 'Verify signed permission file')
    original_review = object()
    authority.preview_file.return_value = original_review
    assert work() is original_review
    assert authority.preview_file.call_args.args == (ui.state.path,)
    assert authority.preview_file.call_args.kwargs['translate']('No expiry') == (
        'Без обмеження строку' if language == 'uk' else 'No expiry')
    host.run_job.call_args.kwargs['done'](original_review)
    show.assert_called_once_with(host, authority, original_review)
    host.run_job.call_args.kwargs['failed'](ValueError('PRIVATE diagnostic'))
    assert 'PRIVATE' not in host.report.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('modal_accepted,checkbox', [(False, False), (False, True), (True, False), (True, True)])
def test_permission_import_requires_both_original_explicit_controls(
        ui, language, modal_accepted, checkbox):
    host, authority = frame(language), controller()
    review = SimpleNamespace(description='Exact {review} & owner terms.')
    ui.state.modal_results = [ui.wx.ID_OK if modal_accepted else ui.wx.ID_CANCEL]
    ui.state.on_show = lambda dialog: dialog.accepted.SetValue(checkbox)
    ui.module.show_permission_review(host, authority, review)
    authority.import_review.assert_not_called()
    if not (modal_accepted and checkbox):
        host.run_job.assert_not_called()
        return
    label, work = host.run_job.call_args.args
    assert label == ('Імпортування переглянутого підписаного дозволу'
        if language == 'uk' else 'Import reviewed signed permission')
    work()
    assert authority.import_review.call_args.args == (review,)
    assert authority.import_review.call_args.kwargs['accepted'] is True
    stopped = authority.import_review.call_args.kwargs['cancelled']
    assert not stopped()
    host.cancel_event.set()
    assert stopped()
    host.run_job.call_args.kwargs['done'](object())
    assert host.report.call_args.args[0].startswith('Переглянутий підписаний дозвіл імпортовано.'
        if language == 'uk' else 'The reviewed signed permission was imported.')
    host.run_job.call_args.kwargs['failed'](ValueError('PRIVATE diagnostic'))
    assert 'PRIVATE' not in host.report.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_manual_renewal_keeps_job_cancellation_and_original_controller(ui, language):
    host, authority = frame(language), controller()
    dialog = ui.module.TrustStatusDialog(host, authority)
    dialog.on_refresh()
    authority.check_renewal.assert_not_called()
    label, work = host.run_job.call_args.args
    assert label == ('Перевірка підписаного поновлення' if language == 'uk' else 'Check signed renewal')
    value = work()
    options = authority.check_renewal.call_args.kwargs
    assert set(options) == {'cancelled', 'translate'} and not options['cancelled']()
    host.cancel_event.set()
    assert options['cancelled']()
    host.run_job.call_args.kwargs['done'](value)
    host.report.assert_called_once_with('Completed {renewal}')
    host.run_job.call_args.kwargs['failed'](ValueError('PRIVATE diagnostic'))
    assert 'PRIVATE' not in host.report.call_args.args[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [False, True])
def test_offline_repository_selection_preserves_path_and_review(ui, monkeypatch, language, accepted):
    host, authority = frame(language), controller()
    dialog = ui.module.TrustStatusDialog(host, authority)
    ui.state.path = str(Path('Repository {owner} & папка'))
    ui.state.modal_results = [ui.wx.ID_OK if accepted else ui.wx.ID_CANCEL]
    show = Mock()
    monkeypatch.setattr(ui.module, 'show_update_review', show)
    dialog.on_update()
    chooser = ui.state.created[-1]
    assert chooser.title == ('Виберіть папку підписаного автономного сховища'
        if language == 'uk' else 'Choose the signed offline repository folder')
    assert chooser.destroyed
    authority.check_repository.assert_not_called()
    if not accepted:
        host.run_job.assert_not_called()
        return
    label, work = host.run_job.call_args.args
    assert label == ('Перевірка підписаного автономного оновлення' if language == 'uk' else 'Check signed offline update')
    chosen = object()
    authority.check_repository.return_value = chosen
    assert work() is chosen
    assert authority.check_repository.call_args.args == (ui.state.path,)
    assert set(authority.check_repository.call_args.kwargs) == {'cancelled'}
    host.run_job.call_args.kwargs['done'](chosen)
    show.assert_called_once_with(host, authority, ui.state.path, chosen)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [False, True])
def test_update_review_keeps_notes_identity_cancel_and_exact_download(ui, language, accepted):
    host, authority = frame(language), controller()
    selected = release()
    before = deepcopy(vars(selected))
    repository = Path('Repository {owner} & exact')
    ui.state.modal_results = [ui.wx.ID_OK if accepted else ui.wx.ID_CANCEL]
    ui.module.show_update_review(host, authority, repository, selected)
    dialog = ui.state.created[0]
    caption, text = ui.state.created[1:3]
    assert isinstance(caption, ui.wx.StaticText) and caption.label == text.name
    assert dialog.children[:2] == [caption, text]
    assert dialog.title == ('Перегляд підписаного оновлення' if language == 'uk' else 'Review signed update')
    assert dialog.destroyed
    assert text.name == ('Відомості про перевірене оновлення' if language == 'uk' else 'Verified update details')
    assert text.style == ui.wx.TE_MULTILINE | ui.wx.TE_READONLY
    assert selected.notes in text.value and selected.sha256 in text.value
    assert 'Product {id}' in text.value and '1.{version}' in text.value
    assert dialog.FindWindow(ui.wx.ID_OK).label == ('Завантажити перевірений пакет'
        if language == 'uk' else 'Download verified package')
    assert dialog.FindWindow(ui.wx.ID_CANCEL).label == ('Скасувати' if language == 'uk' else 'Cancel')
    assert vars(selected) == before
    authority.download_review.assert_not_called()
    if not accepted:
        host.run_job.assert_not_called()
        return
    label, work = host.run_job.call_args.args
    assert label == ('Підготовка пакета підписаного оновлення' if language == 'uk' else 'Prepare signed update package')
    work()
    assert authority.download_review.call_args.args == (repository, selected)
    assert set(authority.download_review.call_args.kwargs) == {'cancelled'}
    target = Path('Prepared {owner} & пакет.zip')
    host.run_job.call_args.kwargs['done'](SimpleNamespace(path=target))
    assert str(target) in host.report.call_args.args[0]
    assert host.report.call_args.args[0].startswith('Перевірений пакет оновлення підготовлено: '
        if language == 'uk' else 'Verified update package prepared: ')


def test_translated_templates_preserve_format_fields_filters_and_unknown_values(ui):
    formatter = Formatter()
    for original, translated in ui.module._UK.items():
        fields = lambda value: sorted((name, spec, conversion)
            for _, name, spec, conversion in formatter.parse(value) if name is not None)
        assert fields(original) == fields(translated), original
        if '|' in original:
            assert original.split('|')[1::2] == translated.split('|')[1::2]
    translate = dialog_translator(frame('uk'), ui.module._UK)
    assert translate('Owner {original} & text') == 'Owner {original} & text'
    assert translate('Target: {target}', target='No expiry {owner}') == 'Цільовий пакет: No expiry {owner}'


def test_canonical_menu_registration_and_command_identity_are_preserved(ui, monkeypatch):
    host = frame('uk')
    item = object()
    menu = SimpleNamespace(Append=Mock(return_value=item))
    bar = SimpleNamespace(GetMenuCount=lambda: 1, GetMenuLabel=lambda index: '&Help',
                          GetMenu=lambda index: menu)
    host.GetMenuBar = lambda: bar
    host.Bind = Mock()
    register = Mock()
    monkeypatch.setattr(ui.module, 'register_menu_command', register)
    ui.module.install_trust_actions(host)
    ui.module.install_trust_actions(host)
    menu.Append.assert_called_once_with(ui.wx.ID_ANY, 'License and signed updates')
    assert register.call_args.args[0] is host and register.call_args.args[2] is item
    assert register.call_args.args[1].command_id == 'delivery.trust_status'
    assert host._trust_actions_installed is True
