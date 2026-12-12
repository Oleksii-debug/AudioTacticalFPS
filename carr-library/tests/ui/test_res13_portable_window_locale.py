"""Portable snapshot presentation contracts, not actual Windows/NVDA evidence."""
from concurrent.futures import Future
from string import Formatter
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from carr_library.ui.portable_sync import (
    InputError, NativePortableSync, PortableSyncController, SCOPE, _Outcome,
    _SYNC_DIALOG_UK, _progress_text, _sync_translator, history_label, inspection_text,
)


TOKEN = 'a' * 64
CHECKSUM = 'b' * 64
LITERAL = 'Snapshot {literal} & Джерело'


@pytest.fixture
def native_doubles(monkeypatch):
    wx = SimpleNamespace(ID_CLOSE=31, EVT_BUTTON=object(), EVT_TEXT=object(),
                         EVT_CLOSE=object(), EVT_WINDOW_DESTROY=object())
    for name in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL',
                 'TE_MULTILINE', 'TE_READONLY', 'EXPAND', 'ALL', 'LEFT',
                 'RIGHT', 'TOP', 'BOTTOM'):
        setattr(wx, name, 1)
    wx.created = []
    wx.focus = None

    class Control:
        def __init__(self, parent, label='', value='', title='', id=-1, **options):
            self.parent, self.label, self.value, self.title = parent, label, value, title
            self.name, self.id, self.enabled, self.destroyed = '', id, True, False
            self.focuses, self.bindings = 0, {}
            wx.created.append(self)
        def GetParent(self): return self.parent
        def SetName(self, value): self.name = value
        def Bind(self, event, handler): self.bindings[event] = handler
        def Enable(self, value): self.enabled = value
        def ChangeValue(self, value): self.value = value
        def SetFocus(self):
            self.focuses += 1
            wx.focus = self
        def HasFocus(self): return wx.focus is self
        def SetMinSize(self, size): pass
        def SetSizer(self, layout): pass
        def SetEscapeId(self, identity): self.escape = identity
        def Destroy(self): self.destroyed = True
        def Show(self): pass
        def Raise(self): pass
        def IsBeingDeleted(self): return self.destroyed

    for name in ('Dialog', 'TextCtrl', 'StaticText', 'Button', 'ListBox', 'CheckBox'):
        setattr(wx, name, Control)
    wx.BoxSizer = wx.GridSizer = lambda *a, **k: SimpleNamespace(Add=lambda *a, **k: None)
    old_focus = Control(None)
    wx.focus = old_focus
    wx.Window = SimpleNamespace(FindFocus=lambda: wx.focus)
    wx.CallAfter = lambda f, *a: f(*a)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx, old_focus


def frame_for(path, language):
    return SimpleNamespace(ui_language=language, _closing=False,
        library=SimpleNamespace(root=path, database=path / 'library.sqlite',
                                assets_dir=path / 'originals'))


