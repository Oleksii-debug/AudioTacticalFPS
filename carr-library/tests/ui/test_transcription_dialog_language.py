"""Main workspace presentation contracts; native wx qualification is separate."""
import ast
from collections import deque
from copy import deepcopy
import inspect
import re
from string import Formatter
import textwrap
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from carr_library.transcription_receipt import DEFAULT_SETTINGS, WHISPER_LANGUAGE_NAMES
from carr_library.ui import transcription_dialog as ui
from carr_library.ui import transcription_labels as labels
from carr_library.ui.studio_dialog_language import accessible_caption
from tests.ui.test_transcription_dialog import fields, view_fixture, Frame


def translator(language):
    return labels.transcription_translator(SimpleNamespace(ui_language=language))


def ukrainian_view(tmp_path):
    view, finish = view_fixture(tmp_path)
    view.frame.ui_language = 'uk'
    view.t = translator('uk')
    view.session.t = view.t
    view.dialog = object()
    return view, finish


def test_all_seventeen_setting_labels_are_localized_without_changing_wire_values():
    assert set(ui._LABELS) == set(DEFAULT_SETTINGS) and len(DEFAULT_SETTINGS) == 17
    t = translator('uk')
    controls = fields()
    before = ui.settings_from_controls(controls)
    assert all(t(label) != label for label in ui._LABELS.values())
    assert ui.settings_from_controls(controls, translate=t) == before == dict(DEFAULT_SETTINGS)
    for name in ('model', 'beam_size', 'parallel_files', 'output_txt', 'vad_filter'):
        assert controls[name].GetValue() == before[name]


def test_all_language_captions_keep_the_frozen_code_and_choice_index():
    t = translator('uk')
    assert set(labels._LANGUAGE_NAMES_UK) == set(WHISPER_LANGUAGE_NAMES)
    assert len(ui._CHOICES['language']) == 101
    controls = fields()
    for index, (code, caption) in enumerate(ui._CHOICES['language']):
        controls['language'].SetSelection(index)
        assert ui.settings_from_controls(controls, translate=t)['language'] == code
        if code != 'auto':
            assert t(caption).endswith('(' + code + ')')
            assert t(caption).startswith(labels._LANGUAGE_NAMES_UK[code])
    assert t('Cantonese (yue)') == 'Кантонська (yue)'
    assert t('Javanese (jw)') == 'Яванська (jw)'
    assert t('Slovenčina (sk)') == 'Словацька (sk)'


def test_fixed_templates_keep_exact_placeholders_and_english_fallback():
    formatter = Formatter()
    for message, translated in labels._UK.items():
        def fields_in(value):
            return [(name, spec, conversion) for _, name, spec, conversion in formatter.parse(value)
                    if name is not None]
        assert sorted(fields_in(message)) == sorted(fields_in(translated)), message
        assert translator('en')(message) == message
    assert translator('unknown')('Local speech transcription') == 'Local speech transcription'


def test_literal_main_and_session_presentations_have_ukrainian_entries():
    tree = ast.parse(inspect.getsource(ui))
    keys = [node.args[0].value for node in ast.walk(tree)
            if isinstance(node, ast.Call) and node.args
            and ((isinstance(node.func, ast.Attribute) and node.func.attr in ('_t', 't'))
                 or isinstance(node.func, ast.Name) and node.func.id == 't')
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)]
    assert keys and not (set(keys) - set(labels._UK))


def test_dialog_mnemonics_are_unique_fixed_latin_keys_with_clean_accessible_names():
    tree = ast.parse(textwrap.dedent(inspect.getsource(ui.TranscriptionDialog._build)))
    captions = [node.value for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
                and re.search(r'&[A-Za-z]', node.value)]
    t = translator('uk')
    english = [re.search(r'&([A-Za-z])', value).group(1).upper() for value in captions]
    ukrainian = [re.search(r'\(&([A-Z])\)$', t(value)).group(1) for value in captions]
    assert len(english) == len(set(english)) and ukrainian == english
    assert all('&' not in accessible_caption(t(value)) for value in captions)


@pytest.mark.parametrize('message', [
    'Audio/video files|*.wav;*.mp3;*.m4a;*.mp4;*.flac;*.ogg;*.opus;*.aac;*.wma;*.webm;*.mkv;*.3gp;*.amr;*.m4b|All files (*.*)|*.*',
    'Runtime manifest (*.json)|*.json', 'JSON files (*.json)|*.json',
])
def test_file_picker_filter_patterns_are_unchanged(message):
    translated = translator('uk')(message)
    assert translated.split('|')[1::2] == message.split('|')[1::2]
    assert translated != message


