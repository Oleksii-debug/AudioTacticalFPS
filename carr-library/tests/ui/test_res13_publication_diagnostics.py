"""Presentation contract only; no native speech or playback claims."""
import importlib.util
import os
import pytest

if os.environ.get('RES13_LABEL_FRAGMENT'):
    spec = importlib.util.spec_from_file_location('res13_label_fragment', os.environ['RES13_LABEL_FRAGMENT'])
    labels = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(labels)
else:
    from carr_library.ui import publication_labels as labels


@pytest.mark.parametrize('message,uk', [
    ('Enter a finite decimal number.', 'Введіть скінченне десяткове число.'),
    ('A callable reader observer is required.', 'Потрібна функція зворотного виклику для читалки.'),
    ('Choose an available bounded publication navigation window.', 'Виберіть доступний обмежений діапазон навігації видання.'),
    ('Choose a bounded publication reading max_bytes.', 'Виберіть допустимий ліміт байтів для читання видання.'),
    ('Choose a bounded publication reading reserve_bytes.', 'Виберіть допустимий резерв байтів для читання видання.'),
    ('Publication reading time allowance must be a finite number between 0.001 and 86400.', 'Ліміт часу читання видання має бути скінченним числом від 0,001 до 86400 секунд.'),
    ('Playback speed must be a finite number between 0.25 and 4.', 'Швидкість відтворення має бути скінченним числом від 0,25 до 4.'),
    ('Playback pitch must be a finite number between -12 and 12.', 'Висота тону має бути скінченним числом від -12 до 12 півтонів.'),
    ('Playback volume must be a finite number between 0 and 1.', 'Гучність відтворення має бути скінченним числом від 0 до 1.'),
    ('Playback stereo balance must be a finite number between -1 and 1.', 'Баланс стереовідтворення має бути скінченним числом від -1 до 1.'),
    ('Choose a supported synchronized EPUB or DAISY publication.', 'Виберіть підтримуване синхронізоване видання EPUB або DAISY.'),
    ('Choose a synchronized .epub or DAISY .zip publication.', 'Виберіть синхронізоване видання .epub або DAISY .zip.'),
    ('Configure a local FFmpeg runtime before preparing recorded audio.', 'Налаштуйте локальний FFmpeg перед підготовкою записаного звуку.'),
    ('Publication reading preparation cancelled.', 'Підготовку до читання видання скасовано.'),
    ('Publication reading resource admission stopped.', 'Очікування ресурсів для читання видання зупинено.'),
    ('Publication preparation reached its selected disk reserve.', 'Під час підготовки видання досягнуто встановленого резерву вільного місця на диску.'),
    ('Publication capture and decoded PCM exceed the selected byte budget.', 'Зчитане видання та декодований PCM перевищують вибраний ліміт байтів.'),
    ('Publication and decoded PCM exceed the selected byte budget.', 'Видання та декодований PCM перевищують вибраний ліміт байтів.'),
    ('The captured publication changed during verification.', 'Зчитане видання змінилося під час перевірки.'),
    ('Playback preparation cancelled.', 'Підготовку відтворення скасовано.'),
    ('Playback verification cancelled.', 'Перевірку відтворення скасовано.'),
    ('Stop recorded playback before changing its controls.', 'Зупиніть відтворення запису перед зміною його параметрів.'),
    ('Choose a measured publication interval.', 'Виберіть виміряний інтервал видання.'),
    ('Prepared playback audio changed; reopen the publication.', 'Підготовлений звук змінився; відкрийте видання повторно.'),
    ('Prepared playback validation failed; reopen the publication.', 'Не вдалося перевірити підготовлене відтворення; відкрийте видання повторно.'),
    ('Verify the unchanged prepared audio before playback.', 'Перед відтворенням перевірте незмінність підготовленого звуку.'),
    ('Stop verified playback before saving the publication cursor.', 'Зупиніть перевірене відтворення перед збереженням позиції видання.'),
])
def test_known_publication_diagnostic_is_localized_without_changing_english(message, uk):
    assert labels.publication_text('en', message) == message
    assert labels.publication_text('uk', message) == uk


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('value', ['', 'bad', '1,2,3', 'nan', '-NaN', 'inf', '-Infinity', '1e999'])
def test_invalid_or_nonfinite_input_reports_localized_error(language, value):
    expected = 'Введіть скінченне десяткове число.' if language == 'uk' else 'Enter a finite decimal number.'
    with pytest.raises(ValueError) as caught:
        labels.publication_number(language, value)
    assert str(caught.value) == expected


@pytest.mark.parametrize('language,value,expected', [('uk', '0,25', .25), ('uk', '-1,5e1', -15.),
    ('uk', ' 0.75 ', .75), ('en', ' 0.25 ', .25), ('en', '-1.5e1', -15.)])
def test_valid_numeric_grammar_remains_unchanged(language, value, expected):
    assert labels.publication_number(language, value) == expected


def test_unknown_diagnostic_remains_literal():
    message = 'Unknown engine diagnostic: {source} & Україна 😀'
    assert labels.publication_text('uk', message) == message
