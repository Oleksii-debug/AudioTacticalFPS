"""Enroll an authorized OmniVoice reference through the existing local registry."""
from pathlib import Path
from uuid import uuid4

from ..audio import omnivoice_avx2 as avx2
from ..audio import omnivoice_avx2_contract as contract
from ..audio.kx47_omnivoice import _languages, prepare_profile
from ..audio.jobs import checked_directory, regular_file
from ..audio.model_manifest import LocalModelManifest, ModelManifestError, local_path
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs, localize_dialog_buttons
from .studio_dialog_language import dialog_translator

_UK = {
    'Register a local OmniVoice GGUF voice': 'Зареєструвати локальний голос OmniVoice GGUF',
    'Voice name in the voice list': 'Назва голосу в списку голосів',
    'Local OmniVoice voice': 'Локальний голос OmniVoice',
    'New folder for this voice revision': 'Нова папка для цієї ревізії голосу',
    'Exact transcript in the reference language': 'Точний транскрипт мовою референсу',
    'Target language codes, separated by commas': 'Коди цільових мов, розділені комами',
    'Local device, CPU or explicit Vulkan device': 'Локальний пристрій: CPU або явно вибраний пристрій Vulkan',
    'Choose which languages this voice will offer.': 'Виберіть мови, які пропонуватиме цей голос.',
    'OmniVoice languages': 'Мови OmniVoice',
    'All languages declared by this engine ({count})': 'Усі мови, оголошені цим рушієм ({count})',
    'Choose specific language codes': 'Вибрати конкретні коди мов',
    'Choose one language option from the list.': 'Виберіть один варіант мов зі списку.',
    'This voice will offer all {count} languages declared by the local engine.':
        'Цей голос пропонуватиме всі {count} мов, оголошених локальним рушієм.',
    'Enter only the language codes you want this voice to offer.':
        'Вкажіть лише ті коди мов, які має пропонувати цей голос.',
    'Choose a private parent folder separate from the library':
        'Виберіть приватну батьківську папку окремо від бібліотеки',
    'Keep the private voice profile in a folder separate from the library.':
        'Зберігайте приватний голосовий профіль в окремій від бібліотеки папці.',
    'The selected library changed. Open voice registration again.':
        'Вибрана бібліотека змінилася. Відкрийте реєстрацію голосу ще раз.',
    'The selected toolkit manifest is too large or has a hard-link alias.':
        'Маніфест вибраного рушія завеликий або має жорстке посилання.',
    'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.':
        'Підтвердьте дозвіл на використання референсу цього мовця та особисте некомерційне використання локальних ваг GGUF.',
    'Choose a new folder for this voice revision.': 'Виберіть нову папку для цієї версії голосу.',
    'Local voice permission': 'Дозвіл на використання локального голосу',
    'Voice registration cancelled.': 'Реєстрацію голосу скасовано.',
    'OmniVoice voice registered. Reload the local voice list and select {name} for the role. Manifest saved at {path}':
        'Голос OmniVoice зареєстровано. Оновіть список локальних голосів і виберіть {name} для ролі. Маніфест збережено за шляхом {path}',
    'Checking and registering the local OmniVoice GGUF profile':
        'Перевірка й реєстрація локального профілю OmniVoice GGUF',
}


def _toolkit_header(toolkit, tr):
    """Read only the bounded manifest; complete asset verification stays in work()."""
    root = checked_directory(local_path(toolkit))
    path = root / contract.TOOLKIT_MANIFEST
    try:
        info = regular_file(path)
    except FileNotFoundError:
        return root, None
    if info.st_size > 65536 or info.st_nlink != 1:
        raise ModelManifestError(tr('The selected toolkit manifest is too large or has a hard-link alias.'))
    return root, avx2._toolkit(LocalModelManifest.load(path, engine=avx2.ENGINE, max_bytes=65536))


