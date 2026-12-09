"""Source-level native-dialog doubles; not Windows or actual NVDA evidence."""
from types import SimpleNamespace
import sys

import pytest

from carr_library.ui.portable_sync import NativeSyncDialogs


@pytest.fixture
def native(monkeypatch):
    wx = SimpleNamespace(ID_OK=1, ID_CANCEL=2, ID_YES=3, ID_NO=4,
                         OK=1, CANCEL=2, YES_NO=4, NO_DEFAULT=8, ICON_QUESTION=16,
                         ICON_INFORMATION=32, TE_PASSWORD=64, VERTICAL=0, EXPAND=0,
                         ALL=0, LEFT=0, TOP=0, ALIGN_RIGHT=0)
    wx.dialogs, wx.messages, wx.steps = [], [], []

    class Control:
        def __init__(self, parent, label='', style=0):
            self.label, self.name, self.value, self.style = label, '', '', style
            self.focuses = 0
        def SetName(self, value): self.name = value
        def SetLabel(self, value): self.label = value
        def SetFocus(self): self.focuses += 1
        def GetValue(self): return self.value
        def ChangeValue(self, value): self.value = value
        def Wrap(self, width): pass

    class Dialog:
        def __init__(self, parent, title, size=None):
            self.parent, self.title = parent, title
            self.fields, self.labels, self.destroyed = [], [], False
            self.stock = {wx.ID_OK: Control(self, 'OK'), wx.ID_CANCEL: Control(self, 'Cancel')}
            self.yes_no = None
            wx.dialogs.append(self)
        def GetParent(self): return self.parent
        def FindWindow(self, identity): return self.stock[identity]
        def CreateStdDialogButtonSizer(self, flags): return object()
        def SetSizer(self, layout): pass
        def SetAffirmativeId(self, identity): self.affirmative = identity
        def SetEscapeId(self, identity): self.escape = identity
        def SetYesNoLabels(self, yes, no): self.yes_no = (yes, no)
        def GetPath(self): return '/synthetic/Дані'
        def ShowModal(self):
            result, values = wx.steps.pop(0)
            for field, value in zip(self.fields, values): field.value = value
            return result
        def Destroy(self): self.destroyed = True

    def field(parent, style):
        control = Control(parent, style=style)
        parent.fields.append(control)
        return control
    def label(parent, label):
        parent.labels.append(label)
        return Control(parent, label)
    def message_dialog(parent, message, title, style):
        dialog = Dialog(parent, title)
        dialog.message, dialog.style = message, style
        return dialog

    wx.Dialog = Dialog
    wx.DirDialog = Dialog
    wx.MessageDialog = message_dialog
    wx.TextCtrl = field
    wx.StaticText = label
    wx.BoxSizer = lambda *a: SimpleNamespace(Add=lambda *a: None)
    wx.MessageBox = lambda message, title, flags, parent: wx.messages.append((message, title))
    monkeypatch.setitem(sys.modules, 'wx', wx)
    return wx


def owner(language):
    return SimpleNamespace(GetParent=lambda: SimpleNamespace(ui_language=language))


@pytest.mark.parametrize('language,title,names', [
    ('en', 'Snapshot password', ('Password for this operation only', 'Confirm password for this operation only')),
    ('uk', 'Пароль знімка', ('Пароль лише для цієї операції', 'Підтвердження пароля лише для цієї операції')),
])
def test_publish_names_masking_and_cleanup(native, language, title, names):
    secret = 'synthetic-ключ-123'
    native.steps = [(native.ID_OK, (secret, secret))]
    assert NativeSyncDialogs().password(owner(language), publish=True) == (True, secret)
    dialog = native.dialogs[0]
    assert dialog.title == title
    assert tuple(field.name for field in dialog.fields) == names
    assert all(field.style == native.TE_PASSWORD and field.value == '' for field in dialog.fields)
    assert dialog.fields[0].focuses == 1 and dialog.destroyed
    assert (dialog.affirmative, dialog.escape) == (native.ID_OK, native.ID_CANCEL)
    if language == 'uk':
        assert dialog.stock[native.ID_OK].name == 'Гаразд'
        assert dialog.stock[native.ID_CANCEL].name == 'Скасувати'
        assert 'неможливо' in dialog.labels[0]


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('bad', [('short', 'short'), ('synthetic-123', 'different-123'), ('ї' * 513, 'ї' * 513)])
def test_invalid_publish_is_not_accepted(native, language, bad):
    native.steps = [(native.ID_OK, bad), (native.ID_CANCEL, ())]
    assert NativeSyncDialogs().password(owner(language), publish=True) == (False, None)
    dialog = native.dialogs[0]
    assert dialog.destroyed and dialog.fields[0].focuses == 2
    assert all(field.value == '' for field in dialog.fields)
    assert len(native.messages) == 1
    message, title = native.messages[0]
    assert title == ('Перевірте пароль' if language == 'uk' else 'Check the password')
    assert '1024' in message and all(value not in message for value in bad)


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_required_empty_has_explicit_feedback_then_allows_cancel(native, language):
    native.steps = [(native.ID_OK, ('',)), (native.ID_CANCEL, ())]
    assert NativeSyncDialogs().password(owner(language), required=True) == (False, None)
    assert native.messages == ([('Введіть обов’язковий пароль знімка.', 'Перевірте пароль')] if language == 'uk'
                               else [('Enter the required snapshot password.', 'Check the password')])
    assert native.dialogs[0].fields[0].focuses == 2
    assert native.dialogs[0].destroyed


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_optional_blank_remains_unencrypted_and_instruction_is_localized(native, language):
    native.steps = [(native.ID_OK, ('',))]
    assert NativeSyncDialogs().password(owner(language)) == (True, None)
    assert ('незашифрованого' if language == 'uk' else 'unencrypted') in native.dialogs[0].labels[0]
    assert not native.messages


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [True, False])
def test_confirmation_preserves_payload_and_safe_default(native, language, accepted):
    native.steps = [(native.ID_YES if accepted else native.ID_NO, ())]
    title = 'Restore the verified snapshot into a new folder?'
    payload = 'Синтетичний шлях {data} & raw'
    assert NativeSyncDialogs().confirm(owner(language), title, payload) is accepted
    dialog = native.dialogs[0]
    assert dialog.title == ('Відновити перевірений знімок у нову папку?' if language == 'uk' else title)
    assert dialog.message == payload and dialog.style & native.NO_DEFAULT and dialog.destroyed
    assert dialog.yes_no == (('Так', 'Ні') if language == 'uk' else None)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('accepted', [True, False])
def test_folder_choice_keeps_exact_path_and_cancel(native, language, accepted):
    native.steps = [(native.ID_OK if accepted else native.ID_CANCEL, ())]
    assert NativeSyncDialogs().folder(owner(language), 'Choose a local snapshot folder') == (
        '/synthetic/Дані' if accepted else None)
    dialog = native.dialogs[0]
    assert dialog.title == ('Виберіть локальну папку знімків' if language == 'uk' else 'Choose a local snapshot folder')
    assert dialog.destroyed
