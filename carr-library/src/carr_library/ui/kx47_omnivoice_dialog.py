"""Native, explicit two-step review of a private OmniVoice reference."""
from dataclasses import dataclass
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..audio import kx47_omnivoice as omni
from ..audio.engines import _cancelled
from ..audio.jobs import checked_directory
from ..audio.model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path
from ..audio.paths import filename_component
from ..operations import ResourceBroker, ResourceRequest
from ..runtime_settings import _label
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


@dataclass(frozen=True)
class ReferenceReview:
    runtime: Path
    runtime_sha256: str
    recording: Path
    transcript: Path
    destination: Path
    parent: os.stat_result
    library: Path
    name: str
    files: tuple
    warnings: tuple
    languages: tuple
    frames: int
    sample_rate: int
    peak: float
    device: str


def review_reference(runtime_manifest, recording, transcript, destination, *,
                     library_root, name, authorized, cancelled=lambda: False):
    """Measure exact private copies; do not retain them or run the model."""
    if authorized is not True:
        raise PermissionError('Confirm authorization before reviewing a local voice reference.')
    _cancelled(cancelled)
    runtime = LocalModelManifest.load(runtime_manifest, engine=omni.ENGINE)
    _, device, languages = omni.runtime_parameters(runtime)
    name = _label(name)
    recording, transcript = local_path(recording), local_path(transcript)
    destination = local_path(destination, must_exist=False)
    library = local_path(library_root)
    for root in (runtime.root, library):
        if destination.is_relative_to(root) or root.is_relative_to(destination):
            raise ModelManifestError('Keep the shared runtime, private reference and library separate.')
    parent = checked_directory(destination.parent).stat()
    if destination.exists():
        raise FileExistsError('Choose a new private voice profile directory.')
    sources = ((recording, 'reference.wav', omni.MAX_REFERENCE_BYTES),
               (transcript, 'reference.txt', omni.MAX_TRANSCRIPT_BYTES))
    with TemporaryDirectory(prefix='.kx47-omnivoice-review-', dir=destination.parent) as folder:
        stage = Path(folder)
        files = {}
        for source, filename, maximum in sources:
            _, files[filename] = omni._copy_input(source, stage / filename,
                                                maximum=maximum, cancelled=cancelled)
        info = omni.reference_parameters(stage / 'reference.wav', stage / 'reference.txt', cancelled=cancelled)
        for _, filename, maximum in sources:
            if digest_file(stage / filename, cancelled=cancelled, max_bytes=maximum) != files[filename]:
                raise ModelManifestError('The copied reference changed during review.')
        _cancelled(cancelled)
    LocalModelManifest.load(runtime.path, engine=omni.ENGINE, expected_sha256=runtime.manifest_sha256)
    if not os.path.samestat(parent, checked_directory(destination.parent).stat()):
        raise ModelManifestError('The selected profile directory changed during review.')
    _cancelled(cancelled)
    return ReferenceReview(runtime.path, runtime.manifest_sha256, recording, transcript, destination,
                           parent, library, name, tuple(sorted(files.items())), tuple(info['warnings']),
                           tuple(languages), info['frames'], info['sample_rate'], info['peak'], device)


def prepare_reviewed_reference(review, *, library_root, authorized, listened, accepted_warnings,
                               cancelled=lambda: False):
    """Apply the exact reviewed receipt to the existing preparation adapter."""
    if type(review) is not ReferenceReview or authorized is not True or listened is not True:
        raise PermissionError('Confirm authorization and listening to the exact reviewed reference.')
    if type(accepted_warnings) not in (tuple, list) or tuple(accepted_warnings) != review.warnings:
        raise ModelManifestError('Accept the exact measured reference warnings explicitly.')
    _cancelled(cancelled)
    if (local_path(library_root) != review.library or not os.path.samestat(
            review.parent, checked_directory(review.destination.parent).stat())):
        raise ModelManifestError('The selected library or profile directory changed after review.')
    return omni.prepare_omnivoice_profile(review.runtime, review.recording, review.transcript,
        review.destination, library_root=review.library, name=review.name, authorized=True,
        accepted_warnings=review.warnings, expected_runtime_sha256=review.runtime_sha256,
        expected_reference_sha256=dict(review.files), cancelled=cancelled)


