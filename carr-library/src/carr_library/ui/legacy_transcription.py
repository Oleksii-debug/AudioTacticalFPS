"""Earlier ASR recovery inside the current transcription session and editor."""
from pathlib import Path

from .. import legacy_transcription as recovery
from ..research.export_file import export_completion
from .export_destination import approve_export_destination
from .studio_dialog_language import dialog_translator


_LINK_WARNING = ('The new job was prepared. Reopen it by its ID to review the definition; '
                 'the historical recovery link could not be confirmed. The original archive is retained.')
_LINK_WARNING_UK = ('Нове завдання підготовлено. Повторно відкрийте його за ідентифікатором для перегляду визначення; '
                    'зв’язок з історичним відновленням не вдалося підтвердити. Оригінальний архів збережено.')
_CLEANUP_WARNING = 'The prepared job is retained; private temporary input cleanup needs attention.'
_CLEANUP_WARNING_UK = 'Підготовлене завдання збережено; очищення приватних тимчасових джерел потребує уваги.'


_LABELS = {
    "Choose one or more historical sources.": "Виберіть одне або кілька історичних джерел.",
    "Choose one of the listed historical entries.": "Виберіть один із наведених історичних записів.",
    "Earlier transcription projects": "Попередні проєкти транскрипції",
    "Read stored history, or first retain the earlier installed namespace as inert recovery data. No old runtime or worker will start.": "Прочитайте збережену історію або спочатку збережіть попередній установлений простір даних як неактивні дані для відновлення. Попередній рушій чи процес не запускатиметься.",
    "Open retained historical projects": "Відкрити збережені історичні проєкти",
    "Retain earlier installed projects, then review": "Зберегти попередні встановлені проєкти, потім переглянути",
    "No retained earlier transcription projects were found. Restore the complete earlier backup or explicitly retain its installed namespace first.": "Збережених попередніх проєктів транскрипції не знайдено. Спочатку відновіть повну попередню резервну копію або явно збережіть її встановлений простір даних.",
    "{title} — recorded {status} — {count} retained sources": "{title} — зафіксований стан {status} — збережених джерел: {count}",
    "Select earlier transcription": "Вибір попередньої транскрипції",
    "Recorded status is historical; it is not a current execution receipt.": "Зафіксований стан є історичним, а не підтвердженням поточного виконання.",
    "Earlier transcription action": "Дія з попередньою транскрипцією",
    "Original sources and accepted historical outputs remain unchanged.": "Оригінальні джерела й прийняті історичні результати залишаються незмінними.",
    "Open original transcript as a reading copy": "Відкрити оригінальну транскрипцію як копію для читання",
    "Open saved edit as a reading copy": "Відкрити збережену редакцію як копію для читання",
    "Export an accepted historical output": "Експортувати прийнятий історичний результат",
    "Prepare selected sources as a new current job": "Підготувати вибрані джерела як нове поточне завдання",
    "The earlier project has no accepted result for this action.": "Попередній проєкт не має прийнятого результату для цієї дії.",
    "Historical transcript source": "Джерело історичної транскрипції",
    "Choose the retained source.": "Виберіть збережене джерело.",
    "Choose New job before preparing a historical source selection.": "Виберіть «Нове завдання» перед підготовкою історичних джерел.",
    "Choose a current reviewed runtime manifest and current settings before preparing historical sources.": "Виберіть поточний перевірений маніфест рушія й поточні налаштування перед підготовкою історичних джерел.",
    "Enter a nonempty current job title of at most 200 characters.": "Введіть непорожню назву поточного завдання завдовжки до 200 символів.",
    "Retained sources for a new job": "Збережені джерела для нового завдання",
    "Choose an explicit subset within the current 32 GiB job limit. Only preparation occurs; Start remains a separate action.": "Явно виберіть підмножину в межах поточного ліміту завдання 32 ГіБ. Виконується лише підготовка; запуск залишається окремою дією.",
    "{name} — {size} bytes": "{name} — {size} байтів",
    "Prepared job {id}. {warning} Refresh saved jobs and review this ID before Start.": "Підготовлено завдання {id}. {warning} Оновіть збережені завдання й перевірте цей ідентифікатор перед запуском.",
    "Prepared job {id}. {warning}": "Підготовлено завдання {id}. {warning}",
    "Historical output format": "Формат історичного результату",
    "The selected format must exist in the accepted saved receipt.": "Вибраний формат має бути в прийнятому збереженому підтвердженні.",
    "Export accepted historical output": "Експорт прийнятого історичного результату",
    "Historical output saved: {path}": "Історичний результат збережено: {path}",
    _LINK_WARNING: _LINK_WARNING_UK,
    _CLEANUP_WARNING: _CLEANUP_WARNING_UK,
    _LINK_WARNING + ' ' + _CLEANUP_WARNING: _LINK_WARNING_UK + ' ' + _CLEANUP_WARNING_UK,
}