def test_prepare_review_and_new_preserve_user_title_paths_ids_and_settings(tmp_path):
    view, finish = ukrainian_view(tmp_path)
    title = 'Local transcription {title} & user text'
    source = tmp_path / 'Local transcription {path}&.wav'
    view.title.SetValue(title)
    view.add_paths((source,))
    view.manifest_path = str(tmp_path / 'Local transcription {runtime}&.json')
    settings = deepcopy(ui.settings_from_controls(view.fields))
    view.prepare()
    assert view.frame.calls[-1][0] == 'Збереження вибраних джерел розпізнавання'
    finish()
    assert view.title.GetValue() == title
    assert view.service.calls[0][1] == (str(source),)
    assert view.service.calls[0][3] == settings
    assert view.runtime_identity.GetValue() == 'b' * 64
    assert 'збережених джерел' in view.status.GetValue()
    assert 'Україна.wav' in view.source_list.items[0]
    view.new()
    assert view.title.GetValue() == 'Локальне розпізнавання'
    assert ui.settings_from_controls(view.fields) == dict(DEFAULT_SETTINGS)
    assert view.service.prepared['title'] == title


def test_progress_and_output_templates_do_not_translate_worker_payloads(tmp_path):
    view, _ = ukrainian_view(tmp_path)
    view.current_job = 'a' * 32
    view.session.busy, view.session.generation = True, 3
    view.session.kind = 'run'
    phase = 'Local transcription {raw}& worker state'
    view._progress(3, 1, 2, phase)
    assert view.status.GetValue() == 'Файлів: 1/2. ' + phase
    summary = dict(input_count=1, output_count=1, historical=True,
        outputs=[dict(path='Local transcription {output}&.json', format='json', bytes=17, source_indexes=[0])])
    before = deepcopy(summary)
    view.session.busy = False
    view._verified(summary)
    assert summary == before
    assert view.outputs.items == ['Local transcription {output}&.json — JSON — 17 байтів']
    assert view.status.GetValue().startswith('Перевірених результатів: 1;')
    assert 'Історичні результати' in view.status.GetValue()


def test_runtime_file_picker_uses_localized_caption_without_opening_a_file(tmp_path):
    view, _ = ukrainian_view(tmp_path)
    picker = SimpleNamespace(ShowModal=lambda: 0, Destroy=Mock())
    create = Mock(return_value=picker)
    view.wx.FileDialog, view.wx.ID_OK = create, 1
    view.wx.FD_OPEN, view.wx.FD_FILE_MUST_EXIST = 2, 4
    view.choose_manifest()
    assert create.call_args.args[1] == 'Виберіть перевірений маніфест локального середовища розпізнавання'
    assert create.call_args.kwargs['wildcard'] == 'Маніфест середовища (*.json)|*.json'
    assert view.manifest_path == ''
    picker.Destroy.assert_called_once()


def test_session_stop_and_completion_error_preserve_lifecycle_in_ukrainian(tmp_path):
    frame, queue, notices, closed = Frame(tmp_path), deque(), [], []
    frame.ui_language = 'uk'
    session = ui.TranscriptionSession(frame,
        dispatch=lambda fn, *args: queue.append((fn, args)), changed=Mock(),
        report=notices.append, close=lambda: closed.append(True), request_stop=Mock())
    complete = Mock()
    assert session.submit('Перевірка', lambda: (_ for _ in ()).throw(InterruptedError()), complete, kind='verify')
    session.stop()
    assert notices[-1].startswith('Зупинення:') and session.cancel.is_set()
    frame.finish()
    while queue:
        fn, args = queue.popleft()
        fn(*args)
    assert not session.busy and not closed
    assert notices[-1].startswith('Зупинено.')
    complete.assert_not_called()


def test_error_prefix_is_localized_without_rewriting_external_details_or_private_filename():
    t = translator('uk')
    error = OSError(13, 'Local transcription {raw}&', '/private/original.wav')
    assert ui._error_text(error, t) == 'Не вдалося отримати доступ до локального файла: Local transcription {raw}&'
    assert '/private/' not in ui._error_text(error, t)
    # A worker's message matching a caption is still a payload, never a key.
    assert ui._error_text(ValueError('Local transcription'), t) == 'Local transcription'


