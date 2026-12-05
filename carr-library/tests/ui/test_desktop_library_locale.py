"""Actual DesktopFrame handlers with finite native-dialog boundaries; no native GUI."""
from collections import deque
from pathlib import Path
from threading import Thread, get_ident
from types import SimpleNamespace as N
from unittest.mock import Mock

import pytest

from carr_library.application import LibraryApp
from carr_library.extract.document_formats import file_dialog_wildcard
from carr_library.research.export_file import (
    capture_export_destination, export_completion, validate_export_path_syntax,
    write_binary_export, write_export,
)
from carr_library.ui.desktop_library_labels import caption, library_translator
from tests.ui.test_desktop_handlers import classes, frame as original_frame, close_event


class Picker:
    def __init__(self, parent, message, args, options, answer):
        self.parent, self.message, self.args, self.options = parent, message, args, options
        self.answer, self.destroyed = answer, False

    def ShowModal(self):
        hook = self.answer.get('hook')
        if hook is not None:
            hook()
        return self.answer.get('modal', 1)

    def GetPath(self):
        return self.answer.get('path', '')

    def GetPaths(self):
        return self.answer.get('paths', [])

    def GetSelection(self):
        return self.answer.get('selection', 0)

    def GetFilterIndex(self):
        return self.answer.get('filter', 0)

    def Destroy(self):
        assert not self.destroyed
        self.destroyed = True


@pytest.fixture
def scene(classes, monkeypatch, tmp_path):
    env, queued = classes
    value = original_frame(classes)
    base = tmp_path.resolve(strict=True)
    private = base / 'library'
    private.mkdir()
    value.library = N(root=private, semantic_ranker=None)
    value.ui_language = 'en'
    value.active = ('workspace-id', 'topic-id')
    value.book = value.evidence = None
    value.refresh_scopes = Mock()
    value._open_workspace = Mock()
    value._confirm = Mock(return_value=True)
    value._drop = Mock()
    value.remember_data_dir = Mock()
    value.scopes = []
    value.GetParent = Mock(side_effect=AssertionError('No native parent walk belongs in these Library handlers.'))
    answers, dialogs, jobs = deque(), [], deque()

    def picker(parent, message, *args, **options):
        assert answers, 'Every finite picker needs an explicit answer.'
        dialog = Picker(parent, message, args, options, answers.popleft())
        dialogs.append(dialog)
        return dialog

    wx = env['wx']
    for name in ('FileDialog', 'DirDialog', 'SingleChoiceDialog'):
        monkeypatch.setattr(wx, name, picker, raising=False)
    wx.FD_OPEN, wx.FD_FILE_MUST_EXIST, wx.FD_MULTIPLE, wx.FD_SAVE = 16, 32, 64, 128

    def run_job(title, operation, done=None, failed=None, **options):
        job = N(title=title, operation=operation, done=done, failed=failed, options=options)
        jobs.append(job)
        return job

    value.run_job = run_job
    env.update(write_export=Mock(wraps=write_export),
               write_binary_export=Mock(wraps=write_binary_export),
               export_completion=export_completion,
               validate_export_path_syntax=validate_export_path_syntax,
               approve_export_destination=Mock(side_effect=lambda parent, path, *, private_root:
                   capture_export_destination(path, private_root=private_root)))
    result = N(env=env, frame=value, base=base, answers=answers, dialogs=dialogs, jobs=jobs, wx=wx)
    yield result
    assert not answers, 'An expected native picker was never reached.'
    assert all(d.destroyed for d in dialogs)
    assert not queued, 'These direct handler contracts do not drain unrelated UI callbacks.'


def take_job(scene, title):
    assert len(scene.jobs) == 1
    job = scene.jobs.popleft()
    assert job.title == title
    return job


def finish(job):
    value = job.operation()
    if job.done is not None:
        job.done(value)
    return value