def show_omnivoice(studio, toolkit, recording):
    wx, window = studio.wx, studio.dialog
    controller = studio.controller
    job_token = getattr(studio, '_job_token', None)
    selected_library = Path(controller.private_root)

    def abandoned():
        return (studio.cancelled.is_set() or getattr(studio, 'close_pending', False)
                or getattr(studio, 'closed', False) or getattr(studio, 'busy', False)
                or studio.dialog is not window or studio.controller is not controller
                or getattr(studio, '_job_token', None) is not job_token
                or Path(controller.private_root) != selected_library)

    if abandoned():
        return
    tr = dialog_translator(getattr(studio, 'parent', window), _UK)
    store = EngineProfileStore(selected_library)
    toolkit, header = _toolkit_header(toolkit, tr)
    all_languages = False
    if header is not None:
        chooser = wx.SingleChoiceDialog(window, tr('Choose which languages this voice will offer.'),
            tr('OmniVoice languages'), [
                tr('All languages declared by this engine ({count})', count=len(contract.LANGUAGES)),
                tr('Choose specific language codes')])
        try:
            chooser.SetSelection(0)
            localize_dialog_buttons(chooser, getattr(studio, 'parent', window), wx)
            if chooser.ShowModal() != wx.ID_OK or abandoned():
                return
            selected = chooser.GetSelection()
            if type(selected) is not int or selected not in (0, 1):
                raise ValueError(tr('Choose one language option from the list.'))
            all_languages = selected == 0
        finally:
            chooser.Destroy()
        if abandoned():
            return
    rows = [
        ('name', tr('Voice name in the voice list'), tr('Local OmniVoice voice'), False),
        ('folder', tr('New folder for this voice revision'), 'omnivoice-profile', False),
        ('transcript', tr('Exact transcript in the reference language'), '', True),
    ]
    if not all_languages:
        rows.append(('languages', tr('Target language codes, separated by commas'), 'uk, en', False))
    if header is None:
        rows.append(('device', tr('Local device, CPU or explicit Vulkan device'), 'CPU', False))
    explanation = (tr('This voice will offer all {count} languages declared by the local engine.',
                      count=len(contract.LANGUAGES)) if all_languages else
                   tr('Enter only the language codes you want this voice to offer.'))
    fields = NativeDialogs().fields(window, tr('Register a local OmniVoice GGUF voice'), tuple(rows), explanation)
    if fields is None or abandoned():
        return
    languages = (contract.catalog.declared_ids() if all_languages else
                 _languages(tuple(value.strip() for value in fields['languages'].split(',')),
                            frozenset(contract.LANGUAGES) if header is not None else None))
    device = 'CPU-AVX2' if header is not None else fields['device'].strip()
    folder = filename_component(fields['folder'])
    picker = wx.DirDialog(window, tr('Choose a private parent folder separate from the library'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        localize_dialog_buttons(picker, getattr(studio, 'parent', window), wx)
        if picker.ShowModal() != wx.ID_OK or abandoned():
            return
        destination = local_path(Path(picker.GetPath()) / folder, must_exist=False)
    finally:
        picker.Destroy()
    if abandoned():
        return
    if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
        raise ValueError(tr('Keep the private voice profile in a folder separate from the library.'))
    if destination.exists():
        raise FileExistsError(tr('Choose a new folder for this voice revision.'))
    check = wx.MessageDialog(window,
        tr('Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.'),
        tr('Local voice permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        if check.ShowModal() != wx.ID_YES or abandoned():
            return
    finally:
        check.Destroy()
    if abandoned():
        return

    def check_library():
        if studio.controller is not controller or Path(controller.private_root) != selected_library:
            raise ValueError(tr('The selected library changed. Open voice registration again.'))
        store._root()

    def work():
        check_library()
        stopped = studio.cancelled.is_set
        broker = controller._resource_broker(cancelled=stopped)
        budget = ResourceRequest(cpu_slots=1, disk_path=destination.parent, disk_bytes=4 * 1024**2)
        with broker.reserve(budget, operation_id='register-omnivoice:' + uuid4().hex,
                            cancelled=stopped) as lease:
            def cancelled():
                check_library()
                return lease.cancelled()
            if cancelled():
                raise InterruptedError(tr('Voice registration cancelled.'))
            if header is not None:
                avx2._toolkit(LocalModelManifest.load(header.path, engine=avx2.ENGINE,
                    expected_sha256=header.manifest_sha256, max_bytes=65536))
            manifest, manifest_sha = prepare_profile(recording, fields['transcript'], toolkit, destination,
                name=fields['name'], languages=languages, device=device,
                authorized=True, cancelled=cancelled, return_manifest_sha=True)
            profile = store.register(manifest, expected_sha256=manifest_sha, cancelled=cancelled)
            check_library()
            return profile

    def finished(profile):
        check_library()
        studio._message(tr(
            'OmniVoice voice registered. Reload the local voice list and select {name} for the role. Manifest saved at {path}',
            name=profile.name, path=profile.manifest_path), focus=True)

    return studio._run('Checking and registering the local OmniVoice GGUF profile', work, finished)