@pytest.mark.parametrize('language,title,refresh,token_name,cancel,close', [
    ('en', 'Portable library snapshots', 'Refresh history',
     'Transfer code obtained separately (64 hexadecimal characters)', 'Cancel operation', 'Close'),
    ('uk', 'Переносні знімки бібліотеки', 'Оновити історію',
     'Код перенесення, отриманий окремо (64 шістнадцяткові символи)', 'Скасувати операцію', 'Закрити'),
])
def test_modeless_controls_names_ids_and_focus(native_doubles, tmp_path, language,
                                               title, refresh, token_name, cancel, close):
    wx, old_focus = native_doubles
    root = tmp_path / 'Data {literal} & Україна'
    frame = frame_for(root, language)
    native = NativePortableSync(frame, service=object())
    try:
        assert native.window.title == title
        assert native.window.escape == native.close_button.id == wx.ID_CLOSE
        assert native.refresh_button.name == native.refresh_button.label == refresh
        assert native.token.name == token_name
        assert native.cancel_button.name == native.cancel_button.label == cancel
        assert native.close_button.name == native.close_button.label == close
        assert all(control.name == control.label and control.name for control in
                   (native.browse, native.encrypt, native.parent_button, native.publish_button,
                    native.verify_button, native.restore_button))
        assert not native.cancel_button.enabled and not native.restore_button.enabled
        assert native.verify_button.enabled
        assert all(control.name for control in
                   (native.folder, native.history, native.label, native.destination, native.preview, native.status))
        assert any(str(root) in control.value for control in wx.created)
        assert ('Мережеві' if language == 'uk' else 'No network service') in native.status.value
        native.show()
        assert native.folder.focuses == 1
        # The operation owns a stable locale even if the frame's preference changes.
        frame.ui_language = 'en' if language == 'uk' else 'uk'
        assert _sync_translator(native.window)('Close') == close
    finally:
        native.close_window()
    assert native.window.destroyed and old_focus.focuses == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_exact_history_and_inspection_literals(language):
    tr = _sync_translator(SimpleNamespace(ui_language=language))
    row = dict(id=TOKEN, label=LITERAL, created_at='2026-12-06T00:00:00Z', head=True, encrypted=True)
    label = history_label(row, tr)
    assert LITERAL in label and TOKEN in label and row['created_at'] in label
    assert ('зашифровано' if language == 'uk' else 'encrypted') in label
    receipt = dict(id=TOKEN, token=TOKEN, encrypted=True, libraries=[LITERAL],
                   warnings=['{warning} & raw'], scope='All libraries in the published data folder',
                   schema_version=4, files=17, bytes=12345, backup_checksum=CHECKSUM)
    before = dict(receipt)
    result = inspection_text(receipt, tr)
    assert receipt == before
    for literal in (TOKEN, CHECKSUM, LITERAL, '{warning} & raw', '12345'):
        assert literal in result
    assert ('Зашифровано: Так' if language == 'uk' else 'Encrypted: Yes') in result
    assert ('Попередження та винятки' if language == 'uk' else 'Backup warnings and exclusions') in result
    assert ('Усі бібліотеки в опублікованій папці даних' if language == 'uk'
            else receipt['scope']) in result
    # A provider scope not in the fixed protocol is data, not a translation key.
    receipt['scope'] = LITERAL
    assert LITERAL in inspection_text(receipt, tr)


@pytest.mark.parametrize('message,translated', [
    ('Preparing portable snapshot: 7 of 19 entries.', 'Підготовка переносного знімка: 7 із 19 записів.'),
    ('Checking portable snapshot: 2 of 9 files.', 'Перевірка переносного знімка: 2 із 9 файлів.'),
    ('Publishing checkpoint: 100 of 200 bytes; 3 verified chunks reused.',
     'Публікація контрольної точки: 100 із 200 байтів; повторно використано перевірених блоків: 3.'),
    ('Verifying database, originals, citations and backup identities.',
     'Перевірка бази даних, оригіналів, цитат та ідентичності резервної копії.'),
    ('Checking portable snapshot: 2 of 9 filesX', 'Checking portable snapshot: 2 of 9 filesX'),
    ('Unexpected {secret} & diagnostic', 'Unexpected {secret} & diagnostic'),
])
def test_progress_protocol_is_exact_and_preserves_numbers(message, translated):
    assert _progress_text(message, _sync_translator(SimpleNamespace(ui_language='en'))) == message
    assert _progress_text(message, _sync_translator(SimpleNamespace(ui_language='uk'))) == translated


def test_all_translation_format_fields_match_source():
    formatter = Formatter()
    for source, translation in _SYNC_DIALOG_UK.items():
        fields = lambda value: sorted(field for _, field, _, _ in formatter.parse(value)
                                      if field is not None)
        assert fields(source) == fields(translation), source
        assert translation.strip()


