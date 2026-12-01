"""RES-13: localized historical queue review and committed receipt settlement."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.audio import legacy_playlist as service
from carr_library.ui import legacy_playlist as ui


class Modal:
    def __init__(self, answer=1, selection=0, mutate=None):
        self.answer, self.selection, self.mutate = answer, selection, mutate
        self.destroyed = False

    def ShowModal(self):
        if self.mutate:
            self.mutate()
        return self.answer

    def GetSelection(self):
        return self.selection

    def GetPath(self):
        return '/chosen/library'

    def Destroy(self):
        self.destroyed = True


def owner(language='en'):
    controller = SimpleNamespace(project_id='1' * 32, project_path=Path('/library/current.json'),
                                 private_root=Path('/library'), voice='sapi5:test', language='uk')
    messages, reports, jobs, opened, focus = [], [], [], [], []
    controller.open = opened.append
    parent = SimpleNamespace(ui_language=language, library=object(), report=reports.append)
    dialog = SimpleNamespace(GetParent=lambda: parent)
    value = SimpleNamespace(controller=controller, parent=parent, dialog=dialog,
                            closed=False, busy=False, cancelled=Event(), jobs=jobs, messages=messages,
                            reports=reports, opened=opened, focus=focus)
    value._run = lambda label, work, done, **kw: jobs.append((label, work, done, kw)) or True
    value._message = lambda text, **kw: messages.append((text, kw))
    value._unsaved = lambda: True
    value._stop_for_project_change = lambda: True
    value._refresh_text = lambda: None
    value.plan_text = SimpleNamespace(ChangeValue=lambda value: None)
    value.wx = SimpleNamespace(ID_OK=1, ID_CANCEL=2, DD_DIR_MUST_EXIST=4)
    return value


def action_for(value):
    action = ui.LegacyQueueAction(value)
    action.trigger = SimpleNamespace(SetFocus=lambda: value.focus.append('trigger'))
    return action


def receipt(durable=True, warning=''):
    return service.QueueImportResult('2' * 32, Path('/library/new.json'), 'a' * 64, 2, durable, warning)


def fake_review():
    return SimpleNamespace(description=lambda **kwargs: 'literal review')


@pytest.mark.parametrize('language, expected', [('uk', 'Пошук збережених'), ('en', 'Listing preserved')])
def test_progress_follows_interface_not_voice_language(language, expected):
    value = owner(language)
    assert action_for(value).start()
    assert value.jobs[0][0].startswith(expected)
    assert value.controller.language == 'uk'


def test_archive_identity_and_choices_stay_ordered(tmp_path):
    value = owner('uk')
    action = action_for(value)
    seen = []
    modal = Modal(answer=2)
    value.wx.SingleChoiceDialog = lambda parent, prompt, title, labels: seen.append((prompt, title, labels)) or modal
    choices = (service.QueueSource('current-root', '', 'Saved canonical queue in this library'),
               service.QueueSource('archive', '0123456789ab' + 'c' * 52, 'Restored queue — archive 0123456789ab'))
    action._choose(action._token(), choices)
    assert 'не запускає відтворення' in seen[0][0]
    assert seen[0][2] == ['Збережена канонічна черга в цій бібліотеці',
                          'Відновлена черга — архів 0123456789ab', 'Вибрати папку канонічної бібліотеки…']
    assert modal.destroyed and value.focus == ['trigger'] and not value.jobs


def test_cancelled_folder_picker_restores_focus():
    value = owner('uk')
    action = action_for(value)
    chooser, directory = Modal(), Modal(answer=2)
    value.wx.SingleChoiceDialog = lambda *args: chooser
    value.wx.DirDialog = lambda *args, **kw: directory
    action._choose(action._token(), ())
    assert chooser.destroyed and directory.destroyed
    assert value.focus == ['trigger'] and not value.jobs


def test_stale_folder_picker_does_not_focus_old_trigger():
    value = owner()
    action = action_for(value)
    chooser = Modal(mutate=lambda: setattr(value.parent, 'library', object()))
    value.wx.SingleChoiceDialog = lambda *args: chooser
    action._choose(action._token(), ())
    assert chooser.destroyed and not value.focus and not value.jobs


@pytest.mark.parametrize('phase', ['listing', 'review', 'import'])
def test_cancelled_worker_never_enters_service(phase, monkeypatch):
    value = owner()
    action = action_for(value)
    called = []
    for name in ('sources', 'review_root', 'import_reviewed'):
        monkeypatch.setattr(service, name, lambda *args, **kw: called.append(name))
    if phase == 'listing':
        action.start()
    elif phase == 'review':
        value.wx.SingleChoiceDialog = lambda *args: Modal()
        value.wx.DirDialog = lambda *args, **kw: Modal()
        action._choose(action._token(), ())
    else:
        monkeypatch.setattr(ui, 'review_dialog', lambda *args: Modal())
        action._confirm(action._token(), fake_review())
    value.cancelled.set()
    with pytest.raises(InterruptedError):
        value.jobs[0][1]()
    assert not called


@pytest.mark.parametrize('phase', ['choice', 'confirm'])
def test_cancelled_callback_never_displays_modal(phase, monkeypatch):
    value = owner()
    action = action_for(value)
    value.cancelled.set()
    def forbidden(*args):
        pytest.fail('A cancelled operation opened a native dialog')
    value.wx.SingleChoiceDialog = forbidden
    monkeypatch.setattr(ui, 'review_dialog', forbidden)
    if phase == 'choice':
        action._choose(action._token(), ())
    else:
        action._confirm(action._token(), fake_review())
    assert value.focus == ['trigger'] and not value.jobs


def test_cancel_during_confirmation_cannot_admit_import(monkeypatch):
    value = owner()
    action = action_for(value)
    monkeypatch.setattr(ui, 'review_dialog', lambda *args: Modal(mutate=value.cancelled.set))
    action._confirm(action._token(), fake_review())
    assert value.focus == ['trigger'] and not value.jobs


def test_commit_after_cancel_preserves_receipt_without_opening():
    value = owner('uk')
    action = action_for(value)
    value.cancelled.set()
    result = receipt()
    action._complete(action._token(), result)
    assert action.last_result is result and not value.opened
    text, options = value.messages[-1]
    assert result.project_id in text and 'не імпортуйте його повторно' in text and options['focus']


def test_reopen_failure_keeps_receipt_and_diagnostic():
    value = owner('uk')
    action = action_for(value)
    def fail(path):
        raise OSError('fixture I/O Ω')
    value.controller.open = fail
    result = receipt()
    action._complete(action._token(), result)
    text, options = value.messages[-1]
    assert action.last_result is result and result.project_id in text
    assert 'fixture I/O Ω' in text and 'не імпортуйте його повторно' in text and options['focus']


def test_unsaved_save_changes_context_but_receipt_is_reported():
    value = owner()
    action = action_for(value)
    def save():
        value.controller.project_id = '9' * 32
        return True
    value._unsaved = save
    result = receipt()
    action._complete(action._token(), result)
    assert result.project_id in value.reports[-1] and not value.opened


def test_lost_presentation_callback_reports_exact_committed_receipt(monkeypatch):
    value = owner()
    action = action_for(value)
    monkeypatch.setattr(ui, 'review_dialog', lambda *args: Modal())
    result = receipt()
    monkeypatch.setattr(service, 'import_reviewed', lambda *args, **kw: result)
    action._confirm(action._token(), fake_review())
    _, work, _, options = value.jobs[0]
    assert work() is result
    value.closed = True
    options['failed'](InterruptedError('presentation lost'))
    assert action.last_result is result and result.project_id in value.reports[-1]
    assert 'presentation lost' in value.reports[-1] and not value.opened


def test_uncommitted_failure_does_not_reuse_prior_receipt(monkeypatch):
    value = owner()
    action = action_for(value)
    old = receipt()
    action.last_result = old
    monkeypatch.setattr(ui, 'review_dialog', lambda *args: Modal())
    action._confirm(action._token(), fake_review())
    value.jobs[0][3]['failed'](OSError('not published'))
    assert action.last_result is old and not value.messages and not value.reports


@pytest.mark.parametrize('index, selected', [(None, 'немає'), (1, '2')])
def test_review_description_translates_only_presentation(monkeypatch, index, selected):
    data = {'items': [{'size_bytes': 1234}, {'size_bytes': 42}], 'index': index, 'frame': 987}
    monkeypatch.setattr(service, 'decode_queue', lambda raw: data)
    root = Path('/library')
    review = service.QueueImportReview(root, (), root, (), root/'queue.json', (), b'original', (), {},
                                      None, None, 'voice', 'uk', 'Original title')
    english = review.description()
    assert '2 recordings' in english and '1,276 bytes' in english and '987' in english
    value = owner('uk')
    tr = action_for(value)._translator()
    ukrainian = review.description(translate=tr)
    assert 'збереженому порядку (1,276 байтів)' in ukrainian
    assert f'Збережений вибір: {selected};' in ukrainian and '987' in ukrainian
    assert 'не запускає відтворення' in ukrainian
    assert review.raw == b'original' and review.title == 'Original title'


class Widget:
    def __init__(self, *args, **kw):
        self.args, self.kw = args, kw
        self.name = None
        self.focus = self.default = False
    def SetName(self, value): self.name = value
    def SetFocus(self): self.focus = True
    def SetDefault(self): self.default = True
    def FromDIP(self, value): return value
    def __getattr__(self, name): return lambda *args, **kw: None


@pytest.mark.parametrize('language, import_label, cancel_label', [
    ('en', '&Import as new project', '&Cancel queue import'),
    ('uk', 'Імпортувати як новий проєкт (&I)', 'Скасувати імпорт черги (&C)')])
def test_review_controls_keep_safe_default_focus_and_accessible_names(language, import_label, cancel_label):
    buttons, text = [], []
    def button(*args, **kw):
        widget = Widget(*args, **kw); buttons.append(widget); return widget
    def textbox(*args, **kw):
        widget = Widget(*args, **kw); text.append(widget); return widget
    wx = SimpleNamespace(Dialog=Widget, BoxSizer=Widget, TextCtrl=textbox, StdDialogButtonSizer=Widget,
                         Button=button, DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=2, VERTICAL=4,
                         TE_MULTILINE=8, TE_READONLY=16, TE_DONTWRAP=32, EXPAND=64, ALL=128,
                         ALIGN_RIGHT=256, ID_OK=1, ID_CANCEL=2)
    value = owner(language)
    ui.review_dialog(wx, value.dialog, 'literal review Ω')
    assert text[0].focus and text[0].kw['value'] == 'literal review Ω'
    assert buttons[0].args[2] == import_label and buttons[1].args[2] == cancel_label
    assert not buttons[0].default and buttons[1].default
    assert '&' not in buttons[0].name and '&' not in buttons[1].name
