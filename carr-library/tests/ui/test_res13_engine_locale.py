"""Synthetic native controls: bilingual presentation, stable command intent and exact identities."""
import re
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from carr_library.ui import engine_settings as ui
from carr_library.runtime_settings import EngineProfile
from tests.ui.test_res13_engine_projection import Control, row, reviewed, view


class Widget(Control):
    def __init__(self, *args, **kwargs):
        super().__init__()
        self.options, self.name, self.bound = kwargs, None, []
        self.destroyed, self.escape = 0, None

    def SetName(self, value):
        self.name = value

    def SetMaxLength(self, value):
        self.maximum = value

    def Bind(self, event, handler):
        self.bound.append((event, handler))

    def SetSizer(self, value):
        self.sizer = value

    def SetEscapeId(self, value):
        self.escape = value

    def Destroy(self):
        self.destroyed += 1


def make_native(monkeypatch, language, *, fail_name=False):
    frame = SimpleNamespace(ui_language=language, library=SimpleNamespace(root='/synthetic'))
    created = {}
    def factory(kind):
        def make(*args, **kwargs):
            widget = Widget(*args, **kwargs)
            if kind == 'Dialog' and fail_name:
                widget.SetName = Mock(side_effect=RuntimeError('synthetic SetName'))
            created.setdefault(kind, []).append(widget)
            return widget
        return make
    wx = SimpleNamespace(**{key: factory(key) for key in ('Dialog', 'StaticText', 'ListBox', 'TextCtrl', 'Button')},
        **{key: 1 for key in ('DEFAULT_DIALOG_STYLE', 'RESIZE_BORDER', 'VERTICAL', 'HORIZONTAL',
                              'EXPAND', 'ALL', 'LB_SINGLE', 'TE_MULTILINE', 'TE_READONLY')},
        BoxSizer=lambda *args: SimpleNamespace(Add=Mock()), WrapSizer=lambda *args: SimpleNamespace(Add=Mock()),
        CallAfter=Mock(), ID_CLOSE=42, ID_ANY=-1, EVT_BUTTON=1, EVT_LISTBOX=2, EVT_CLOSE=3)
    monkeypatch.setitem(sys.modules, 'wx', wx)
    session = SimpleNamespace(current=lambda: True, busy=False, closed=False, close_requested=False)
    monkeypatch.setattr(ui, 'TranscriptionSession', lambda *args, **kwargs: session)
    store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profiles=(), legacy=False))
    return frame, store, created


@pytest.mark.parametrize('language,title,field,expected', [
    ('en', 'Local engine profiles', 'Local profile name', 'Saved local engine profiles and enabled state'),
    ('uk', 'Профілі локальних рушіїв', 'Назва локального профілю', 'Збережені профілі локальних рушіїв і стан доступності'),
    ('invalid', 'Local engine profiles', 'Local profile name', 'Saved local engine profiles and enabled state'),
])
def test_native_projection_caption_name_mnemonic_and_escape(monkeypatch, language, title, field, expected):
    frame, store, created = make_native(monkeypatch, language)
    dialog = ui.EngineSettingsDialog(frame, store=store)
    assert dialog.dialog.options['title'] == title
    assert dialog.name.name == field and dialog.list.name == expected
    assert dialog.name.maximum == 128 and dialog.dialog.escape == 42
    assert dialog.buttons['close'].options['id'] == 42
    captions = [widget.options['label'] for widget in created['Button']]
    captions.append(created['StaticText'][1].options['label'])
    keys = [re.search(r'&([A-Za-z0-9])', value).group(1).lower() for value in captions]
    assert len(set(keys)) == 11 and set(keys) == set('rsklegfvcn4')
    assert dialog.buttons['sapi4'].name == (
        'Перевірити встановлений SAPI 4' if language == 'uk' else 'Review installed SAPI 4')
    for key, control in dialog.buttons.items():
        assert '&' not in control.name and '...' not in control.name
        assert control.bound == [(1, getattr(dialog, key))]
        if language == 'uk':
            assert re.search('[А-Яа-яІіЇїЄє]', control.name)
    if language == 'uk':
        assert 'виконувані файли' in created['StaticText'][0].options['label']
        assert 'ліцензія' in dialog.details.name and 'помилки' in dialog.status.name
        assert 'Реєстрація' in dialog.dialog.name
    assert frame.ui_language == language


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_dialog_uses_new_locale_on_reopen_not_mid_projection(monkeypatch, language):
    frame, store, created = make_native(monkeypatch, language)
    first = ui.EngineSettingsDialog(frame, store=store)
    frame.ui_language = 'en' if language == 'uk' else 'uk'
    first.refresh()
    second = ui.EngineSettingsDialog(frame, store=store)
    assert ('Кількість' in first.status.value) == (language == 'uk')
    assert ('Кількість' in second.status.value) == (language != 'uk')
    assert first.dialog.options['title'] != second.dialog.options['title']


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_native_name_failure_destroys_created_dialog(monkeypatch, language):
    frame, store, created = make_native(monkeypatch, language, fail_name=True)
    with pytest.raises(RuntimeError, match='synthetic SetName'):
        ui.EngineSettingsDialog(frame, store=store)
    assert created['Dialog'][0].destroyed == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('engine', ['piper', 'fluidsynth'])
