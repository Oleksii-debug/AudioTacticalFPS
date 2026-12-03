"""Owned OpenVoice prompt language and literal data handoff; no engine or native GUI."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library.ui import kx47_named_voice_dialog as ui


def view(monkeypatch, tmp_path, language, *, consent=True):
    library = tmp_path / 'library'
    parent = tmp_path / 'voice-profiles'
    parent.mkdir()
    carrier = NS(id='carrier/{literal}&id', name='Music', engine='carrier',
                 languages=('uk', 'en_US'), available=True)
    registry = NS(engines={'carrier': object()}, voices=lambda **kwargs: (carrier,))
    lease = NS(cancelled=lambda: False)
    reservations = []
    def reserve(request, **kwargs):
        reservations.append((request, kwargs))
        return nullcontext(lease)
    broker = NS(limits=NS(memory_bytes=128 * 1024**2), reserve=reserve)
    controller = NS(private_root=library, _registry=lambda: registry,
                    _resource_broker=lambda **kwargs: broker)
    choices = Mock()
    choices.ShowModal.return_value = 1
    choices.GetSelections.return_value = [0, 1]
    picker = Mock()
    picker.ShowModal.return_value = 1
    picker.GetPath.return_value = str(parent)
    permission = Mock()
    permission.ShowModal.return_value = 2 if consent else 0
    wx = NS(MultiChoiceDialog=Mock(return_value=choices),
            DirDialog=Mock(return_value=picker), MessageDialog=Mock(return_value=permission),
            ID_OK=1, ID_YES=2, DD_DIR_MUST_EXIST=4, YES_NO=8, NO_DEFAULT=16, ICON_QUESTION=32)
    fields = Mock(return_value={'name': 'Music', 'folder': 'new-voice'})
    monkeypatch.setattr(ui, 'NativeDialogs', lambda: NS(fields=fields))
    manifest = parent / 'new-voice' / 'model-manifest.json'
    profile = NS(name='Music', manifest_path=str(parent / 'path {literal}&name.json'))
    store = NS(library_root=library, register=Mock(return_value=profile))
    store_factory = Mock(return_value=store)
    monkeypatch.setattr(ui, 'EngineProfileStore', store_factory)
    prepare = Mock(return_value=(manifest, 'a' * 64))
    monkeypatch.setattr(ui, 'prepare_named_voice', prepare)
    jobs = []
    def run(title, work, done):
        jobs.append(title)
        done(work())
    studio = NS(wx=wx, dialog=object(), parent=NS(ui_language=language), controller=controller,
                close_pending=False, cancelled=NS(is_set=lambda: False), _run=run, _message=Mock())
    return NS(studio=studio, wx=wx, fields=fields, store=store, store_factory=store_factory,
              prepare=prepare, registry=registry, carrier=carrier, parent=parent, manifest=manifest,
              profile=profile, lease=lease, jobs=jobs, reservations=reservations,
              choices=choices, picker=picker, permission=permission)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('origin', ['recordings', 'embedding'])
def test_owned_prompts_use_ui_language_without_translating_voice_names_or_handoff(
        monkeypatch, tmp_path, language, origin):
    context = view(monkeypatch, tmp_path, language)
    toolkit = tmp_path / 'KX-47 {literal}'
    embedding = tmp_path / 'reference {literal}.npz' if origin == 'embedding' else None
    recordings = (tmp_path / 'speaker {literal}.wav',) if origin == 'recordings' else None
    ui.show_named_voice(context.studio, toolkit, embedding, recordings=recordings)

    args, kwargs = context.wx.MultiChoiceDialog.call_args
    assert args[2] == ('Базові голоси за мовами' if language == 'uk' else 'Voice carriers by language')
    assert kwargs['choices'] == ['uk — Music', 'en_US — Music']
    assert context.fields.call_args.args[1] == (
        'Назвіть локальний голос OpenVoice' if language == 'uk' else 'Name the local OpenVoice voice')
    definitions = context.fields.call_args.args[2]
    assert definitions[0][1] == ('Назва голосу у списку голосів' if language == 'uk'
                                 else 'Voice name in the voice list')
    assert definitions[0][2] == 'Local OpenVoice voice'
    assert definitions[1][2] == 'openvoice-profile'
    permission = context.wx.MessageDialog.call_args.args
    if language == 'uk':
        assert permission[2] == 'Дозвіл на локальне використання голосу'
        assert ('ці записи' if origin == 'recordings' else 'цей голосовий профіль') in permission[1]
    else:
        assert permission[2] == 'Local voice permission'
        subject = 'these recordings to clone the speaker’s voice' if origin == 'recordings' else 'this voice embedding'
        assert permission[1] == f'Confirm that you may use {subject} for local synthesis.'
    assert permission[3] & context.wx.NO_DEFAULT

    context.prepare.assert_called_once()
    prepared_args, prepared = context.prepare.call_args
    assert prepared_args == (embedding, toolkit, context.parent / 'new-voice')
    assert prepared['name'] == 'Music'
    assert prepared['carriers'] == {'uk': context.carrier.id, 'en-us': context.carrier.id}
    assert prepared['registry'] is context.registry
    assert prepared['recordings'] is recordings and prepared['authorized'] is True
    assert prepared['return_manifest_sha'] is True
    context.store_factory.assert_called_once_with(context.studio.controller.private_root)
    context.store.register.assert_called_once_with(
        context.manifest, expected_sha256='a' * 64, cancelled=context.lease.cancelled)
    context.studio._message.assert_called_once()
    message = context.studio._message.call_args.args[0]
    assert 'Music' in message and 'en-us, uk' in message and context.profile.manifest_path in message
    assert 'Музика' not in message
    assert message.startswith('Голос OpenVoice зареєстровано.' if language == 'uk'
                              else 'OpenVoice voice registered.')
    assert context.studio._message.call_args.kwargs == {'focus': True}
    assert context.jobs == (
        ['Пошук установлених базових голосів', 'Реєстрація локального профілю OpenVoice']
        if language == 'uk' else ['Finding installed carrier voices', 'Registering the local OpenVoice profile'])
    for dialog in (context.choices, context.picker, context.permission):
        dialog.Destroy.assert_called_once()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_declining_localized_permission_does_not_enroll_or_register(monkeypatch, tmp_path, language):
    context = view(monkeypatch, tmp_path, language, consent=False)
    ui.show_named_voice(context.studio, tmp_path / 'KX-47',
                        recordings=(tmp_path / 'reference.wav',))
    assert context.wx.MessageDialog.call_args.args[3] & context.wx.NO_DEFAULT
    context.prepare.assert_not_called()
    context.store.register.assert_not_called()
    context.studio._message.assert_not_called()
    assert len(context.jobs) == 1 and context.reservations == []
    context.permission.Destroy.assert_called_once()
