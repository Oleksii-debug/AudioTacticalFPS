"""Voice-registration presentation and consent contracts; native wx is separate."""
from contextlib import nullcontext
from copy import deepcopy
from string import Formatter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.operations import ResourceRequest
from carr_library.ui import kx47_named_voice_dialog as named
from carr_library.ui import kx47_omnivoice_dialog as omni
from carr_library.ui.studio_dialog_language import dialog_translator
from tests.ui.test_voice_corpus_dialog_language import Control, parent, studio


def registration_fixture(monkeypatch, tmp_path, language, module, *,
                         choice_result=1, picker_result=1, fields_result=True, consent_result=4):
    view = studio(language)
    view.close_pending = False
    view.controller.private_root = tmp_path / 'Library {original}'
    chosen_parent = tmp_path / 'Private {original}'
    fields = dict(name='Speaker {name} & Мовець', folder='Voice {revision}')
    if module is omni:
        fields.update(transcript='  Дослівний {reference} & text.\r\nSecond line.  ',
                      languages=' uk , en-US ', device=' Vulkan:7 ')
    dialogs = SimpleNamespace(fields=Mock(return_value=fields if fields_result else None))
    monkeypatch.setattr(module, 'NativeDialogs', lambda: dialogs)
    lease = SimpleNamespace(cancelled=Mock(return_value=False))
    broker = SimpleNamespace(limits=SimpleNamespace(memory_bytes=987654321),
                             reserve=Mock(return_value=nullcontext(lease)))
    view.controller._resource_broker = Mock(return_value=broker)
    manifest = chosen_parent / fields['folder'] / 'manifest {original}.json'
    profile = SimpleNamespace(name=fields['name'], manifest_path=str(manifest))
    store = SimpleNamespace(library_root=view.controller.private_root,
                            register=Mock(return_value=profile))
    create_store = Mock(return_value=store)
    monkeypatch.setattr(module, 'EngineProfileStore', create_store)
    prepare = Mock(return_value=(manifest, 'a' * 64))
    monkeypatch.setattr(module, 'prepare_named_voice' if module is named else 'prepare_profile', prepare)
    choices, pickers, prompts = [], [], []
    wx = SimpleNamespace(ID_OK=1, ID_NO=3, ID_YES=4, ID_CANCEL=5,
                         DD_DIR_MUST_EXIST=8, YES_NO=16, NO_DEFAULT=32, ICON_QUESTION=64)
    selected = [0, 1]

    def choose(owner, message, title, *, choices):
        control = Control(owner)
        control.message, control.title, control.choices = message, title, choices
        control.ShowModal = lambda: choice_result
        control.GetSelections = lambda: list(selected)
        control.buttons = {identity: Control() for identity in (wx.ID_OK, wx.ID_CANCEL)}
        for button in control.buttons.values():
            button.SetLabel = lambda value, button=button: setattr(button, 'label', value)
        control.FindWindow = control.buttons.get
        choice_dialogs.append(control)
        return control

    def picker(owner, message, **kwargs):
        control = Control(owner)
        control.message, control.kwargs = message, kwargs
        control.ShowModal = lambda: picker_result
        control.GetPath = Mock(return_value=str(chosen_parent))
        pickers.append(control)
        return control

    def prompt(owner, message, title, style):
        control = Control(owner)
        control.message, control.title, control.style = message, title, style
        control.ShowModal = lambda: consent_result
        control.SetYesNoLabels = Mock()
        prompts.append(control)
        return control

    choice_dialogs = choices
    wx.MultiChoiceDialog, wx.DirDialog, wx.MessageDialog = choose, picker, prompt
    view.wx = wx
    rows = (
        SimpleNamespace(id='carrier:uk:{literal}', name='Базовий {user}', languages=('uk',),
                        engine='plain', available=True),
        SimpleNamespace(id='carrier:en:{literal}', name='English {user}', languages=('EN_us',),
                        engine='plain', available=True),
    )
    registry = SimpleNamespace(voices=Mock(return_value=rows), engines={'plain': object()})
    view.controller._registry = Mock(return_value=registry)
    return SimpleNamespace(view=view, fields=fields, dialogs=dialogs, lease=lease, broker=broker,
        manifest=manifest, profile=profile, store=store, create_store=create_store, prepare=prepare,
        choices=choices, pickers=pickers, prompts=prompts, selected=selected, rows=rows,
        registry=registry, parent=chosen_parent, toolkit=tmp_path / 'Toolkit {original}',
        embedding=tmp_path / 'Embedding {original}.pth',
        recording=tmp_path / 'Reference {original}.wav')