def real_library(scene):
    value = LibraryApp(scene.frame.library.root)
    scene.frame.library = value
    identity = value.create_workspace('Авторська назва {library} / ü', 'Опис {literal}')
    scene.frame.active = (identity, None)
    return value, identity


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_library_rename_keeps_authored_values_and_both_cancel_boundaries(scene, language):
    value = scene.frame
    value.ui_language = language
    app, identity = real_library(scene)
    old = next(row for row in app.workspaces() if row.id == identity)
    text = scene.env['text_dialog']
    for answers in ([None], ['Discarded proposal {name}', None]):
        text.reset_mock()
        text.side_effect = answers
        value.rename_library(None)
        current = next(row for row in app.workspaces() if row.id == identity)
        assert (current.name, current.description) == (old.name, old.description)
        value.refresh_scopes.assert_not_called()
    text.reset_mock()
    text.side_effect = ['Нова авторська назва {name} ü', 'Мій опис {note}\nДруга лінія']
    value.rename_library(None)
    current = next(row for row in app.workspaces() if row.id == identity)
    assert (current.name, current.description) == ('Нова авторська назва {name} ü', 'Мій опис {note}\nДруга лінія')
    first, second = text.call_args_list
    assert first.args == (value, 'Перейменувати бібліотеку' if language == 'uk' else 'Rename library',
                          'Назва бібліотеки' if language == 'uk' else 'Library name', old.name)
    assert second.args == (value, 'Опис бібліотеки' if language == 'uk' else 'Describe library',
                           'Опис бібліотеки (необов’язково)' if language == 'uk' else 'Library description (optional)',
                           old.description)
    assert second.kwargs == {'multiline': True}
    value.refresh_scopes.assert_called_once_with()
    assert not scene.jobs


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_real_archive_and_restore_keep_both_confirmations_and_original_identity(scene, language):
    value = scene.frame
    value.ui_language = language
    app, identity = real_library(scene)
    name = next(row.name for row in app.workspaces() if row.id == identity)
    scene.wx.MessageBox.return_value = 0
    value.archive_library(None)
    assert not next(row for row in app.workspaces(include_archived=True) if row.id == identity).archived
    value._confirm.assert_not_called()
    scene.wx.MessageBox.return_value = scene.wx.YES
    value._confirm.return_value = False
    value.archive_library(None)
    assert not next(row for row in app.workspaces(include_archived=True) if row.id == identity).archived
    value._confirm.return_value = True
    value.archive_library(None)
    assert next(row for row in app.workspaces(include_archived=True) if row.id == identity).archived
    prompt = scene.wx.MessageBox.call_args
    assert name in prompt.args[0]
    assert prompt.args[1] == ('Архівувати бібліотеку' if language == 'uk' else 'Archive library')
    assert prompt.args[2] == scene.wx.YES_NO | scene.wx.NO_DEFAULT | scene.wx.ICON_QUESTION
    scene.answers.append({'modal': 0})
    value.unarchive_library(None)
    value._open_workspace.assert_not_called()
    assert next(row for row in app.workspaces(include_archived=True) if row.id == identity).archived
    scene.answers.append({'selection': 0})
    value.unarchive_library(None)
    assert scene.dialogs[-1].args == (caption(language, 'Archived libraries'), [name])
    assert scene.dialogs[-1].message == ('Виберіть бібліотеку для відновлення.' if language == 'uk'
                                         else 'Choose a library to restore.')
    assert scene.dialogs[-1].options == {}
    value._open_workspace.assert_called_once_with(identity)
    assert next(row for row in app.workspaces() if row.id == identity).name == name
    value.report.reset_mock()
    value.unarchive_library(None)
    value.report.assert_called_once_with('Архівованих бібліотек немає.' if language == 'uk'
                                        else 'There are no archived libraries.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_owned_scope_and_evidence_errors_are_localized_without_rewriting_backend_errors(scene, language):
    value = scene.frame
    value.ui_language = language
    value.active = None
    with pytest.raises(ValueError) as caught:
        value._workspace()
    assert str(caught.value) == ('Спочатку відкрийте бібліотеку.' if language == 'uk' else 'Open a library first.')
    with pytest.raises(ValueError) as caught:
        value._topic()
    assert str(caught.value) == caption(language, 'Open a research topic using Library and research topic first.')
    value.active = ('workspace-id', 'topic-id')
    value.edit_tags(None)
    assert value.report.call_args.args == (caption(language, 'Open Evidence and Notes and select the evidence to tag.'),)
    value.library.workspaces = Mock(side_effect=OSError('Rename library'))
    value.rename_library(None)
    assert value.report.call_args.args == ('Rename library',)
    value.library.import_requests = Mock(side_effect=OSError('Import cancelled.'))
    value.resume_import(None)
    assert value.report.call_args.args == ('Import cancelled.',)
    assert not scene.jobs


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_import_keeps_exact_config_raw_results_and_captured_locale_in_finite_worker(scene, monkeypatch, language):
    from carr_library.extract.page_ocr import Config
    from carr_library.ui import ocr_options
    value = scene.frame
    value.ui_language = language
    paths = [str(scene.base / 'Авторський {file}.PDF'), str(scene.base / 'Literal ü.txt')]
    config = Config(languages='ukr', model_profile='installed')
    choose = Mock(return_value=config)
    monkeypatch.setattr(ocr_options, 'choose_ocr_config', choose)
    scene.answers.append({'paths': paths})
    rows = ({'file': paths[0], 'state': 'complete'},
            {'file': paths[1], 'state': 'quarantined', 'message': 'Import cancelled.'})
    threads = []
    def import_files(*args, **kwargs):
        threads.append(get_ident())
        assert args == ('workspace-id', paths)
        assert kwargs['config'] is config
        assert kwargs['cancelled'] == value.cancel_event.is_set
        kwargs['progress'](1, 2, 'Raw phase {phase}')
        return rows
    value.library.import_files = Mock(side_effect=import_files)
    value.import_books(None)
    choose.assert_called_once_with(value, paths)
    dialog = scene.dialogs[-1]
    assert dialog.message == ('Імпортувати власні локальні книжки' if language == 'uk' else 'Import locally owned books')
    assert dialog.options['wildcard'] == file_dialog_wildcard()
    assert dialog.options['style'] == scene.wx.FD_OPEN | scene.wx.FD_FILE_MUST_EXIST | scene.wx.FD_MULTIPLE
    job = take_job(scene, 'Importing books')
    assert job.options == {'progress_unit': 'files'}
    value.ui_language = 'en' if language == 'uk' else 'uk'
    returned, errors = [], []
    def work():
        try:
            returned.append(job.operation())
        except BaseException as error:
            errors.append(error)
    thread = Thread(target=work)
    thread.start()
    thread.join(5)
    assert not thread.is_alive() and not errors and returned == [rows]
    assert threads and threads[0] != get_ident()
    job.done(rows)
    message = value.report.call_args.args[0]
    assert message.startswith('Імпортовано книжок: 1 із 2. ' if language == 'uk' else '1 of 2 books imported. ')
    assert paths[1] + ': quarantined. Import cancelled.' in message
    assert ('Перевірити імпортовану сторінку' if language == 'uk' else 'Review pending imported page') in message
    value.GetParent.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['picker', 'ocr-cancel', 'ocr-error'])
