"""Presentation strings for the synchronized reader; never translate source text."""
import math
import re

from .progress_labels import media_handoff_caption

_UK = {
    'Read synchronized EPUB or DAISY': 'Читання синхронізованого EPUB або DAISY',
    'Synchronized publication reading': 'Читання синхронізованого видання',
    'Publication selection and measured navigation': 'Вибір видання й навігація за виміряними інтервалами',
    'Selected synchronized publication': 'Вибране синхронізоване видання',
    'Preparation budget, MiB': 'Ліміт підготовки, МіБ',
    'Preparation time allowance, minutes': 'Ліміт часу підготовки, хвилини',
    'Chapter in the current navigation window': 'Глава в поточному діапазоні навігації',
    'Measured text interval in the current window': 'Виміряний текстовий інтервал у поточному діапазоні',
    'Go to original recorded time, seconds': 'Перейти до часу оригінального запису, секунди',
    'Playback speed, 0.25 to 4': 'Швидкість відтворення, від 0,25 до 4',
    'Playback pitch, -12 to 12 semitones': 'Висота тону, від -12 до 12 півтонів',
    'Playback volume, 0 to 1': 'Гучність відтворення, від 0 до 1',
    'Playback balance, -1 left to 1 right': 'Баланс відтворення, від -1 ліворуч до 1 праворуч',
    'Audio output device': 'Пристрій виведення звуку',
    'System default output': 'Системний пристрій виведення',
    'Text of the measured audio interval': 'Текст виміряного аудіоінтервалу',
    'Read-only measured publication text': 'Виміряний текст видання, лише для читання',
    'Recorded source mapping; quotation approval is separate': 'Прив’язка до джерела запису; цитата підтверджується окремо',
    'Publication reading status': 'Стан читання видання',
    'Choose an EPUB or DAISY ZIP made by Resonance with measured audio intervals. Preparing and navigating do not start playback. Highlight follows measured intervals; word timing is unavailable.': 'Виберіть EPUB або ZIP DAISY, створений Резонансом із виміряними аудіоінтервалами. Підготовка й навігація не запускають відтворення. Виділення відповідає виміряним інтервалам; час окремих слів недоступний.',
    '&Choose publication...': 'Вибрати видання... (&C)',
    'P&repare publication': 'Підготувати видання (&R)',
    'Previous chapter': 'Попередня глава',
    'Next chapter': 'Наступна глава',
    'Previous measured interval': 'Попередній виміряний інтервал',
    'Next measured interval': 'Наступний виміряний інтервал',
    '&Play / resume': 'Відтворити / продовжити (&P)',
    'P&ause': 'Призупинити (&A)',
    '&Stop and save position': 'Зупинити й зберегти позицію (&S)',
    '&Go to audio time': 'Перейти до часу запису (&G)',
    '&Where am I?': 'Де я? (&W)',
    'Cancel preparation': 'Скасувати підготовку',
    'C&lose reader': 'Закрити читалку (&L)',
    'Choose a synchronized publication': 'Виберіть синхронізоване видання',
    'Synchronized publications (*.epub;*.zip)|*.epub;*.zip': 'Синхронізовані видання (*.epub;*.zip)|*.epub;*.zip',
    'Capturing and verifying the selected publication...': 'Зчитування й перевірка вибраного видання...',
    'Capturing the selected publication and its complete byte identity': 'Зчитування вибраного видання та перевірка всіх його байтів',
    'Verifying the packaged text, navigation and measured audio intervals': 'Перевірка тексту, навігації й виміряних аудіоінтервалів видання',
    'Decoding the verified MP3 with the selected local audio runtime': 'Декодування перевіреного MP3 вибраним локальним аудіорушієм',
    'Publication prepared. Choose a measured interval and press Play.': 'Видання підготовлено. Виберіть виміряний інтервал і натисніть «Відтворити».',
    'Verifying the selected recording and local playback processor': 'Перевірка вибраного запису та локального процесора відтворення',
    'Preparing independent playback speed, pitch, volume and balance': 'Підготовка незалежних параметрів швидкості, тону, гучності й балансу',
    'Playback controls prepared. Native playback starts only after explicit approval.': 'Параметри відтворення підготовлено. Нативне відтворення почнеться лише після явного підтвердження.',
    'Publication preparation cancelled.': 'Підготовку видання скасовано.',
    'No synchronized publication is loaded.': 'Синхронізоване видання не завантажено.',
    'Verifying audio and preparing the selected playback controls...': 'Перевірка звуку й підготовка вибраних параметрів відтворення...',
    'Playback settings changed. Choose Play again to use the current settings.': 'Параметри відтворення змінилися. Натисніть «Відтворити» повторно, щоб застосувати поточні параметри.',
    'Stopping audio and waiting for preparation to release its files...': 'Зупинка звуку й очікування звільнення файлів підготовки...',
    'Stopped. The position is saved for these exact publication bytes.': 'Зупинено. Позицію збережено для цих точних байтів видання.',
    'Stopped. No synchronized publication is loaded; no reading position was saved.': 'Зупинено. Синхронізоване видання не завантажено; позицію читання не збережено.',
    'Already at the first measured interval.': 'Ви вже на першому виміряному інтервалі.',
    'Already at the last measured interval.': 'Ви вже на останньому виміряному інтервалі.',
    'Already at the first chapter.': 'Ви вже на першій главі.',
    'Already at the last chapter.': 'Ви вже на останній главі.',
    'This packaged source mapping does not approve a research quotation.': 'Ця прив’язка до джерела у виданні не підтверджує наукову цитату.',
    'Choose an available output device.': 'Виберіть доступний пристрій виведення звуку.',
    'Audio output is unavailable.': 'Виведення звуку недоступне.',
    'Finish or cancel the current operation before opening recorded reading.': 'Завершіть або скасуйте поточну операцію перед відкриттям читання із запису.',
    'The library changed or is closing. Open recorded reading again.': 'Бібліотека змінилася або закривається. Відкрийте читання із запису повторно.',
    '{title}. Prepared {count} measured intervals. {restored}Choose Play to start recorded audio.': '{title}. Підготовлено виміряних інтервалів: {count}. {restored}Натисніть «Відтворити», щоб почати слухати запис.',
    'Saved position restored. ': 'Збережену позицію відновлено. ',
    'Recorded audio started. Source-time mapping: {accuracy}. {detail}': 'Запис відтворюється. Прив’язка до часу джерела: {accuracy}. {detail}',
    'Text follows observed audio intervals.': 'Текст слідує за спостережуваними аудіоінтервалами.',
    'This external player does not report a playhead; text remains at your selected interval.': 'Зовнішній плеєр не повідомляє позицію відтворення; текст залишається на вибраному інтервалі.',
    '{title}. Chapter {chapter}, measured interval {interval} of {count}. Selected/observed time {position} of {duration} seconds. Playback {state}; position: {accuracy}; source-time mapping: {mapping}. Word timing is unavailable.': '{title}. Глава {chapter}, виміряний інтервал {interval} з {count}. Вибраний або спостережуваний час {position} з {duration} секунд. Відтворення: {state}; позиція: {accuracy}; прив’язка до часу джерела: {mapping}. Час окремих слів недоступний.',
    'The reading position could not be saved: {error}': 'Не вдалося зберегти позицію читання: {error}',
    'Synchronized reading could not open: {error}': 'Не вдалося відкрити синхронізоване читання: {error}',
    'Enter a finite decimal number.': 'Введіть скінченне десяткове число.',
    'A callable reader observer is required.': 'Потрібна функція зворотного виклику для читалки.',
    'Choose an available bounded publication navigation window.': 'Виберіть доступний обмежений діапазон навігації видання.',
    'Choose a bounded publication reading max_bytes.': 'Виберіть допустимий ліміт байтів для читання видання.',
    'Choose a bounded publication reading reserve_bytes.': 'Виберіть допустимий резерв байтів для читання видання.',
    'Publication reading time allowance must be a finite number between 0.001 and 86400.': 'Ліміт часу читання видання має бути скінченним числом від 0,001 до 86400 секунд.',
    'Playback speed must be a finite number between 0.25 and 4.': 'Швидкість відтворення має бути скінченним числом від 0,25 до 4.',
    'Playback pitch must be a finite number between -12 and 12.': 'Висота тону має бути скінченним числом від -12 до 12 півтонів.',
    'Playback volume must be a finite number between 0 and 1.': 'Гучність відтворення має бути скінченним числом від 0 до 1.',
    'Playback stereo balance must be a finite number between -1 and 1.': 'Баланс стереовідтворення має бути скінченним числом від -1 до 1.',
    'Choose a supported synchronized EPUB or DAISY publication.': 'Виберіть підтримуване синхронізоване видання EPUB або DAISY.',
    'Choose a synchronized .epub or DAISY .zip publication.': 'Виберіть синхронізоване видання .epub або DAISY .zip.',
    'Configure a local FFmpeg runtime before preparing recorded audio.': 'Налаштуйте локальний FFmpeg перед підготовкою записаного звуку.',
    'Publication reading preparation cancelled.': 'Підготовку до читання видання скасовано.',
    'Publication reading resource admission stopped.': 'Очікування ресурсів для читання видання зупинено.',
    'Publication preparation reached its selected disk reserve.': 'Під час підготовки видання досягнуто встановленого резерву вільного місця на диску.',
    'Publication capture and decoded PCM exceed the selected byte budget.': 'Зчитане видання та декодований PCM перевищують вибраний ліміт байтів.',
    'Publication and decoded PCM exceed the selected byte budget.': 'Видання та декодований PCM перевищують вибраний ліміт байтів.',
    'The captured publication changed during verification.': 'Зчитане видання змінилося під час перевірки.',
    'Playback preparation cancelled.': 'Підготовку відтворення скасовано.',
    'Playback verification cancelled.': 'Перевірку відтворення скасовано.',
    'Stop recorded playback before changing its controls.': 'Зупиніть відтворення запису перед зміною його параметрів.',
    'Choose a measured publication interval.': 'Виберіть виміряний інтервал видання.',
    'Prepared playback audio changed; reopen the publication.': 'Підготовлений звук змінився; відкрийте видання повторно.',
    'Prepared playback validation failed; reopen the publication.': 'Не вдалося перевірити підготовлене відтворення; відкрийте видання повторно.',
    'Verify the unchanged prepared audio before playback.': 'Перед відтворенням перевірте незмінність підготовленого звуку.',
    'Stop verified playback before saving the publication cursor.': 'Зупиніть перевірене відтворення перед збереженням позиції видання.',
}