def start(fixture, module, *, recordings=None):
    if module is named:
        module.show_named_voice(fixture.view, fixture.toolkit, fixture.embedding, recordings=recordings)
        _, work, done = fixture.view._run.call_args.args
        done(work())
    else:
        module.show_omnivoice(fixture.view, fixture.toolkit, fixture.recording)


@pytest.mark.parametrize('module', [named, omni])
def test_templates_preserve_placeholders_and_unknown_literal_values(module):
    formatter = Formatter()
    for original, translated in module._UK.items():
        fields = lambda value: sorted((name, spec, conversion)
            for _, name, spec, conversion in formatter.parse(value) if name is not None)
        assert fields(original) == fields(translated), original
        assert dialog_translator(parent('en'), module._UK)(original) == original
        assert dialog_translator(parent('unknown'), module._UK)(original) == original
    assert dialog_translator(parent('uk'), module._UK)('User {literal} & дані') == 'User {literal} & дані'


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
@pytest.mark.parametrize('from_recordings', [False, True])
def test_named_voice_registration_translates_presentation_and_preserves_engine_contract(
        monkeypatch, tmp_path, language, from_recordings):
    f = registration_fixture(monkeypatch, tmp_path, language, named)
    original = deepcopy(f.fields)
    recordings = (f.recording,) if from_recordings else None
    progress = Mock()
    monkeypatch.setattr(named, 'report_progress', progress)
    start(f, named, recordings=recordings)
    assert f.view._run.call_count == 2
    assert f.view._run.call_args_list[0].args[0] == (
        'Пошук установлених базових голосів' if language == 'uk' else 'Finding installed carrier voices')
    choice = f.choices[0]
    assert choice.title == ('Базові голоси за мовами' if language == 'uk' else 'Voice carriers by language')
    assert choice.message == ('Виберіть один установлений базовий голос для кожної потрібної мови.'
        if language == 'uk' else 'Select one installed carrier for each language you want to use.')
    assert choice.choices == ['uk — Базовий {user}', 'EN_us — English {user}']
    assert [choice.buttons[identity].label for identity in (1, 5)] == (
        ['Гаразд (&O)', 'Скасувати (&C)'] if language == 'uk' else ['&OK', '&Cancel'])
    assert [choice.buttons[identity].name for identity in (1, 5)] == (
        ['Гаразд', 'Скасувати'] if language == 'uk' else ['OK', 'Cancel'])
    assert choice.destroyed
    assert f.pickers[0].message == ('Виберіть папку поза бібліотекою для нового профілю'
        if language == 'uk' else 'Choose a folder separate from the library to hold the new profile')
    assert f.pickers[0].kwargs == {'style': f.view.wx.DD_DIR_MUST_EXIST} and f.pickers[0].destroyed
    _, title, fields = f.dialogs.fields.call_args.args
    assert title == ('Назва локального голосу OpenVoice' if language == 'uk' else 'Name the local OpenVoice voice')
    assert fields == (
        ('name', 'Назва голосу в списку голосів' if language == 'uk' else 'Voice name in the voice list',
         'Local OpenVoice voice', False),
        ('folder', 'Нова папка для цієї версії голосу' if language == 'uk' else 'New folder for this voice revision',
         'openvoice-profile', False))
    consent = f.prompts[0]
    if language == 'uk':
        expected = ('Підтвердьте, що маєте дозвіл використовувати ці записи для клонування голосу мовця й локального синтезу.'
            if from_recordings else
            'Підтвердьте, що маєте дозвіл використовувати цей вектор голосу для локального синтезу.')
    else:
        expected = ('Confirm that you may use these recordings to clone the speaker’s voice for local synthesis.'
            if from_recordings else 'Confirm that you may use this voice embedding for local synthesis.')
    assert consent.message == expected
    assert_consent(f, language)
    label, work, done = f.view._run.call_args.args
    assert label == ('Реєстрація локального профілю OpenVoice'
        if language == 'uk' else 'Registering the local OpenVoice profile')
    assert not f.prepare.called
    done(work())
    assert f.prepare.call_args.args == (f.embedding, f.toolkit, f.parent / f.fields['folder'])
    options = f.prepare.call_args.kwargs
    assert options['name'] == original['name'] and options['carriers'] == {
        'uk': 'carrier:uk:{literal}', 'en-us': 'carrier:en:{literal}'}
    assert options['registry'] is f.registry and options['recordings'] is recordings
    assert options['authorized'] is True and options['return_manifest_sha'] is True
    assert options['cancelled'] is f.lease.cancelled
    options['progress']('Raw {engine} phase')
    progress.assert_called_once_with(phase='Raw {engine} phase')
    budget = (ResourceRequest(cpu_slots=1, memory_bytes=987654321,
                              disk_path=f.parent, disk_bytes=384 * 1024**2)
              if from_recordings else ResourceRequest(cpu_slots=1))
    assert f.broker.reserve.call_args.args == (budget,)
    assert_registration(f, 'register-kx47:')
    f.registry.voices.assert_called_once_with(cancelled=f.view.cancelled.is_set)
    message = f.view._message.call_args.args[0]
    assert message == (
        f'Голос OpenVoice зареєстровано. Оновіть список локальних голосів і виберіть {f.profile.name} для мов en-us, uk. Маніфест збережено: {f.profile.manifest_path}'
        if language == 'uk' else
        f'OpenVoice voice registered. Reload the local voice list to choose {f.profile.name} for en-us, uk. Manifest saved at {f.profile.manifest_path}')
    assert f.fields == original