def test_import_cancel_and_original_config_error_never_schedule_work(scene, monkeypatch, language, stage):
    from carr_library.ui import ocr_options
    value = scene.frame
    value.ui_language = language
    raw = OSError('Import cancelled.')
    choose = Mock(side_effect=raw) if stage == 'ocr-error' else Mock(return_value=None)
    monkeypatch.setattr(ocr_options, 'choose_ocr_config', choose)
    scene.answers.append({'modal': 0 if stage == 'picker' else 1, 'paths': ['Literal {source}.pdf']})
    value.import_books(None)
    assert not scene.jobs
    if stage == 'picker':
        choose.assert_not_called()
        value.report.assert_not_called()
    elif stage == 'ocr-cancel':
        value.report.assert_called_once_with('Імпорт скасовано.' if language == 'uk' else 'Import cancelled.')
    else:
        prefix = 'Імпорт не розпочато: ' if language == 'uk' else 'Import not started: '
        value.report.assert_called_once_with(prefix + str(raw))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_add_text_passes_literal_title_and_text_into_actual_library_once(scene, language):
    value = scene.frame
    value.ui_language = language
    app, identity = real_library(scene)
    original = app.add_text
    app.add_text = Mock(wraps=original)
    text = scene.env['text_dialog']
    text.side_effect = ['Discarded', None]
    value.add_text(None)
    assert not scene.jobs
    app.add_text.assert_not_called()
    text.reset_mock()
    title = 'Моя назва {title} / ü'
    content = 'Точний оригінал {source}\nClose\nImport cancelled.\nКінець.'
    text.side_effect = [title, content]
    value.add_text(None)
    first, second = text.call_args_list
    assert first.args == (value, 'Додати оригінальний текст' if language == 'uk' else 'Add original text',
                          'Назва джерела' if language == 'uk' else 'Source title')
    assert second.args[1] == ('Оригінальний текст джерела' if language == 'uk' else 'Original source text')
    assert second.kwargs == {'multiline': True}
    result = finish(take_job(scene, 'Saving original text'))
    assert result is not None
    app.add_text.assert_called_once_with(identity, title, content)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('state', ['complete', 'quarantined', 'partial_state'])