_UK = {
    'Prepare OmniVoice reference': 'Підготувати референс OmniVoice',
    'Choose a reviewed local OmniVoice runtime manifest': 'Виберіть маніфест локального рушія OmniVoice',
    'Choose an authorized 24 kHz mono PCM16 WAV': 'Виберіть дозволений WAV PCM16, моно, 24 кГц',
    'Choose the exact UTF-8 transcript of that recording': 'Виберіть точний транскрипт запису UTF-8',
    'Choose a folder for the private profile, separate from runtime and library':
        'Виберіть папку приватного профілю, окрему від рушія та бібліотеки',
    'Voice name in the registry': 'Назва голосу в реєстрі',
    'Local OmniVoice voice': 'Локальний голос OmniVoice',
    'New private profile folder': 'Нова папка приватного профілю',
    'Local voice permission': 'Дозвіл на локальне використання голосу',
    'Confirm that you have permission to review and copy this recording and transcript locally.':
        'Підтвердьте право локально перевірити й скопіювати цей запис і транскрипт.',
    'Measuring exact OmniVoice reference bytes': 'Вимірювання точних байтів референсу OmniVoice',
    'Review exact reference': 'Перевірка точного референсу',
    'Reference: {path}': 'Референс: {path}',
    'Transcript: {path}': 'Транскрипт: {path}',
    'Reference SHA-256: {value}': 'SHA-256 референсу: {value}',
    'Transcript SHA-256: {value}': 'SHA-256 транскрипту: {value}',
    'Runtime manifest SHA-256: {value}': 'SHA-256 маніфесту рушія: {value}',
    'Duration: {seconds:.2f} seconds; peak: {peak:.4f}': 'Тривалість: {seconds:.2f} с; пік: {peak:.4f}',
    'Measured warnings: {value}': 'Виміряні попередження: {value}',
    'none': 'немає',
    'quiet_reference': 'тихий запис (quiet_reference)',
    'clipped_reference': 'кліпінг (clipped_reference)',
    'short_reference': 'короткий запис (short_reference)',
    'Declared languages: {value}': 'Заявлені мови: {value}',
    'Device: {value}': 'Пристрій: {value}',
    'This is a geometry and byte review, not inference or acoustic qualification.':
        'Це перевірка геометрії та байтів, а не інференсу чи акустичної якості.',
    'Listen to the selected recording locally and compare its transcript before approving.':
        'Перед підтвердженням прослухайте вибраний запис локально та звірте його транскрипт.',
    'I listened to this exact selected WAV, checked its transcript, accept the listed warnings and authorize local voice preparation.':
        'Я прослухав саме вибраний WAV, звірив транскрипт, приймаю наведені попередження та дозволяю локальну підготовку голосу.',
    'Preparing reviewed local OmniVoice profile': 'Підготовка перевіреного локального профілю OmniVoice',
    'Private profile prepared: {path}\nChoose and review this manifest, then save its registration. No engine has run.':
        'Приватний профіль підготовлено: {path}\nВиберіть і перевірте цей маніфест, потім збережіть реєстрацію. Рушій ще не виконувався.',
    'OmniVoice preparation cancelled before publication.': 'Підготовку OmniVoice скасовано до публікації.',
}


def review_summary(review, translate):
    files = dict(review.files)
    return '\n'.join((translate('Reference: {path}', path=review.recording),
        translate('Transcript: {path}', path=review.transcript),
        translate('Reference SHA-256: {value}', value=files['reference.wav']),
        translate('Transcript SHA-256: {value}', value=files['reference.txt']),
        translate('Runtime manifest SHA-256: {value}', value=review.runtime_sha256),
        translate('Duration: {seconds:.2f} seconds; peak: {peak:.4f}',
                  seconds=review.frames / review.sample_rate, peak=review.peak),
        translate('Measured warnings: {value}', value=', '.join(map(translate, review.warnings)) or translate('none')),
        translate('Declared languages: {value}', value=', '.join(review.languages)),
        translate('Device: {value}', value=review.device),
        translate('This is a geometry and byte review, not inference or acoustic qualification.'),
        translate('Listen to the selected recording locally and compare its transcript before approving.')))