@pytest.mark.parametrize('language', ['en', 'uk', 'unknown'])
def test_omnivoice_registration_preserves_exact_reference_codes_device_and_resources(monkeypatch, tmp_path, language):
    f = registration_fixture(monkeypatch, tmp_path, language, omni)
    original = deepcopy(f.fields)
    start(f, omni)
    _, title, fields = f.dialogs.fields.call_args.args
    assert title == ('Реєстрація локального голосу OmniVoice GGUF' if language == 'uk'
        else 'Register a local OmniVoice GGUF voice')
    assert [field[0] for field in fields] == ['name', 'folder', 'transcript', 'languages', 'device']
    assert [field[2:] for field in fields] == [
        ('Local OmniVoice voice', False), ('omnivoice-profile', False), ('', True), ('uk, en', False), ('CPU', False)]
    assert [field[1] for field in fields] == ([
        'Назва голосу в списку голосів', 'Нова папка для цієї версії голосу',
        'Дослівний текст мовою еталонного запису', 'Коди мов синтезу через кому',
        'Локальний пристрій: CPU або явно вказаний пристрій Vulkan'] if language == 'uk' else [
        'Voice name in the voice list', 'New folder for this voice revision',
        'Exact transcript in the reference language', 'Target language codes, separated by commas',
        'Local device, CPU or explicit Vulkan device'])
    assert f.pickers[0].message == ('Виберіть приватну батьківську папку поза бібліотекою'
        if language == 'uk' else 'Choose a private parent folder separate from the library')
    assert f.pickers[0].kwargs == {'style': f.view.wx.DD_DIR_MUST_EXIST} and f.pickers[0].destroyed
    assert f.prompts[0].message == (
        'Підтвердьте дозвіл на використання цього еталонного запису мовця та особисте некомерційне використання локальних ваг моделі GGUF.'
        if language == 'uk' else
        'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.')
    assert_consent(f, language)
    label, work, done = f.view._run.call_args.args
    assert label == ('Перевірка й реєстрація локального профілю OmniVoice GGUF'
        if language == 'uk' else 'Checking and registering the local OmniVoice GGUF profile')
    assert not f.prepare.called
    done(work())
    f.prepare.assert_called_once_with(f.recording, original['transcript'], f.toolkit,
        f.parent / original['folder'], name=original['name'], languages=('uk', 'en-US'),
        device='Vulkan:7', authorized=True, cancelled=f.lease.cancelled, return_manifest_sha=True)
    assert f.broker.reserve.call_args.args == (
        ResourceRequest(cpu_slots=1, disk_path=f.parent, disk_bytes=4 * 1024**2),)
    assert_registration(f, 'register-omnivoice:')
    assert f.view._message.call_args.args[0] == (
        f'Голос OmniVoice зареєстровано. Оновіть список локальних голосів і виберіть {f.profile.name} для ролі. Маніфест збережено: {f.profile.manifest_path}'
        if language == 'uk' else
        f'OmniVoice voice registered. Reload the local voice list and select {f.profile.name} for the role. Manifest saved at {f.profile.manifest_path}')
    assert f.fields == original


def assert_consent(fixture, language):
    prompt, = fixture.prompts
    assert prompt.title == ('Дозвіл на локальне використання голосу' if language == 'uk' else 'Local voice permission')
    assert prompt.style == fixture.view.wx.YES_NO | fixture.view.wx.NO_DEFAULT | fixture.view.wx.ICON_QUESTION
    prompt.SetYesNoLabels.assert_called_once_with(
        'Так (&Y)' if language == 'uk' else '&Yes', 'Ні (&N)' if language == 'uk' else '&No')
    assert prompt.destroyed