def test_resume_uses_original_request_identity_and_retains_raw_result_fields(scene, language, state):
    value = scene.frame
    value.ui_language = language
    row = {'request_id': 'literal-request-id', 'file': 'Авторський {source}.pdf', 'state': 'quarantined'}
    value.library.import_requests = Mock(return_value=(row, {'state': 'complete'}))
    result = {'state': state, 'message': 'Rename library'}
    value.library.resume_import = Mock(return_value=result)
    scene.answers.append({'selection': 0})
    value.resume_import(None)
    assert scene.dialogs[-1].args == (caption(language, 'Resume import'), ['1. Авторський {source}.pdf: quarantined'])
    assert scene.dialogs[-1].message == caption(language, 'Choose an import to resume from its retained original.')
    job = take_job(scene, 'Resuming import')
    value.ui_language = 'en' if language == 'uk' else 'uk'
    assert finish(job) is result
    value.library.resume_import.assert_called_once_with('workspace-id', 'literal-request-id',
                                                        cancelled=value.cancel_event.is_set)
    expected = caption(language, 'Import {state}. ', state=state.replace('_', ' ')) + 'Rename library'
    if state == 'quarantined':
        expected += caption(language, ' Choose Library, Review pending imported page to check this page.')
    assert value.report.call_args.args == (expected,)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('confirmation', ['decline', 'cancel-name', 'accept'])
def test_page_review_requires_actual_confirmation_and_exact_displayed_checksum(scene, language, confirmation):
    value = scene.frame
    value.ui_language = language
    row = {'request_id': 'literal-request-id', 'file': 'Оригінал {file}.pdf', 'state': 'quarantined'}
    page = {'physical': 9, 'raw_text': 'Точний текст {text}\nRename library', 'checksum': 'a' * 64}
    value.library.import_requests = Mock(return_value=(row,))
    value.library.pending_review = Mock(return_value=page)
    value.library.confirm_import_review = Mock()
    value.library.resume_import = Mock(return_value={'state': 'complete'})
    scene.wx.MessageBox.return_value = 0 if confirmation == 'decline' else scene.wx.YES
    scene.env['text_dialog'].return_value = None if confirmation == 'cancel-name' else 'Ім’я {reviewer} ü'
    scene.answers.append({'selection': 0})
    value.review_pending_import(None)
    first = take_job(scene, 'Preparing imported page for review')
    value.ui_language = 'en' if language == 'uk' else 'uk'
    assert finish(first) is page
    shown = scene.env['show_text'].call_args.args
    assert shown[:2] == (value, caption(language, 'Imported page to compare with the original'))
    assert shown[2].endswith(page['raw_text']) and row['file'] in shown[2]
    assert ('Фізична сторінка PDF: 9' if language == 'uk' else 'Physical PDF page 9') in shown[2]
    question = scene.wx.MessageBox.call_args
    assert question.args[1] == caption(language, 'Confirm independent imported-page review')
    assert question.args[2] == scene.wx.YES_NO | scene.wx.NO_DEFAULT | scene.wx.ICON_QUESTION
    value.library.confirm_import_review.assert_not_called()
    if confirmation != 'accept':
        assert not scene.jobs
        value.library.resume_import.assert_not_called()
        if confirmation == 'decline':
            scene.env['text_dialog'].assert_not_called()
    else:
        second = take_job(scene, 'Saving page review and resuming import')
        finish(second)
        value.library.confirm_import_review.assert_called_once_with('workspace-id', 'literal-request-id',
            'Ім’я {reviewer} ü', confirmed=True, expected_checksum=page['checksum'],
            cancelled=value.cancel_event.is_set)
        value.library.resume_import.assert_called_once_with('workspace-id', 'literal-request-id',
                                                             cancelled=value.cancel_event.is_set)
        assert value.report.call_args.args == (caption(language,
            'Page review saved. The imported book is ready to search.'),)
    assert page['raw_text'] == 'Точний текст {text}\nRename library'


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failed_page_review_keeps_authentic_error_and_never_resumes(scene, language):
    value = scene.frame
    value.ui_language = language
    value.library.import_requests = Mock(return_value=({'request_id': 'id', 'file': 'literal.pdf', 'state': 'quarantined'},))
    page = {'physical': 1, 'raw_text': 'literal', 'checksum': 'b' * 64}
    value.library.pending_review = Mock(return_value=page)
    original = OSError('Import cancelled.')
    value.library.confirm_import_review = Mock(side_effect=original)
    value.library.resume_import = Mock()
    scene.wx.MessageBox.return_value = scene.wx.YES
    scene.answers.append({})
    value.review_pending_import(None)
    finish(take_job(scene, 'Preparing imported page for review'))
    job = take_job(scene, 'Saving page review and resuming import')
    with pytest.raises(OSError) as caught:
        job.operation()
    assert caught.value is original
    value.library.resume_import.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_empty_or_cancelled_import_choices_do_not_create_approval_or_job(scene, language):
    value = scene.frame
    value.ui_language = language
    value.library.import_requests = Mock(return_value=())
    value.resume_import(None)
    assert value.report.call_args.args == (caption(language, 'There are no interrupted imports in this library.'),)
    value.review_pending_import(None)
    assert value.report.call_args.args == (caption(language, 'There are no pending imported pages in this library.'),)
    value.library.import_requests.return_value = ({'request_id': 'id', 'file': 'literal.pdf', 'state': 'quarantined'},)
    for method in (value.resume_import, value.review_pending_import):
        scene.answers.append({'modal': 0})
        method(None)
    assert not scene.jobs
    value.library.pending_review = Mock(return_value=None)
    scene.answers.append({})
    value.review_pending_import(None)
    finish(take_job(scene, 'Preparing imported page for review'))
    assert value.report.call_args.args == (caption(language,
        'This import has no page awaiting review. Choose Resume interrupted import to continue it.'),)
    scene.wx.MessageBox.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('entered', ['', ' Назва {tag}\nRename library\nдруга '])
