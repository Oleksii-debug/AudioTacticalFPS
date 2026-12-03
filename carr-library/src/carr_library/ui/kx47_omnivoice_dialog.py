"""Enroll an authorized reference through its explicit local voice runtime."""
import os
from pathlib import Path
from uuid import uuid4

from ..audio.jobs import checked_directory
from ..audio.kx47_omnivoice import prepare_profile
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


_UK = {
    'Register a local OmniVoice GGUF voice': 'Зареєструвати локальний голос OmniVoice GGUF',
    'Create a multilingual CPU voice': 'Створити багатомовний голос на CPU',
    'Voice name in the voice list': 'Назва голосу в списку',
    'Local OmniVoice voice': 'Локальний голос OmniVoice',
    'New folder for this voice revision': 'Нова тека для цієї версії голосу',
    'Exact transcript in the reference language': 'Точний текст мовою запису',
    'Target language codes, separated by commas': 'Коди мов синтезу, розділені комами',
    'Local device, CPU or explicit Vulkan device': 'Локальний пристрій: CPU або пристрій Vulkan',
    'Choose a private parent folder separate from the library': 'Виберіть особисту батьківську теку окремо від бібліотеки',
    'Keep the private voice profile in a folder separate from the library.': 'Зберігайте особистий голосовий профіль у теці окремо від бібліотеки.',
    'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.':
        'Підтвердьте дозвіл на використання цього запису мовця та особисте некомерційне використання локальної моделі GGUF.',
    'Local voice permission': 'Дозвіл на використання голосу',
    'The selected voice profile folder changed. Choose it again.': 'Вибрана тека голосового профілю змінилася. Виберіть її знову.',
    '{name} is registered. Reload the local voice list and choose this voice for the project.':
        'Голос «{name}» зареєстровано. Оновіть список локальних голосів і виберіть його для проєкту.',
    'Choose the installed OmniVoice CPU package': 'Виберіть установлений пакет OmniVoice CPU',
    'Choose the authorized voice recording': 'Виберіть запис голосу, на використання якого ви маєте дозвіл',
    'PCM WAV (*.wav)|*.wav': 'Запис PCM WAV (*.wav)|*.wav',
    'Voice output languages': 'Мови синтезу голосу',
    'Choose the languages for this voice.': 'Виберіть мови для цього голосу.',
    'Ukrainian and English': 'Українська й англійська',
    'Ukrainian': 'Українська',
    'English': 'Англійська',
    'Other languages declared by this package': 'Інші мови, заявлені в цьому пакеті',
    'Use a clear 3–30 second mono PCM16 WAV recording at 24 kHz and its exact transcript.':
        'Використовуйте чіткий монофонічний запис PCM16 WAV тривалістю 3–30 секунд із частотою 24 кГц і його точний текст.',
}


def _current(studio):
    return not getattr(studio, 'busy', False) and not getattr(studio, 'closed', False)


def _translator(studio):
    return dialog_translator(getattr(studio, 'parent', studio.dialog), _UK)