def assert_registration(fixture, operation_prefix):
    fixture.create_store.assert_called_once_with(fixture.view.controller.private_root)
    fixture.store.register.assert_called_once_with(
        fixture.manifest, expected_sha256='a' * 64, cancelled=fixture.lease.cancelled)
    fixture.view.controller._resource_broker.assert_called_once_with(cancelled=fixture.view.cancelled.is_set)
    assert fixture.broker.reserve.call_args.kwargs['operation_id'].startswith(operation_prefix)
    assert fixture.broker.reserve.call_args.kwargs['cancelled'] == fixture.view.cancelled.is_set
    assert fixture.view._message.call_args.kwargs == {'focus': True}


@pytest.mark.parametrize('module', [named, omni])
@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('answer', [3, 5])
def test_declining_or_closing_consent_never_registers(monkeypatch, tmp_path, module, language, answer):
    f = registration_fixture(monkeypatch, tmp_path, language, module, consent_result=answer)
    start(f, module, recordings=(f.recording,))
    assert_consent(f, language)
    f.prepare.assert_not_called()
    f.store.register.assert_not_called()
    f.view.controller._resource_broker.assert_not_called()
    f.view._message.assert_not_called()
    assert f.view._run.call_count == (1 if module is named else 0)


@pytest.mark.parametrize(('module', 'stage'), [
    (named, 'choices'), (named, 'picker'), (named, 'fields'), (omni, 'fields'), (omni, 'picker'),
])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_cancelled_input_dialogs_are_destroyed_without_requesting_permission(
        monkeypatch, tmp_path, module, stage, language):
    f = registration_fixture(monkeypatch, tmp_path, language, module,
        choice_result=5 if stage == 'choices' else 1,
        picker_result=5 if stage == 'picker' else 1, fields_result=stage != 'fields')
    start(f, module)
    assert not f.prompts
    assert all(control.destroyed for control in f.choices + f.pickers)
    f.prepare.assert_not_called()
    f.create_store.assert_not_called()
    f.view.controller._resource_broker.assert_not_called()
    assert f.view._run.call_count == (1 if module is named else 0)


@pytest.mark.parametrize('module', [named, omni])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_library_overlap_still_fails_before_consent_with_localized_explanation(monkeypatch, tmp_path, module, language):
    f = registration_fixture(monkeypatch, tmp_path, language, module)
    f.store.library_root = f.parent
    with pytest.raises(ValueError) as caught:
        start(f, module)
    assert str(caught.value) == ('Зберігайте приватний голосовий профіль у папці поза бібліотекою.'
        if language == 'uk' else 'Keep the private voice profile in a folder separate from the library.')
    assert not f.prompts
    f.prepare.assert_not_called()
    f.store.register.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('selection', ['none_available', 'empty', 'duplicate_language'])
def test_missing_or_duplicate_carriers_keep_the_guard_and_localized_message(monkeypatch, tmp_path, language, selection):
    f = registration_fixture(monkeypatch, tmp_path, language, named)
    if selection == 'none_available':
        f.registry.voices.return_value = ()
    elif selection == 'empty':
        f.selected[:] = []
    else:
        duplicate = SimpleNamespace(id='another', name='Other {user}', languages=('UK',),
                                    engine='plain', available=True)
        f.registry.voices.return_value = (*f.rows, duplicate)
        f.selected[:] = [0, 2]
    with pytest.raises(ValueError) as caught:
        start(f, named)
    if selection == 'none_available':
        assert str(caught.value) == (
            'Перед підготовкою голосу OpenVoice виберіть або зареєструйте локальний базовий голос.'
            if language == 'uk' else 'Choose or register a local carrier voice before preparing an OpenVoice voice.')
    else:
        assert str(caught.value) == ('Виберіть рівно один базовий голос для кожної мови, яку хочете зареєструвати.'
            if language == 'uk' else 'Select exactly one carrier voice for each language you want to register.')
    assert not f.pickers and not f.prompts
    assert all(control.destroyed for control in f.choices)
    f.prepare.assert_not_called()


def test_pending_close_does_not_open_any_registration_dialog(monkeypatch, tmp_path):
    f = registration_fixture(monkeypatch, tmp_path, 'uk', named)
    f.view.close_pending = True
    start(f, named)
    assert not f.choices and not f.pickers and not f.prompts
    f.dialogs.fields.assert_not_called()
    f.prepare.assert_not_called()