def _with_reservation(root, parent, cancelled, work):
    _cancelled(cancelled)
    parent = checked_directory(local_path(parent))
    broker = ResourceBroker.for_app(root, cancelled=cancelled)
    request = ResourceRequest(cpu_slots=1, disk_path=parent,
        disk_bytes=omni.MAX_REFERENCE_BYTES + omni.MAX_TRANSCRIPT_BYTES + 1024**2)
    with broker.reserve(request, operation_id='omnivoice-reference:' + uuid4().hex,
                        cancelled=cancelled) as lease:
        return work(lease.cancelled)


def show_omnivoice_reference(view):
    """Use the existing EngineSettingsDialog's supervised operation lifecycle."""
    wx, window, session = view.wx, view.dialog, view.session
    if session.busy or not session.current():
        return False
    dialogs = NativeDialogs()
    tr = dialog_translator(view.frame, _UK)

    def guard():
        session.guard()
        if session.busy or getattr(view.frame, 'working', False):
            raise ValueError('Finish the current operation before preparing a voice reference.')

    def cancelled():
        if session.current():
            view.report(tr('OmniVoice preparation cancelled before publication.'))
            view.status.SetFocus()
        return False

    def choose_file(title, wildcard):
        guard()
        picker = wx.FileDialog(window, tr(title), wildcard=wildcard,
                               style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            selected = Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None
        finally:
            picker.Destroy()
        guard()
        return selected

    def confirm(message):
        guard()
        picker = wx.MessageDialog(window, tr(message), tr('Local voice permission'),
                                  wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            accepted = picker.ShowModal() == wx.ID_YES
        finally:
            picker.Destroy()
        guard()
        return accepted

    runtime = choose_file('Choose a reviewed local OmniVoice runtime manifest', 'JSON (*.json)|*.json')
    if runtime is None:
        return cancelled()
    recording = choose_file('Choose an authorized 24 kHz mono PCM16 WAV', 'WAV (*.wav)|*.wav')
    if recording is None:
        return cancelled()
    transcript = choose_file('Choose the exact UTF-8 transcript of that recording', 'TXT (*.txt)|*.txt')
    if transcript is None:
        return cancelled()
    picker = wx.DirDialog(window, tr('Choose a folder for the private profile, separate from runtime and library'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        parent = Path(picker.GetPath()) if picker.ShowModal() == wx.ID_OK else None
    finally:
        picker.Destroy()
    guard()
    if parent is None:
        return cancelled()
    fields = dialogs.fields(window, tr('Prepare OmniVoice reference'), (
        ('name', tr('Voice name in the registry'), tr('Local OmniVoice voice'), False),
        ('folder', tr('New private profile folder'), 'omnivoice-profile', False)))
    guard()
    if fields is None:
        return cancelled()
    destination = parent / filename_component(fields['folder'])
    name = _label(fields['name'])
    if not confirm('Confirm that you have permission to review and copy this recording and transcript locally.'):
        return cancelled()
    library_root = view.store.library_root
    view.reviewed = None
    view.controls()

    def review_work():
        return _with_reservation(library_root, parent, session.stopped,
            lambda stopped: review_reference(runtime, recording, transcript, destination,
                library_root=library_root, name=name, authorized=True, cancelled=stopped))

    def reviewed(review):
        guard()
        if session.stopped():
            return cancelled()
        dialogs.show(window, tr('Review exact reference'), review_summary(review, tr))
        guard()
        if session.stopped():
            return cancelled()
        if not confirm('I listened to this exact selected WAV, checked its transcript, accept the listed warnings and authorize local voice preparation.'):
            return cancelled()
        if session.stopped():
            return cancelled()

        def prepare_work():
            return _with_reservation(library_root, parent, session.stopped,
                lambda stopped: prepare_reviewed_reference(review, library_root=library_root,
                    authorized=True, listened=True, accepted_warnings=review.warnings, cancelled=stopped))

        def prepared(path):
            message = tr('Private profile prepared: {path}\nChoose and review this manifest, then save its registration. No engine has run.', path=path)
            view.details.ChangeValue(message)
            view.report(message)
            view.status.SetFocus()

        return session.submit(tr('Preparing reviewed local OmniVoice profile'), prepare_work,
                              prepared, kind='save')

    return session.submit(tr('Measuring exact OmniVoice reference bytes'), review_work,
                          reviewed, kind='review')