def _translator(view):
    return dialog_translator(view.frame, _LABELS)


def _choice(view, title, explanation, labels, *, multiple=False):
    view.session.guard()
    wx = view.wx
    cls = wx.MultiChoiceDialog if multiple else wx.SingleChoiceDialog
    dialog = cls(view.dialog, explanation, title, labels)
    try:
        result = dialog.ShowModal()
        view.session.guard()
        if result != wx.ID_OK:
            return None
        if multiple:
            indices = tuple(dialog.GetSelections())
            if (not indices or any(type(i) is not int or not 0 <= i < len(labels) for i in indices)
                    or len(set(indices)) != len(indices)):
                raise ValueError(_translator(view)('Choose one or more historical sources.'))
            return indices
        index = dialog.GetSelection()
        if type(index) is not int or not 0 <= index < len(labels):
            raise ValueError(_translator(view)('Choose one of the listed historical entries.'))
        return index
    finally:
        dialog.Destroy()


def open_recovery(view):
    if view.session.busy:
        return
    try:
        t = _translator(view)
        choice = _choice(view, t('Earlier transcription projects'),
            t('Read stored history, or first retain the earlier installed namespace as inert recovery data. '
              'No old runtime or worker will start.'),
            [t('Open retained historical projects'), t('Retain earlier installed projects, then review')])
        if choice is None:
            return
        def load():
            if choice == 1:
                recovery.retain_live(view.root, cancelled=view.session.stopped)
            return recovery.jobs(view.root, cancelled=view.session.stopped)
        view.session.submit('Reading earlier transcription projects', load,
            lambda rows: _select_job(view, rows), kind='historical-list')
    except Exception as exc:
        view.report(str(exc))


def _select_job(view, rows):
    view.session.guard()
    t = _translator(view)
    if not rows:
        view.report(t('No retained earlier transcription projects were found. '
                      'Restore the complete earlier backup or explicitly retain its installed namespace first.'))
        return
    labels = [t('{title} — recorded {status} — {count} retained sources',
                title=' '.join(row['title'].split())[:200], status=row['recorded_status'],
                count=row['source_count']) for row in rows]
    index = _choice(view, t('Select earlier transcription'),
                    t('Recorded status is historical; it is not a current execution receipt.'), labels)
    if index is None:
        return
    selected = rows[index]
    reference = dict(selected['reference'])
    action = _choice(view, t('Earlier transcription action'),
        t('Original sources and accepted historical outputs remain unchanged.'),
        [t('Open original transcript as a reading copy'), t('Open saved edit as a reading copy'),
         t('Export an accepted historical output'), t('Prepare selected sources as a new current job')])
    if action is None:
        return
    if action == 3:
        _prepare(view, selected, reference)
        return
    sources = [row for row in selected['sources'] if row['has_edit']] if action == 1 else [
        row for row in selected['sources'] if row['has_result']]
    if not sources:
        view.report(t('The earlier project has no accepted result for this action.'))
        return
    chosen = _choice(view, t('Historical transcript source'), t('Choose the retained source.'),
                     [' '.join(row['name'].split())[:200] for row in sources])
    if chosen is None:
        return
    source = sources[chosen]['id']
    if action == 2:
        _export(view, reference, source)
        return
    def opened(project):
        from ..reader.narration import NarrationStore
        from .narration_editor import open_narration_editor
        view.session.guard()
        open_narration_editor(view.dialog, NarrationStore(view.root), project, guard=view.session.guard)
    view.session.submit('Verifying the saved historical transcript',
        lambda: recovery.reading_copy(view.root, reference, source, edited=action == 1,
                                      cancelled=view.session.stopped),
        opened, kind='historical-reading')