@pytest.mark.parametrize('name', ['Модель {one}', 'enabled', 'a & b'])
def test_rows_and_selected_details_preserve_opaque_values(view, tmp_path, language, enabled, engine, name):
    view.frame = SimpleNamespace(ui_language=language)
    profile = EngineProfile.from_dict({
        'id': 'b' * 32, 'name': name, 'engine': engine,
        'manifest_path': str(tmp_path / 'manifest {original}.json'),
        'manifest_sha256': 'a' * 64, 'enabled': enabled,
    })
    view.store.snapshot.return_value = SimpleNamespace(profiles=(profile,), legacy=False)
    view.refresh()
    state = ('увімкнено' if enabled else 'вимкнено') if language == 'uk' else ('enabled' if enabled else 'disabled')
    assert view.list.items == [name + ' — ' + engine + ' — ' + state]
    assert view.profiles == (profile,)
    view.list.SetSelection(0)
    view.selected()
    assert view.name.value == name
    assert profile.manifest_path in view.details.value and profile.manifest_sha256 in view.details.value
    assert ('Стан: ' if language == 'uk' else 'State: ') + state in view.details.value
    if engine == 'fluidsynth':
        assert 'model_manifest=profiles/' + profile.id + '.json' in view.details.value
    assert view.buttons['toggle'].enabled
    view.toggle()
    view.session.submit.call_args.args[1]()
    view.store.set_enabled.assert_called_once_with(profile.id, not enabled, cancelled=view.session.stopped)


@pytest.mark.parametrize('legacy', [True, False])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_refresh_status_distinguishes_legacy_and_verified_files(view, language, legacy):
    view.frame = SimpleNamespace(ui_language=language)
    view.store.snapshot.return_value.legacy = legacy
    view.refresh()
    assert ('Застарілі' if legacy else 'Кількість локальних реєстрацій: 1') in view.status.value if language == 'uk' else ('Legacy' if legacy else '1 local registrations') in view.status.value


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('name', ['enabled', 'Модель {x}', 'R&D'])
def test_review_and_registration_preserve_manifest_pin_and_declared_limit(view, language, name):
    view.frame = SimpleNamespace(ui_language=language)
    receipt = reviewed(name)
    m = receipt.manifest
    m.engine, m.revision, m.license = 'piper', 'v{1}', 'License: MIT {external}'
    receipt.files, receipt.bytes = 3, 123456789
    receipt.description = lambda: f'Engine: {m.engine}\nModel: {m.model_id}\nRevision: {m.revision}\nLicense: {m.license}\nManifest SHA-256: {m.manifest_sha256}\nVerified local files: 3; bytes: 123456789\nRegistration verifies identity and declared acceptance; it does not qualify inference quality.'
    view._reviewed(receipt)
    for value in (name, m.engine, m.revision, m.license, m.manifest_sha256, m.path, '123456789'):
        assert value in view.details.value
    assert ('не підтверджує якість інференсу' if language == 'uk' else 'does not qualify inference quality') in view.details.value
    assert ('Рушій не запускався' if language == 'uk' else 'No engine has run') in view.status.value
    assert view.reviewed is receipt and view.buttons['register'].enabled
    view.register()
    args = view.session.submit.call_args.args
    args[1]()
    view.store.register.assert_called_once_with(m.path, name=name, expected_sha256=m.manifest_sha256, cancelled=view.session.stopped)
    args[2](row(name))
    assert ('Зареєстровано ' if language == 'uk' else 'Registered ') + name in view.status.value