def show_cpu_omnivoice(studio):
    """Choose a supplied CPU package and reference using native controls only."""
    if not _current(studio):
        return
    from ..audio.omnivoice_cpu_runtime import PROFILE_ID

    wx, window, translate = studio.wx, studio.dialog, _translator(studio)
    picker = wx.DirDialog(window, translate('Choose the installed OmniVoice CPU package'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK or not _current(studio):
            return
        toolkit = Path(picker.GetPath())
    finally:
        picker.Destroy()
    picker = wx.FileDialog(window, translate('Choose the authorized voice recording'),
        wildcard=translate('PCM WAV (*.wav)|*.wav'),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK or not _current(studio):
            return
        recording = Path(picker.GetPath())
    finally:
        picker.Destroy()
    choices = ('Ukrainian and English', 'Ukrainian', 'English',
               'Other languages declared by this package')
    selected = NativeDialogs().choose(window, translate('Voice output languages'),
        translate('Choose the languages for this voice.'), [translate(value) for value in choices])
    if selected is None or not _current(studio):
        return
    if type(selected) is not int or not 0 <= selected < len(choices):
        raise ValueError('Choose an explicit voice language selection.')
    languages = (('uk', 'en'), ('uk',), ('en',), None)[selected]
    return show_omnivoice(studio, toolkit, recording,
                          runtime_profile=PROFILE_ID, languages=languages)


def show_omnivoice(studio, toolkit, recording, *, runtime_profile=None, languages=None):
    """Use the existing cancellable Studio worker for both explicit profiles."""
    if not _current(studio):
        return
    cpu = runtime_profile is not None
    if cpu:
        from ..audio.omnivoice_cpu_runtime import PROFILE_ID
        if runtime_profile != PROFILE_ID:
            raise ValueError('Choose the explicit OmniVoice CPU runtime profile.')
    wx, window, translate = studio.wx, studio.dialog, _translator(studio)
    fields = [
        ('name', translate('Voice name in the voice list'), translate('Local OmniVoice voice'), False),
        ('folder', translate('New folder for this voice revision'), 'omnivoice-profile', False),
        ('transcript', translate('Exact transcript in the reference language'), '', True),
    ]
    if languages is None:
        fields.append(('languages', translate('Target language codes, separated by commas'), 'uk, en', False))
    if not cpu:
        fields.append(('device', translate('Local device, CPU or explicit Vulkan device'), 'CPU', False))
    values = NativeDialogs().fields(window,
        translate('Create a multilingual CPU voice' if cpu else 'Register a local OmniVoice GGUF voice'),
        tuple(fields),
        explanation=translate('Use a clear 3–30 second mono PCM16 WAV recording at 24 kHz and its exact transcript.'))
    if values is None or not _current(studio):
        return
    # Freeze this submission before entering the shared background worker.
    values = dict(values)
    languages = (tuple(value.strip() for value in values['languages'].split(','))
                 if languages is None else tuple(languages))
    device = 'CPU' if cpu else values['device'].strip()
    toolkit, recording = Path(toolkit), Path(recording)
    picker = wx.DirDialog(window, translate('Choose a private parent folder separate from the library'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK or not _current(studio):
            return
        destination = checked_directory(Path(picker.GetPath())) / filename_component(values['folder'])
        parent_identity = checked_directory(destination.parent).stat()
    finally:
        picker.Destroy()
    store = EngineProfileStore(studio.controller.private_root)
    if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
        raise ValueError(translate('Keep the private voice profile in a folder separate from the library.'))
    check = wx.MessageDialog(window, translate(
        'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.'),
        translate('Local voice permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        if check.ShowModal() != wx.ID_YES or not _current(studio):
            return
    finally:
        check.Destroy()

    def work():
        if not os.path.samestat(parent_identity, checked_directory(destination.parent).stat()):
            raise ValueError(translate('The selected voice profile folder changed. Choose it again.'))
        stopped = studio.cancelled.is_set
        broker = studio.controller._resource_broker(cancelled=stopped)
        budget = ResourceRequest(cpu_slots=1, disk_path=destination.parent, disk_bytes=4 * 1024**2)
        with broker.reserve(budget, operation_id='register-omnivoice:' + uuid4().hex,
                            cancelled=stopped) as lease:
            manifest, manifest_sha = prepare_profile(recording, values['transcript'], toolkit, destination,
                name=values['name'], languages=languages, device=device,
                authorized=True, cancelled=lease.cancelled, return_manifest_sha=True,
                runtime_profile=runtime_profile)
            return store.register(manifest, expected_sha256=manifest_sha, cancelled=lease.cancelled)

    def finished(profile):
        studio._message(translate(
            '{name} is registered. Reload the local voice list and choose this voice for the project.',
            name=profile.name), focus=True)

    return studio._run('Checking and registering the local OmniVoice GGUF profile', work, finished)
