"""Enroll one authorized reference in the existing local voice registry."""
from pathlib import Path
from uuid import uuid4

from ..audio.kx47_omnivoice import prepare_profile
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


_UK = {
    'Register a local OmniVoice GGUF voice': 'Реєстрація локального голосу OmniVoice GGUF',
    'Voice name in the voice list': 'Назва голосу в списку голосів',
    'New folder for this voice revision': 'Нова папка для цієї версії голосу',
    'Exact transcript in the reference language': 'Дослівний текст мовою еталонного запису',
    'Target language codes, separated by commas': 'Коди мов синтезу через кому',
    'Local device, CPU or explicit Vulkan device': 'Локальний пристрій: CPU або явно вказаний пристрій Vulkan',
    'Choose a private parent folder separate from the library':
        'Виберіть приватну батьківську папку поза бібліотекою',
    'Keep the private voice profile in a folder separate from the library.':
        'Зберігайте приватний голосовий профіль у папці поза бібліотекою.',
    'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.':
        'Підтвердьте дозвіл на використання цього еталонного запису мовця та особисте некомерційне використання локальних ваг моделі GGUF.',
    'Local voice permission': 'Дозвіл на локальне використання голосу',
    '&Yes': 'Так (&Y)',
    '&No': 'Ні (&N)',
    'OmniVoice voice registered. Reload the local voice list and select {name} for the role. Manifest saved at {path}':
        'Голос OmniVoice зареєстровано. Оновіть список локальних голосів і виберіть {name} для ролі. Маніфест збережено: {path}',
    'Checking and registering the local OmniVoice GGUF profile':
        'Перевірка й реєстрація локального профілю OmniVoice GGUF',
}


def show_omnivoice(studio, toolkit, recording):
    wx, window = studio.wx, studio.dialog
    t = dialog_translator(window, _UK)
    fields = NativeDialogs().fields(window, t('Register a local OmniVoice GGUF voice'), (
        ('name', t('Voice name in the voice list'), 'Local OmniVoice voice', False),
        ('folder', t('New folder for this voice revision'), 'omnivoice-profile', False),
        ('transcript', t('Exact transcript in the reference language'), '', True),
        ('languages', t('Target language codes, separated by commas'), 'uk, en', False),
        ('device', t('Local device, CPU or explicit Vulkan device'), 'CPU', False),
    ))
    if fields is None:
        return
    picker = wx.DirDialog(window, t('Choose a private parent folder separate from the library'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK:
            return
        destination = Path(picker.GetPath()) / filename_component(fields['folder'])
    finally:
        picker.Destroy()
    store = EngineProfileStore(studio.controller.private_root)
    if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
        raise ValueError(t('Keep the private voice profile in a folder separate from the library.'))
    check = wx.MessageDialog(window,
        t('Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.'),
        t('Local voice permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        check.SetYesNoLabels(t('&Yes'), t('&No'))
        if check.ShowModal() != wx.ID_YES:
            return
    finally:
        check.Destroy()
    languages = tuple(value.strip() for value in fields['languages'].split(','))

    def work():
        stopped = studio.cancelled.is_set
        broker = studio.controller._resource_broker(cancelled=stopped)
        budget = ResourceRequest(cpu_slots=1, disk_path=destination.parent, disk_bytes=4 * 1024**2)
        with broker.reserve(budget, operation_id='register-omnivoice:' + uuid4().hex,
                            cancelled=stopped) as lease:
            manifest, manifest_sha = prepare_profile(recording, fields['transcript'], toolkit, destination,
                name=fields['name'], languages=languages, device=fields['device'].strip(),
                authorized=True, cancelled=lease.cancelled, return_manifest_sha=True)
            return store.register(manifest, expected_sha256=manifest_sha, cancelled=lease.cancelled)

    def finished(profile):
        studio._message(t('OmniVoice voice registered. Reload the local voice list and select {name} for the role. Manifest saved at {path}',
                          name=profile.name, path=profile.manifest_path), focus=True)

    studio._run(t('Checking and registering the local OmniVoice GGUF profile'), work, finished)