@pytest.mark.parametrize('action,english,ukrainian,kind', [
    ('choose', 'Verifying installed local engine files', 'Перевірка файлів встановленого локального рушія', 'review'),
    ('register', 'Saving reviewed local engine registration', 'Збереження перевіреної реєстрації локального рушія', 'save'),
    ('review', 'Rechecking selected engine assets', 'Повторна перевірка файлів вибраного рушія', 'review'),
    ('toggle', 'Changing local engine availability', 'Зміна доступності локального рушія', 'configure'),
    ('remove', 'Removing local engine registration', 'Видалення реєстрації локального рушія', 'configure'),
])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_job_title_localized_but_kind_stable(view, action, english, ukrainian, kind, language):
    view.frame = SimpleNamespace(ui_language=language)
    getattr(view, action)()
    call = view.session.submit.call_args
    assert call.args[0] == (ukrainian if language == 'uk' else english)
    assert call.kwargs['kind'] == kind
    if action == 'choose':
        picker = view.wx.FileDialog.call_args
        assert picker.kwargs['wildcard'].split('|')[1] == '*.json'
        assert picker.args[1] == ('Вибрати маніфест встановленої локальної моделі' if language == 'uk' else 'Choose an installed local-model manifest')


@pytest.mark.parametrize('message,translated', [
    ('Choose a saved local engine profile.', 'Виберіть збережений профіль локального рушія.'),
    ('The local operation did not start.', 'Локальна операція не запустилася.'),
    ('The local engine registration no longer exists.', 'Реєстрація локального рушія більше не існує.'),
    ('A local file could not be accessed: D:/enabled/{file}', 'Не вдалося отримати доступ до локального файлу: D:/enabled/{file}'),
    ('The operation returned; its result needs review. Choose a distinct local profile name.', 'Операція повернула результат, який потребує перевірки. Виберіть унікальну назву локального профілю.'),
    ('External License: enabled {opaque}', 'External License: enabled {opaque}'),
])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_owned_diagnostic_localization_and_unknown_passthrough(view, message, translated, language):
    view.frame = SimpleNamespace(ui_language=language)
    view.report(message)
    assert view.status.value == (translated if language == 'uk' else message)


@pytest.mark.parametrize('reason', ['busy', 'closing', 'stale', 'projecting', 'idle'])
def test_nested_voice_reference_command_obeys_modal_admission(view, reason, monkeypatch):
    from carr_library.ui import voice_profiles
    view.frame = SimpleNamespace(ui_language='uk')
    show = Mock()
    monkeypatch.setattr(voice_profiles, 'show_voice_profiles', show)
    if reason == 'busy':
        view.session.busy = True
    elif reason == 'closing':
        view.session.close_requested = True
    elif reason == 'stale':
        view.session.current.return_value = False
    elif reason == 'projecting':
        view._projecting = True
    view.references()
    if reason == 'idle':
        show.assert_called_once_with(view.frame, parent=view.dialog)
    else:
        show.assert_not_called()