def publication_text(language, message, **values):
    """Use the frame's UI locale; unknown diagnostics and user data stay literal."""
    caption = _UK.get(message, media_handoff_caption(language, message)) if language == 'uk' else message
    return caption.format(**values) if values else caption


def publication_accessible_name(caption):
    """Remove a mnemonic suffix or prefix, not content from source documents."""
    caption = re.sub(r' \(&[A-Za-z]\)$', '', caption)
    return re.sub(r'&(&|.)', r'\1', caption)


_STATE_UK = {
    'stopped': 'зупинено', 'starting': 'запуск', 'playing': 'відтворюється',
    'paused': 'призупинено', 'completed': 'завершено', 'error': 'помилка',
    'unavailable': 'недоступно', 'closed': 'закрито',
    'not_started': 'не розпочато', 'driver_reported': 'за даними драйвера',
    'sample_frames': 'за аудіокадрами', 'completed_buffers': 'за завершеними буферами',
    'external_player': 'зовнішній плеєр, позиція не спостерігається',
    'measured_intervals': 'за виміряними інтервалами',
    'estimated_after_time_stretch': 'оцінка після зміни темпу або висоти тону',
}


def publication_state(language, value):
    return _STATE_UK.get(value, value) if language == 'uk' else value

# These labels are presentation-only. Never translate source identifiers,
# measured values, or future unknown provenance values.
_MAPPING_FIELDS_UK = {
    'kind': 'Тип інтервалу',
    'source_ref': 'Посилання на джерело',
    'source_start': 'Початок у джерелі',
    'source_end': 'Кінець у джерелі',
    'start': 'Початок аудіо',
    'end': 'Кінець аудіо',
    'sample_rate': 'Частота дискретизації',
}


def publication_mapping(language, row):
    fields = ('kind', 'source_ref', 'source_start', 'source_end', 'start', 'end', 'sample_rate')
    labels = _MAPPING_FIELDS_UK if language == 'uk' else {}
    return '\n'.join(labels.get(key, key) + ': ' + str(row[key])[:2000]
                     for key in fields if key in row)


def publication_interval_caption(language, number, item):
    unit = 'с' if language == 'uk' else 's'
    return f"{number}. {item['kind']} — {item['start']:.3f} {unit}"


def publication_number(language, value):
    """Accept the decimal separator advertised by the Ukrainian controls."""
    error = publication_text(language, 'Enter a finite decimal number.')
    if not isinstance(value, str):
        raise ValueError(error)
    if language == 'uk' and value.count(',') == 1 and '.' not in value:
        value = value.replace(',', '.')
    try:
        parsed = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError(error) from exc
    if not math.isfinite(parsed):
        raise ValueError(error)
    return parsed