def test_unselected_typed_choice_has_a_localized_setting_name():
    controls = fields()
    controls['task'].SetSelection(-1)
    with pytest.raises(ValueError, match='Виберіть значення параметра «Завдання обробки мовлення»'):
        ui.settings_from_controls(controls, translate=translator('uk'))


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_oversized_verified_output_exposes_limit_without_disabling_export(tmp_path, language):
    from carr_library.transcription_service import READING_COPY_MAX_BYTES
    view, _ = view_fixture(tmp_path)
    view.frame.ui_language = language
    view.t = translator(language)
    view.session.t = view.t
    view.current_job = 'a' * 32
    view.service.reading_copy = Mock()
    summary = dict(input_count=1, output_count=2, completion_sha256='c' * 64,
        outputs=[dict(path='Large {raw}&.txt', format='txt', bytes=READING_COPY_MAX_BYTES + 1),
                 dict(path='Small.txt', format='txt', bytes=READING_COPY_MAX_BYTES)])
    before = deepcopy(summary)
    view._verified(summary)
    assert summary == before
    assert view.outputs.items[0].startswith('Large {raw}&.txt')
    assert view.outputs.items[0].endswith(view.t(' — unavailable for reading copy (8 MiB text limit)'))
    assert not view.buttons['reading'].enabled and not view.buttons['compare'].enabled
    assert view.buttons['export'].enabled
    view.reading()
    view.compare_words()
    assert not view.frame.calls and not view.session.busy
    view.service.reading_copy.assert_not_called()
    assert view.status.GetValue() == view.t('Choose a verified text output of at most 8 MiB for the reading editor.')
    view.outputs.SetSelection(1)
    view.controls()
    assert view.buttons['reading'].enabled and view.buttons['compare'].enabled
    assert view.buttons['export'].enabled


@pytest.mark.parametrize('message,expected', [
    ('The reviewed transcription changed. Verify the current outputs first.',
     'Переглянуте розпізнавання змінилося. Спочатку перевірте поточні результати.'),
    ('Choose a verified text output of at most 8 MiB for the reading editor.',
     'Виберіть перевірений текстовий результат розміром до 8 МіБ для редактора читання.'),
    ('The selected transcript changed before opening the editor.',
     'Вибраний розпізнаний текст змінився перед відкриттям редактора.'),
])
def test_known_reading_copy_refusals_are_actionable_in_both_ui_languages(message, expected):
    assert ui._error_text(ValueError(message), translator('en')) == message
    assert ui._error_text(ValueError(message), translator('uk')) == expected


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_timed_output_admission_is_localized_and_preserves_verified_export(tmp_path, language):
    from carr_library.transcription_subtitles import MAX_BYTES
    view, _ = view_fixture(tmp_path)
    view.frame.ui_language = language
    view.t = translator(language)
    view.session.t = view.t
    view.current_job = 'a' * 32
    summary = dict(input_count=2, output_count=3, completion_sha256='c' * 64,
        outputs=[dict(path='Group {raw}&.json', format='json', bytes=100, source_indexes=[0, 1]),
                 dict(path='Large.json', format='json', bytes=MAX_BYTES + 1, source_indexes=[0]),
                 dict(path='Bounded.json', format='json', bytes=MAX_BYTES, source_indexes=[1])])
    before = deepcopy(summary)
    view._verified(summary)
    assert summary == before
    for index in (0, 1):
        view.outputs.SetSelection(index)
        view.controls()
        assert view.outputs.items[index].endswith(view.t(' — unavailable for timed editing or comparison (one recording, 16 MiB limit)'))
        assert not view.buttons['subtitles'].enabled and not view.buttons['compare'].enabled
        assert view.buttons['export'].enabled
        view.subtitles()
        view.compare_words()
        assert not view.session.busy and not view.frame.calls
        assert view.status.GetValue() == view.t('Verify and select one per-recording JSON transcript of at most 16 MiB to edit timed subtitles.')
    view.outputs.SetSelection(2)
    view.controls()
    assert view.buttons['subtitles'].enabled and view.buttons['compare'].enabled
    assert not view.buttons['reading'].enabled and view.buttons['export'].enabled
    assert '16 MiB limit)' not in view.outputs.items[2]


@pytest.mark.parametrize('message,expected', [
    ('Verify and select one per-recording JSON transcript first.', 'Спочатку перевірте та виберіть один результат JSON для окремого запису.'),
    ('Choose a subtitle file of at most 16 MiB.', 'Виберіть файл субтитрів розміром до 16 МіБ.'),
    ('The subtitle file grew beyond 16 MiB.', 'Розмір файла субтитрів перевищив 16 МіБ під час читання.'),
    ('The verified transcript changed before the editor opened.', 'Перевірений розпізнаний текст змінився перед відкриттям редактора.'),
])
def test_timed_transcript_refusals_localized(message, expected):
    assert ui._error_text(ValueError(message), translator('en')) == message
    assert ui._error_text(ValueError(message), translator('uk')) == expected