def test_evidence_tags_preserve_literal_values_note_and_service_scope(scene, language, entered):
    value = scene.frame
    value.ui_language = language
    row = N(evidence_id='literal-evidence-id')
    evidence = N(_selected=lambda: row, displayed=row, note='Незмінна нотатка {note}')
    value.evidence = evidence
    value.book = N(GetCurrentPage=lambda: evidence)
    value.library.evidence_tags = Mock(return_value=('Початкова {tag}', 'Close'))
    value.library.set_evidence_tags = Mock(return_value=True)
    scene.env['text_dialog'].return_value = entered
    value.edit_tags(None)
    call = scene.env['text_dialog'].call_args
    assert call.args == (value, caption(language, 'Evidence tags'),
                        caption(language, 'One tag per line. Leave empty to remove tags.'), 'Початкова {tag}\nClose')
    assert call.kwargs == {'multiline': True}
    job = take_job(scene, 'Saving evidence tags')
    value.ui_language = 'en' if language == 'uk' else 'uk'
    finish(job)
    expected = tuple(line.strip() for line in entered.splitlines() if line.strip())
    value.library.set_evidence_tags.assert_called_once_with('workspace-id', 'topic-id', row.evidence_id, expected)
    assert evidence.note == 'Незмінна нотатка {note}'
    assert value.report.call_args.args == (caption(language, 'Evidence tags saved. Your research note is unchanged.'),)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('index,format_name,extension', [
    (0, 'markdown', '.md'), (1, 'text', '.txt'), (2, 'ris', '.ris'),
    (3, 'bibtex', '.bib'), (4, 'csv', '.csv'), (5, 'docx', '.docx'), (6, 'html', '.html'),
])
def test_export_keeps_all_format_indices_exact_bytes_and_raw_receipt_notice(scene, language, index, format_name, extension):
    value = scene.frame
    value.ui_language = language
    requested = scene.base / 'Авторська назва {file} ü'
    content = b'\x00PK\r\nliteral {document}' if format_name == 'docx' else 'Точна цитата {quote}\r\nМоя нотатка.\n'
    value.library.export_topic = Mock(return_value=content)
    scene.answers.append({'path': str(requested), 'filter': index})
    value.export_topic(None)
    dialog = scene.dialogs[-1]
    assert dialog.message == ('Експортувати тему' if language == 'uk' else 'Export topic')
    assert dialog.options['defaultFile'] == 'research-topic'
    assert dialog.options['wildcard'].split('|')[1::2] == [
        '*.md', '*.txt', '*.ris', '*.bib', '*.csv', '*.docx', '*.html']
    assert dialog.options['style'] == scene.wx.FD_SAVE
    destination = requested.with_suffix(extension)
    scene.env['approve_export_destination'].assert_called_once_with(value, destination, private_root=value.library.root)
    job = take_job(scene, 'Exporting verified topic')
    assert not destination.exists()
    value.ui_language = 'en' if language == 'uk' else 'uk'
    receipt = finish(job)
    value.library.export_topic.assert_called_once_with('workspace-id', 'topic-id',
        format=format_name, cancelled=value.cancel_event.is_set)
    assert destination.read_bytes() == (content if isinstance(content, bytes) else content.encode('utf-8'))
    chosen = 'write_binary_export' if format_name == 'docx' else 'write_export'
    other = 'write_export' if format_name == 'docx' else 'write_binary_export'
    scene.env[chosen].assert_called_once()
    scene.env[other].assert_not_called()
    assert scene.env[chosen].call_args.args == (destination, content)
    assert receipt is not None
    if format_name in ('ris', 'bibtex'):
        expected = caption(language, 'Bibliography exported. Quotations and research notes are not included.')
    elif format_name in ('docx', 'html'):
        expected = caption(language, 'Research document exported with navigable headings, source citations, '
                           'and quotations kept separate from research notes.')
    else:
        expected = caption(language, 'Topic exported with quotations and research notes kept separate.')
    assert value.report.call_args.args == (expected,)
    # The presentation callback must keep a supplied cleanup notice literal,
    # even when its bytes coincide with an owned UI translation key.
    job.done(N(cleanup_warning='Import cancelled.'))
    assert value.report.call_args.args == (expected + ' Import cancelled.',)


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('reason', ['negative-index', 'high-index', 'extension', 'decline', 'scope', 'cancel'])
def test_export_refuses_invalid_selection_changed_scope_or_stop_without_writing(scene, language, reason):
    value = scene.frame
    value.ui_language = language
    target = scene.base / ('literal.txt' if reason == 'extension' else 'literal')
    index = -1 if reason == 'negative-index' else 7 if reason == 'high-index' else 5 if reason == 'extension' else 0
    scene.answers.append({'path': str(target), 'filter': index})
    value.library.export_topic = Mock(return_value='literal content')
    approval = scene.env['approve_export_destination']
    if reason == 'decline':
        approval.side_effect = None
        approval.return_value = None
    elif reason == 'scope':
        def changed(parent, path, *, private_root):
            captured = capture_export_destination(path, private_root=private_root)
            value.active = ('other-workspace', None)
            return captured
        approval.side_effect = changed
    value.export_topic(None)
    if reason == 'cancel':
        job = take_job(scene, 'Exporting verified topic')
        def cancelled(*args, **kwargs):
            value.cancel_event.set()
            return 'literal content'
        value.library.export_topic.side_effect = cancelled
        value.ui_language = 'en' if language == 'uk' else 'uk'
        with pytest.raises(TimeoutError) as caught:
            job.operation()
        assert str(caught.value) == caption(language, 'Export cancelled; the destination was not changed.')
        job.failed(OSError('Export topic'))
        assert value.report.call_args.args == (caption(language, 'Export not completed: {error}', error='Export topic'),)
    else:
        assert not scene.jobs
        value.library.export_topic.assert_not_called()
        if reason in ('negative-index', 'high-index', 'extension'):
            approval.assert_not_called()
    scene.env['write_export'].assert_not_called()
    scene.env['write_binary_export'].assert_not_called()
    assert not target.exists() and not target.with_suffix('.md').exists()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_open_folder_uses_actual_validation_and_captured_result_language(scene, language):
    value = scene.frame
    value.ui_language = language
    previous, _ = real_library(scene)
    destination = LibraryApp(scene.base / 'Інша папка {root} ü')
    scene.env['LibraryApp'] = Mock(wraps=LibraryApp)
    assert value._open_data_root(destination.root) is True
    scene.env['LibraryApp'].assert_not_called()
    job = take_job(scene, 'Checking library folder before opening')
    value.ui_language = 'en' if language == 'uk' else 'uk'
    candidate = job.operation()
    assert candidate is not previous and candidate.root == destination.root
    assert value.library is previous
    value.remember_data_dir.assert_not_called()
    job.done(candidate)
    assert value.library is candidate
    value._drop.assert_called_once_with()
    value.remember_data_dir.assert_called_once_with(candidate.root)
    assert value.list_scopes == candidate.list_scopes
    assert value.report.call_args.args == (caption(language, 'Opened library folder: {path}', path=candidate.root),)
    value.GetParent.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('phase', ['before-validation', 'after-validation', 'changed-catalog'])
