"""Accessible private preparation of an existing standalone supplied runtime."""
from pathlib import Path
from uuid import uuid4

from ..transcription_setup import inspect_installation, prepare_installation
from ..transcription_receipt import WHISPER_LANGUAGE_NAMES
from .research_actions import NativeDialogs
from .studio_dialog_language import dialog_translator


PREVIEW = ('Source identity verified. Files: {files}; bytes: {size}.\n'
    'Python: {python}\nModel: {model}\nLanguages: {languages}\nNew folder: {output}\n'
    'Requested mode: CPU / INT8. This step only prepares a local copy. Recognition has not run.\n'
    'Confirm authorized local use of the selected source, code and model.')
PERSONAL_SCOPE = ('This preparation is for private personal use. '
                  'It does not establish commercial or redistribution rights.')
UK = {
    'Prepare supplied Whisper...': 'Підготувати наданий Whisper...',
    'Choose the original supplied V4.3 source file': 'Виберіть вихідний файл Whisper Transcribe V4.3',
    'Python source (*.py)|*.py': 'Вихідний файл Python (*.py)|*.py',
    'Choose the existing standalone Python, dependencies and local models':
        'Виберіть наявну самостійну інсталяцію Python із залежностями та локальними моделями',
    'Reviewing the supplied local installation': 'Перевірка наданої локальної інсталяції',
    'Choose the installed Python interpreter': 'Виберіть інтерпретатор Python у цій інсталяції',
    'Choose the local model': 'Виберіть локальну модель',
    'Local transcription preparation': 'Підготовка локального розпізнавання',
    'Preparation name': 'Назва підготовленої копії',
    'Rights and source provenance for authorized local use':
        'Права та походження джерела для дозволеного локального використання',
    'Choose the languages supported by this local model': 'Виберіть мови, які підтримує ця локальна модель',
    'Supported local model languages': 'Підтримувані мови локальної моделі',
    'Choose a private parent folder for a new prepared copy':
        'Виберіть приватну папку, у якій буде створено нову підготовлену копію',
    'Review the new private copy': 'Перевірте нову приватну копію',
    'Prepare this reviewed local copy': 'Підготувати цю перевірену локальну копію',
    'Cancel': 'Скасувати',
    'Preparing the private local transcription copy': 'Підготовка приватної локальної копії для розпізнавання',
    'Choose at least one supported model language.': 'Виберіть принаймні одну підтримувану мову моделі.',
    'The local preparation did not return a prepared manifest.':
        'Локальна підготовка не повернула перевірений маніфест.',
    'Local copy prepared and selected. Recognition has not run. Private receipt: {receipt}':
        'Локальну копію підготовлено та вибрано. Розпізнавання ще не запускалося. Приватний звіт: {receipt}',
    PERSONAL_SCOPE: 'Ця підготовка призначена для приватного особистого використання. '
        'Вона не встановлює прав на комерційне використання чи розповсюдження.',
    PREVIEW: 'Точну версію джерела перевірено. Файлів: {files}; байтів: {size}.\n'
        'Python: {python}\nМодель: {model}\nМови: {languages}\nНова папка: {output}\n'
        'Запитаний режим: CPU / INT8. Цей крок лише готує локальну копію. Розпізнавання ще не запускалося.\n'
        'Підтвердьте дозволене локальне використання вибраних джерела, коду та моделі.',
}


def setup_label(frame):
    return dialog_translator(frame, UK)('Prepare supplied Whisper...')


def apply_prepared_runtime(view, result):
    from .transcription_dialog import apply_settings, settings_from_controls
    view.session.guard()
    if view.session.busy or view.session.close_requested or view.current_job is not None:
        return False
    tr = dialog_translator(view.frame, UK)
    if result.get('status') != 'PREPARED_NOT_EXECUTED':
        raise ValueError(tr('The local preparation did not return a prepared manifest.'))
    settings = settings_from_controls(view.fields)
    settings.update(model=result['model'], device='cpu', compute_type='int8', task='transcribe')
    view.runtime_profile = None
    view.manifest_path = result['manifest']
    view.manifest.ChangeValue(result['manifest'])
    view.runtime_identity.ChangeValue(result['manifest_sha256'])
    apply_settings(view.fields, settings)
    view.controls()
    view.report(tr('Local copy prepared and selected. Recognition has not run. Private receipt: {receipt}',
                   receipt=result['receipt']))
    return True


def show_setup(view):
    if view.session.busy or view.session.close_requested or view.current_job is not None:
        return
    view.session.guard()
    wx, parent = view.wx, view.dialog
    tr, dialogs = dialog_translator(view.frame, UK), NativeDialogs()

    def pick(dialog):
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return None
            view.session.guard()
            return dialog.GetPath()
        finally:
            dialog.Destroy()

    source = pick(wx.FileDialog(parent, tr('Choose the original supplied V4.3 source file'),
        wildcard=tr('Python source (*.py)|*.py'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST))
    if source is None:
        return
    installation = pick(wx.DirDialog(parent,
        tr('Choose the existing standalone Python, dependencies and local models'),
        style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST))
    if installation is None:
        return

    def reviewed(review):
        view.session.guard()
        if view.session.close_requested or view.current_job is not None:
            return
        def choose(message, values):
            if len(values) == 1:
                return values[0]
            index = dialogs.choose(parent, tr('Local transcription preparation'), tr(message), values)
            view.session.guard()
            return None if index is None else values[index]
        interpreter = choose('Choose the installed Python interpreter', review.interpreters)
        if interpreter is None:
            return
        model = choose('Choose the local model', review.models)
        if model is None:
            return
        details = dialogs.fields(parent, tr('Local transcription preparation'), (
            ('name', tr('Preparation name'), 'Whisper ' + Path(model).name, False),
            ('rights', tr('Rights and source provenance for authorized local use'), '', True)),
            explanation=tr(PERSONAL_SCOPE))
        view.session.guard()
        if details is None:
            return
        choices = sorted(WHISPER_LANGUAGE_NAMES.items(), key=lambda item: item[1].casefold())
        picker = wx.MultiChoiceDialog(parent, tr('Choose the languages supported by this local model'),
            tr('Supported local model languages'), [f'{name} ({code})' for code, name in choices])
        try:
            if picker.ShowModal() != wx.ID_OK:
                return
            languages = tuple(choices[index][0] for index in picker.GetSelections())
        finally:
            picker.Destroy()
        view.session.guard()
        if not languages:
            raise ValueError(tr('Choose at least one supported model language.'))
        folder = pick(wx.DirDialog(parent, tr('Choose a private parent folder for a new prepared copy'),
            style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST))
        if folder is None:
            return
        output = Path(folder) / ('Whisper-' + uuid4().hex[:12])
        preview = tr(PREVIEW, files=len(review.inventory), size=review.bytes,
            python=interpreter, model=model, languages=', '.join(languages), output=str(output))
        consent = dialogs.choose(parent, tr('Review the new private copy'),
            preview + '\n\n' + tr(PERSONAL_SCOPE),
            (tr('Prepare this reviewed local copy'), tr('Cancel')))
        view.session.guard()
        if consent != 0:
            return
        view.session.submit(tr('Preparing the private local transcription copy'),
            lambda: prepare_installation(review, output, interpreter=interpreter, model=model,
                name=details['name'], languages=languages, rights=details['rights'], consent=True,
                cancelled=view.session.stopped),
            lambda result: apply_prepared_runtime(view, result), kind='runtime_setup')

    view.session.submit(tr('Reviewing the supplied local installation'),
        lambda: inspect_installation(source, installation, view.root, cancelled=view.session.stopped),
        reviewed, kind='runtime_review')