def _prepare(view, selected, reference):
    t = _translator(view)
    if view.current_job is not None:
        raise ValueError(t('Choose New job before preparing a historical source selection.'))
    if not view.manifest_path:
        raise ValueError(t('Choose a current reviewed runtime manifest and current settings before preparing historical sources.'))
    from .transcription_dialog import settings_from_controls
    settings = settings_from_controls(view.fields, translate=view._t)
    manifest, profile = view.manifest_path, view.runtime_profile
    title = view.title.GetValue()
    if not title.strip() or len(title) > 200 or any(ord(c) < 32 for c in title):
        raise ValueError(t('Enter a nonempty current job title of at most 200 characters.'))
    sources = tuple(selected['sources'])
    chosen = _choice(view, t('Retained sources for a new job'),
        t('Choose an explicit subset within the current 32 GiB job limit. '
          'Only preparation occurs; Start remains a separate action.'),
        [t('{name} — {size} bytes', name=' '.join(row['name'].split())[:200], size=row['bytes'])
         for row in sources],
        multiple=True)
    if chosen is None:
        return
    identities = tuple(sources[index]['id'] for index in chosen)
    def work():
        current_manifest = view._runtime_for(manifest, profile)
        return recovery.import_as_new(view.service, reference, identities, current_manifest, settings,
                                      title=title, cancelled=view.session.stopped)
    def prepared(result):
        view.session.guard()
        t = _translator(view)
        if result['definition'] is None:
            # A committed ID is still a success. Review via the ordinary saved
            # job list before granting the native Start action a definition.
            view.current_job = view.definition = view.summary = None
            view.outputs.SetItems([])
            view.controls()
            view.report(t('Prepared job {id}. {warning} Refresh saved jobs and review this ID before Start.',
                          id=result['id'], warning=t(result['warning'] or '')))
            return
        view._selected_definition(result['id'], result['definition'])
        if result['warning']:
            view.report(t('Prepared job {id}. {warning}', id=result['id'], warning=t(result['warning'])))
    view.session.submit('Preparing selected historical originals as a new job', work, prepared,
                        kind='historical-prepare', total=len(identities))


def _export(view, reference, source):
    t = _translator(view)
    choice = _choice(view, t('Historical output format'), t('The selected format must exist in the accepted saved receipt.'),
                     ['TXT', 'SRT', 'VTT', 'JSON'])
    if choice is None:
        return
    extension = ('txt', 'srt', 'vtt', 'json')[choice]
    wx = view.wx
    dialog = wx.FileDialog(view.dialog, t('Export accepted historical output'),
        wildcard=extension.upper() + ' (*.' + extension + ')|*.' + extension, style=wx.FD_SAVE)
    try:
        if dialog.ShowModal() != wx.ID_OK:
            return
        destination = Path(dialog.GetPath())
    finally:
        dialog.Destroy()
    view.session.guard()
    approval = approve_export_destination(view.dialog, destination, private_root=view.root)
    view.session.guard()
    if approval is None:
        return
    view.session.submit('Exporting the accepted historical output',
        lambda: recovery.export_output(view.root, reference, source, extension, destination,
            approval=approval, cancelled=view.session.stopped),
        lambda receipt: view.report(export_completion(
            _translator(view)('Historical output saved: {path}', path=str(destination)), receipt)),
        kind='historical-export')