def test_open_folder_keeps_cancel_and_actual_catalog_identity_guards(scene, language, phase):
    value = scene.frame
    value.ui_language = language
    previous, _ = real_library(scene)
    destination = LibraryApp(scene.base / 'Selected folder')
    def construct(path, *, semantic_ranker):
        assert path == destination.root and semantic_ranker is previous.semantic_ranker
        if phase == 'after-validation':
            value.cancel_event.set()
        return destination
    scene.env['LibraryApp'] = Mock(side_effect=construct)
    assert value._open_data_root(destination.root) is True
    job = take_job(scene, 'Checking library folder before opening')
    if phase == 'before-validation':
        value.cancel_event.set()
    elif phase == 'changed-catalog':
        catalog = destination.root / 'library.sqlite'
        retained = destination.root / 'retained-original.sqlite'
        catalog.rename(retained)
        catalog.write_bytes(retained.read_bytes())
    value.ui_language = 'en' if language == 'uk' else 'uk'
    with pytest.raises((InterruptedError, ValueError)) as caught:
        job.operation()
    expected = {
        'before-validation': 'Opening the library folder was cancelled before validation.',
        'after-validation': 'Library validation finished; opening was cancelled. Any completed schema upgrade was retained.',
        'changed-catalog': 'The selected library folder or catalog changed. Choose the folder again.',
    }[phase]
    assert str(caught.value) == caption(language, expected)
    assert value.library is previous
    value.remember_data_dir.assert_not_called()
    value._drop.assert_not_called()
    if phase != 'after-validation':
        scene.env['LibraryApp'].assert_not_called()
    value.GetParent.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_folder_picker_keeps_literal_path_and_authentic_error_after_close(scene, language):
    value = scene.frame
    value.ui_language = language
    path = scene.base / 'Авторська {folder}'
    error = OSError('Library name')
    value._open_data_root = Mock(side_effect=error)
    scene.answers.append({'modal': 0})
    value.open_library_folder(None)
    value._open_data_root.assert_not_called()
    scene.answers.append({'path': str(path)})
    value.open_library_folder(None)
    value._open_data_root.assert_called_once_with(path)
    assert scene.dialogs[-1].message == caption(language, 'Choose an existing research-library data folder')
    assert value.report.call_args.args == (caption(language, 'Library folder was not opened: {error}', error=error),)
    assert not scene.jobs


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_backup_preserves_explicit_capacity_destination_and_checksum_in_captured_locale(scene, monkeypatch, language):
    from carr_library.ui import backup_capacity
    value = scene.frame
    value.ui_language = language
    selected = object()
    capacity = Mock(return_value=(False, None))
    monkeypatch.setattr(backup_capacity, 'choose_backup_capacity', capacity)
    value.backup(None)
    assert not scene.jobs and not scene.dialogs
    capacity.return_value = (True, selected)
    scene.answers.append({'modal': 0})
    value.backup(None)
    assert not scene.jobs
    parent = scene.base / 'Зовнішня папка {backup}'
    parent.mkdir()
    checksum = 'literal {checksum} / ü'
    value.library.backup = Mock(return_value=checksum)
    scene.answers.append({'path': str(parent)})
    value.backup(None)
    job = take_job(scene, 'Backing up all libraries')
    value.ui_language = 'en' if language == 'uk' else 'uk'
    assert finish(job) == checksum
    call = value.library.backup.call_args
    destination, = call.args
    assert destination.parent == parent and destination.name.startswith('ResearchLibrary-backup-')
    assert call.kwargs == {'capacity_profile': selected, 'cancelled': value.cancel_event.is_set}
    shown = scene.env['show_text'].call_args.args
    assert shown[:2] == (value, 'Резервне копіювання завершено' if language == 'uk' else 'Backup complete')
    assert str(destination) in shown[2] and shown[2].endswith(checksum)
    assert ('Зовнішні пакети моделей та облікові дані' if language == 'uk'
            else 'External model packs and credentials') in shown[2]
    assert not destination.exists(), 'The UI contract did not run a real complete backup.'
    value.GetParent.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['capacity', 'picker', 'worker'])