class InlineExecutor:
    def submit(self, worker):
        future = Future()
        future.set_result(worker())
        return future
    def shutdown(self, **kwargs): pass


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_controller_uses_locale_without_changing_token_paths_or_authority(tmp_path, language):
    root, folder, destination = (tmp_path / name for name in ('open', 'snapshots', 'new {literal} & Дані'))
    root.mkdir()
    folder.mkdir()
    frame = frame_for(root, language)
    view = Mock()
    service = Mock()
    service.list.return_value = [dict(id=TOKEN, head=True, encrypted=False, label=LITERAL)]
    service.publish.return_value = dict(id=TOKEN, token=TOKEN, head=TOKEN, encrypted=False,
                                       scope='All libraries in this data folder', message=LITERAL)
    service.inspect.return_value = dict(id=TOKEN, token=TOKEN, encrypted=False,
        verified=True, restore_mode='new-folder-only', libraries=[LITERAL], warnings=['{warning}'],
        backup_checksum=CHECKSUM, scope='All libraries in the published data folder')
    service.restore.return_value = dict(id=TOKEN, token=TOKEN, verified=True,
                                       destination=str(destination), message=LITERAL)
    controller = PortableSyncController(frame, view, service=service, executor=InlineExecutor(),
                                        dispatch=lambda f, *a: f(*a))
    try:
        controller.refresh(folder)
        assert controller.expected_head == TOKEN and controller.inspection is None
        assert TOKEN in view.show_history.call_args.args[0][0]
        controller.publish(folder, LITERAL, confirmed=True)
        assert service.publish.call_args.args[:3] == (folder, LITERAL, TOKEN)
        published = view.show_preview.call_args.args[0]
        assert TOKEN in published and LITERAL in published
        assert ('Код перенесення:' if language == 'uk' else 'Transfer code:') in published
        controller.verify(folder, TOKEN)
        assert controller.inspected_input == (folder, TOKEN)
        assert service.inspect.call_args.args == (folder, TOKEN)
        assert view.show_preview.call_args.kwargs['verified'] is True
        preview = controller.restore_preview(folder, TOKEN, destination)
        assert str(destination) in preview and CHECKSUM in preview
        assert ('Призначення відновлення:' if language == 'uk' else 'Restore destination:') in preview
        controller.restore(folder, TOKEN, destination, confirmed=True)
        assert service.restore.call_args.args == (folder, TOKEN, destination)
        result = view.show_preview.call_args.args[0]
        assert str(destination) in result and TOKEN in result and LITERAL in result
        assert view.show_preview.call_args.kwargs['verified'] is False
        assert frame.library.root == root
    finally:
        controller.dispose()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_fixed_errors_and_partial_recovery_keep_secret_out(tmp_path, language):
    view = Mock()
    controller = PortableSyncController(frame_for(tmp_path, language), view, service=Mock(),
                                        executor=InlineExecutor(), dispatch=lambda f, *a: f(*a))
    try:
        controller._error(InputError('Enter the snapshot folder.'))
        assert view.report.call_args.args[0] == ('Введіть папку знімків.' if language == 'uk'
                                                else 'Enter the snapshot folder.')
        controller._error(PermissionError('synthetic-secret {literal}'))
        assert 'synthetic-secret' not in view.report.call_args.args[0]
        recovery = dict(kind='published', receipt=dict(id=TOKEN, token=TOKEN, head=TOKEN))
        controller._complete(controller.epoch, 'publish', _Outcome(recovery=recovery), Mock())
        assert TOKEN in view.show_preview.call_args.args[0]
        assert ('Код перенесення:' if language == 'uk' else 'Transfer code:') in view.show_preview.call_args.args[0]
        assert view.show_preview.call_args.kwargs['verified'] is False
    finally:
        controller.dispose()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('prefix', ['Snapshot published.', 'Restore completed and verified.'])
def test_receipt_templates_do_not_collide_with_shared_translator_parameter(language, prefix):
    tr = _sync_translator(SimpleNamespace(ui_language=language))
    template, = (key for key in _SYNC_DIALOG_UK if key.startswith(prefix) and '{token}' in key)
    literal = 'raw {receipt_message} & Україна'
    values = dict(token=TOKEN, snapshot=TOKEN, encrypted='Yes', scope=LITERAL,
                  destination=LITERAL, receipt_message=literal)
    result = tr(template, **values)
    assert TOKEN in result and result.endswith(literal)
    assert 'raw {receipt_message} & Україна' in result
