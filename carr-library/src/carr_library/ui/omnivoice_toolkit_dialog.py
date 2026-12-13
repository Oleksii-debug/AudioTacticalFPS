"""Prepare supplied OmniVoice files through the ordinary cancellable Studio job."""
from pathlib import Path
from uuid import uuid4

from ..audio import omnivoice_avx2_setup as setup
from ..audio.model_manifest import local_path
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator

_UK = {
    'Choose the supplied OmniVoice runtime archive': 'Виберіть наданий архів рушія OmniVoice',
    'ZIP archive (*.zip)|*.zip': 'Архів ZIP (*.zip)|*.zip',
    'Choose the OmniVoice base model file': 'Виберіть файл основної моделі OmniVoice',
    'Choose the OmniVoice audio tokenizer file': 'Виберіть файл аудіотокенізатора OmniVoice',
    'GGUF model (*.gguf)|*.gguf': 'Модель GGUF (*.gguf)|*.gguf',
    'Set up local OmniVoice': 'Налаштування локального OmniVoice',
    'New folder name': 'Назва нової папки',
    'The selected files will be checked and copied into a new local folder.':
        'Вибрані файли буде перевірено й скопійовано до нової локальної папки.',
    'Choose a parent folder for OmniVoice': 'Виберіть батьківську папку для OmniVoice',
    'Choose a toolkit folder separate from the library.':
        'Виберіть папку рушія окремо від бібліотеки.',
    'The selected library changed. Open OmniVoice setup again.':
        'Вибрана бібліотека змінилася. Відкрийте налаштування OmniVoice ще раз.',
    'Confirm personal, noncommercial use of the selected OmniVoice model files.':
        'Підтвердьте особисте некомерційне використання вибраних файлів моделей OmniVoice.',
    'OmniVoice model permission': 'Дозвіл на використання моделі OmniVoice',
    '&Yes, I confirm': 'Так, підтверджую (&Y)',
    '&No, I do not confirm': 'Ні, не підтверджую (&N)',
    'Local OmniVoice files are ready.\n{folder}\nChoose Register a multilingual OmniVoice voice to add your authorized reference.':
        'Локальні файли OmniVoice підготовлено.\n{folder}\nВиберіть реєстрацію багатомовного голосу OmniVoice, щоб додати дозволений голосовий референс.',
}


def _window_alive(window):
    try:
        deleting = getattr(window, 'IsBeingDeleted', None)
        return bool(window) and (not callable(deleting) or not deleting())
    except (RuntimeError, ReferenceError):
        return False


def show_toolkit_setup(studio, *, continued=False):
    """Start an explicit setup or continue the already admitted voice menu."""
    if (studio.busy or studio.closed or getattr(studio, 'close_pending', False)
            or getattr(studio, '_omnivoice_setup_active', False)
            or not _window_alive(studio.dialog)):
        return
    if continued:
        # The outer voice command already cleared its old Stop. Never clear
        # a new Stop between that menu and this sequence of native dialogs.
        if studio.cancelled.is_set():
            return
    else:
        studio.cancelled.clear()
    studio._omnivoice_setup_active = True
    try:
        return _show_toolkit_setup(studio)
    finally:
        studio._omnivoice_setup_active = False


def _show_toolkit_setup(studio):
    wx, parent = studio.wx, studio.dialog
    controller = studio.controller
    selected_library = Path(controller.private_root)
    job_token = getattr(studio, '_job_token', None)
    tr = dialog_translator(getattr(studio, 'parent', parent), _UK)

    def abandoned():
        return (studio.busy or studio.closed or getattr(studio, 'close_pending', False)
                or studio.cancelled.is_set() or studio.dialog is not parent
                or not _window_alive(parent) or studio.controller is not controller
                or getattr(studio, '_job_token', None) is not job_token
                or Path(controller.private_root) != selected_library)

    def file(title, wildcard):
        if abandoned():
            return None
        picker = wx.FileDialog(parent, tr(title), wildcard=tr(wildcard),
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if picker.ShowModal() != wx.ID_OK or abandoned():
                return None
            path = Path(picker.GetPath())
        finally:
            picker.Destroy()
        return None if abandoned() else path

    artifact = file('Choose the supplied OmniVoice runtime archive', 'ZIP archive (*.zip)|*.zip')
    if artifact is None:
        return
    model = file('Choose the OmniVoice base model file', 'GGUF model (*.gguf)|*.gguf')
    if model is None:
        return
    tokenizer = file('Choose the OmniVoice audio tokenizer file', 'GGUF model (*.gguf)|*.gguf')
    if tokenizer is None:
        return
    fields = NativeDialogs().fields(parent, tr('Set up local OmniVoice'), (
        ('folder', tr('New folder name'), 'omnivoice-cpu', False),
    ), tr('The selected files will be checked and copied into a new local folder.'))
    if fields is None or abandoned():
        return
    folder = filename_component(fields['folder'])
    picker = wx.DirDialog(parent, tr('Choose a parent folder for OmniVoice'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK or abandoned():
            return
        destination = local_path(Path(picker.GetPath()) / folder, must_exist=False)
    finally:
        picker.Destroy()
    if abandoned():
        return
    store = EngineProfileStore(selected_library)
    if (destination.is_relative_to(store.library_root)
            or store.library_root.is_relative_to(destination)):
        raise ValueError(tr('Choose a toolkit folder separate from the library.'))
    question = wx.MessageDialog(parent,
        tr('Confirm personal, noncommercial use of the selected OmniVoice model files.'),
        tr('OmniVoice model permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        question.SetYesNoLabels(tr('&Yes, I confirm'), tr('&No, I do not confirm'))
        if question.ShowModal() != wx.ID_YES or abandoned():
            return
    finally:
        question.Destroy()
    if abandoned():
        return

    def check_library():
        if studio.controller is not controller or Path(controller.private_root) != selected_library:
            raise ValueError(tr('The selected library changed. Open OmniVoice setup again.'))
        store._root()

    def work():
        check_library()
        stopped = studio.cancelled.is_set
        broker = controller._resource_broker(cancelled=stopped)
        request = ResourceRequest(cpu_slots=1, memory_bytes=broker.limits.memory_bytes,
            disk_path=destination.parent, disk_bytes=setup.required_disk_bytes())
        with broker.reserve(request, operation_id='setup-omnivoice:' + uuid4().hex,
                            cancelled=stopped) as lease:
            def cancelled():
                check_library()
                return lease.cancelled()
            lease.checkpoint()
            return setup.prepare(artifact, model, tokenizer, destination,
                personal_noncommercial=True, cancelled=cancelled)

    def finished(receipt):
        check_library()
        studio._message(tr(
            'Local OmniVoice files are ready.\n{folder}\nChoose Register a multilingual OmniVoice voice to add your authorized reference.',
            folder=str(Path(receipt['manifest']).parent)), focus=True)

    return studio._run('Preparing local OmniVoice files', work, finished)