def test_backup_rechecks_same_library_at_all_existing_boundaries(scene, monkeypatch, language, stage):
    from carr_library.ui import backup_capacity
    value = scene.frame
    value.ui_language = language
    old = value.library
    old.backup = Mock()
    replacement = N(root=scene.base / 'other')
    def choose(parent):
        if stage == 'capacity':
            value.library = replacement
        return True, None
    monkeypatch.setattr(backup_capacity, 'choose_backup_capacity', choose)
    if stage != 'capacity':
        scene.answers.append({'path': str(scene.base), 'hook':
            (lambda: setattr(value, 'library', replacement)) if stage == 'picker' else None})
    if stage == 'worker':
        value.backup(None)
        job = take_job(scene, 'Backing up all libraries')
        value.library = replacement
        value.ui_language = 'en' if language == 'uk' else 'uk'
        with pytest.raises(ValueError) as caught:
            job.operation()
        assert str(caught.value) == caption(language, 'The library folder changed before backup started.')
    else:
        with pytest.raises(ValueError) as caught:
            value.backup(None)
        assert str(caught.value) == caption(language, 'The library folder changed. Choose the backup again.')
        assert not scene.jobs
    old.backup.assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('open_now', [False, True])
def test_restore_keeps_literal_checksum_paths_and_explicit_open_confirmation(scene, monkeypatch, language, open_now):
    from carr_library import library_backup
    value = scene.frame
    value.ui_language = language
    source = scene.base / 'Raw {source}'
    parent = scene.base / 'Raw {parent}'
    source.mkdir()
    parent.mkdir()
    scene.answers.extend(({'path': str(source)}, {'path': str(parent)}))
    scene.env['text_dialog'].return_value = '  LiteralChecksum{value}  '
    restore = Mock(side_effect=lambda source, destination, **options: destination)
    monkeypatch.setattr(library_backup, 'restore_backup', restore)
    value._open_data_root = Mock()
    scene.wx.MessageBox.return_value = scene.wx.YES if open_now else 0
    value.restore_backup(None)
    job = take_job(scene, 'Restoring backup')
    value.ui_language = 'en' if language == 'uk' else 'uk'
    destination = finish(job)
    assert destination.parent == parent and destination.name.startswith('ResearchLibrary-restored-')
    restore.assert_called_once_with(source, destination, expected_manifest_sha256='LiteralChecksum{value}',
                                    cancelled=value.cancel_event.is_set)
    assert scene.env['text_dialog'].call_args.args == (value, caption(language, 'Verify backup'),
        caption(language, 'Paste the manifest checksum saved when this backup was created.'))
    question = scene.wx.MessageBox.call_args.args
    assert question[0] == caption(language, 'Backup restored successfully. Open the restored libraries now?')
    assert question[1:] == (caption(language, 'Restore complete'), scene.wx.YES_NO | scene.wx.ICON_QUESTION, value)
    if open_now:
        value._open_data_root.assert_called_once_with(destination)
        scene.env['show_text'].assert_not_called()
    else:
        value._open_data_root.assert_not_called()
        shown = scene.env['show_text'].call_args.args
        assert shown[:2] == (value, caption(language, 'Restore complete'))
        assert str(destination) in shown[2]
        assert ('Відкрити папку наявної бібліотеки' if language == 'uk' else 'Open existing library folder') in shown[2]
    assert not destination.exists(), 'The UI contract did not execute backup restoration.'


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('stage', ['source', 'checksum', 'destination'])
def test_restore_cancellation_never_starts_the_service(scene, monkeypatch, language, stage):
    from carr_library import library_backup
    value = scene.frame
    value.ui_language = language
    restore = Mock()
    monkeypatch.setattr(library_backup, 'restore_backup', restore)
    scene.answers.append({'modal': 0 if stage == 'source' else 1, 'path': str(scene.base)})
    scene.env['text_dialog'].return_value = None if stage == 'checksum' else 'literal'
    if stage == 'destination':
        scene.answers.append({'modal': 0})
    value.restore_backup(None)
    assert not scene.jobs
    restore.assert_not_called()
    if stage == 'source':
        scene.env['text_dialog'].assert_not_called()


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_installation_check_and_close_keep_raw_results_and_actual_veto(scene, monkeypatch, language):
    from carr_library import __main__ as main
    value = scene.frame
    value.ui_language = language
    checks = ['Raw check {identifier}', 'All checks passed.', 'Rename library']
    service = Mock(return_value={'checks': checks})
    monkeypatch.setattr(main, 'self_test', service)
    value.check_installation(None)
    job = take_job(scene, 'Checking this installation')
    assert job.operation is service
    value.ui_language = 'en' if language == 'uk' else 'uk'
    finish(job)
    shown = scene.env['show_text'].call_args.args
    assert shown == (value, 'Перевірка встановленої програми' if language == 'uk' else 'Installation check',
                     '\n'.join(checks) + ('\n\nУсі перевірки пройдено.' if language == 'uk' else '\n\nAll checks passed.'))
    service.assert_called_once_with()
    value.ui_language = language
    value.working = True
    event = close_event(True)
    value.on_close(event)
    assert event.veto and not event.skipped and not value._closing
    value.executor.shutdown.assert_not_called()
    value.report.assert_called_once_with(caption(language, 'An operation is running. Cancel it or wait before closing.'))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_translator_is_captured_and_unknown_authored_text_is_never_reformatted(scene, language):
    value = scene.frame
    value.ui_language = language
    translate = library_translator(value)
    value.ui_language = 'en' if language == 'uk' else 'uk'
    assert translate('Rename library') == ('Перейменувати бібліотеку' if language == 'uk' else 'Rename library')
    authored = 'Неизвестное {authored} / 漢字 / %(value)s'
    assert translate(authored) == authored
    assert translate('Export not completed: {error}', error=authored) == (
        'Експорт не завершено: ' if language == 'uk' else 'Export not completed: ') + authored
    value.GetParent.assert_not_called()
