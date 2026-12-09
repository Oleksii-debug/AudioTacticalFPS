from types import SimpleNamespace
import pytest
from carr_library.ui.progress_labels import caption, progress_text, elapsed_text


def event(**changes):
    values = dict(title='Import Ω', state='running', percent=50, completed=2,
                  total=4, unit='files', phase='', message='', total_changed_reason='',
                  eta_seconds=None, text='Canonical English event.')
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.mark.parametrize('state, expected', [('running','Робота триває'), ('paused','Призупинено'),
    ('complete','Завершено'), ('failed','Помилка'), ('cancelled','Скасовано')])
def test_states(state, expected):
    assert expected in progress_text(event(state=state), 'uk')


def test_english_uses_existing_format():
    assert progress_text(event(), 'en') == 'Canonical English event.'


def test_idle_and_error():
    assert progress_text(None, 'uk', 'device failure') == 'Немає активної операції. device failure'
    assert progress_text(None, 'uk') == 'Немає активної операції.'


def test_known_work():
    assert progress_text(event(), 'uk') == 'Import Ω; Робота триває; 50%; 2 з 4 файлів.'


def test_unknown_work():
    text = progress_text(event(total=None, percent=None), 'uk')
    assert 'Загальний обсяг невідомий' in text and 'Виконано: 2 файлів' in text and '%' not in text


def test_unknown_unit_preserved():
    assert '2 з 4 Ω-units' in progress_text(event(unit='Ω-units'), 'uk')


def test_raw_diagnostics_preserved_without_duplication():
    text = progress_text(event(phase='detail Ω', message='detail Ω'), 'uk', 'device error')
    assert text.count('detail Ω') == 1 and text.endswith('device error')


def test_distinct_message_and_phase():
    assert 'phase; message' in progress_text(event(phase='phase', message='message'), 'uk')


def test_changed_total_and_eta():
    text = progress_text(event(total_changed_reason='changed Ω', eta_seconds=2.2), 'uk')
    assert 'Обсяг змінено: changed Ω' in text and '3 с' in text


def test_measured_99_not_promoted():
    assert '99%' in progress_text(event(percent=99), 'uk')


def test_cancel_wait_is_not_completion():
    text = progress_text(event(phase='Stopping; waiting for the service result or saved checkpoint.'), 'uk')
    assert 'Зупинення' in text and 'Робота триває' in text


@pytest.mark.parametrize('language, expected', [('en','Cancel'),('uk','Скасувати')])
def test_button_caption(language, expected):
    assert caption(language, 'Cancel') == expected


def test_unknown_caption_unchanged():
    assert caption('uk', 'Voice-ID: Ω') == 'Voice-ID: Ω'


def test_elapsed():
    assert elapsed_text('uk', 7) == ' Минуло секунд: 7.'
    assert elapsed_text('en', 7) == ' Elapsed 7 seconds.'


@pytest.mark.parametrize('detail, translated', [
    ('A progress pitch needs an actual percentage between 0 and 100.', 'Для звукової висоти потрібне фактичне значення від 0 до 100 відсотків.'),
    ('Notification audio requires a shared progress event.', 'Для звукового повідомлення потрібна спільна подія перебігу.'),
    ('Select English, Ukrainian or Slovak for progress speech.', 'Виберіть англійську, українську або словацьку мову мовленнєвих повідомлень.'),
    ('Progress speech supports English, Ukrainian and Slovak notices.', 'Мовленнєві повідомлення підтримують англійську, українську та словацьку мови.'),
    ('The selected local voice and notification language are unavailable.', 'Вибраний локальний голос і мова повідомлень недоступні.'),
    ('The local audio device could not play a progress notification.', 'Локальний аудіопристрій не зміг відтворити повідомлення про перебіг.'),
    ('Choose a local progress voice in Progress settings. No substitute was used.', 'Виберіть локальний голос у налаштуваннях повідомлень про перебіг. Інший голос не використовувався.'),
    ('The selected progress voice or runtime changed. Review and select it again.', 'Вибраний голос повідомлень або рушій змінився. Перевірте й виберіть його повторно.'),
    ('Progress speech stopped.', 'Мовленнєве повідомлення зупинено.'),
    ('The local voice exceeded the short-notification audio budget.', 'Локальний голос перевищив обмеження тривалості короткого повідомлення.'),
])
def test_owned_audio_diagnostic_bilingual(detail, translated):
    error = 'Progress audio unavailable: ' + detail
    assert progress_text(None, 'uk', error) == ('Немає активної операції. '
        'Звукові повідомлення про перебіг недоступні: ' + translated)
    assert progress_text(event(), 'en', error) == 'Canonical English event. ' + error
    assert caption('uk', detail) == translated
    assert caption('en', detail) == detail


def test_unknown_audio_diagnostic_preserves_literal_detail():
    detail = r'C:\Аудіо\{voice} & Ω: unknown provider error'
    error = 'Progress audio unavailable: ' + detail
    assert progress_text(event(), 'uk', error) == ('Import Ω; Робота триває; 50%; 2 з 4 файлів. '
        'Звукові повідомлення про перебіг недоступні: ' + detail)
    assert progress_text(None, 'uk', detail).endswith(detail)
    assert progress_text(event(), 'en', error).endswith(error)


@pytest.mark.parametrize('raw, uk', [
    ('The Windows microphone stopped to preserve its disk reserve.',
     'Запис із мікрофона зупинено, щоб зберегти резерв вільного місця на диску.'),
    ('Stop the microphone recording and confirm cleanup before starting playback.',
     'Зупиніть запис із мікрофона та підтвердьте звільнення ресурсів перед початком відтворення.'),
    ('Progress audio has not released its device. Playback was not started.',
     'Звукові повідомлення про перебіг не звільнили пристрій. Відтворення не розпочато.'),
    ('The recording quiet reservation must be explicit.', 'Резервування тиші для запису має бути явним.'),
    ('The progress host has closed.', 'Вікно керування перебігом закрито.'),
    ('Another recording or playback handoff is active. Stop it before recording.',
     'Триває інша операція запису або передавання керування відтворенням. Зупиніть її перед записом.'),
    ('Content-start waiting must be bounded.', 'Очікування початку відтворення має бути обмеженим за часом.'),
    (r'C:\Аудіо\{literal} & Ω: external diagnostic', r'C:\Аудіо\{literal} & Ω: external diagnostic'),
])
def test_shared_media_handoff_caption_in_existing_presentations(raw, uk):
    from carr_library.ui.progress_labels import media_handoff_caption
    from carr_library.ui.studio_dialog_language import dialog_translator
    from carr_library.ui.publication_labels import publication_text
    for language, expected in (('uk', uk), ('en', raw)):
        assert media_handoff_caption(language, raw) == expected
        assert caption(language, raw) == expected
        assert publication_text(language, raw) == expected
        assert dialog_translator(SimpleNamespace(ui_language=language), {})(raw) == expected
        if language == 'uk':
            assert expected in progress_text(event(message=raw), language)
