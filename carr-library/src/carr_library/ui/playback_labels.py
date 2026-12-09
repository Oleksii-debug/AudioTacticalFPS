"""Bilingual presentation for independent playback; unknown diagnostics remain literal."""
import re

from .publication_labels import publication_text

_UK = {
    "Independent playback controls": "Незалежні параметри відтворення",
    "Independent playback controls for the selected recording": "Незалежні параметри відтворення вибраного запису",
    "Recording: {name}": "Запис: {name}",
    "Prepare a private local PCM copy, then choose Play. Speed and pitch are independent of synthesis voice settings. The source recording stays unchanged. Time stretching gives an estimated original-time position; the output device keeps its existing capabilities.": "Підготуйте приватну локальну копію PCM, потім натисніть «Відтворити». Швидкість і висота тону не залежать від налаштувань синтезу голосу. Оригінальний запис не змінюється. Зміна темпу дає приблизну позицію в оригіналі; можливості пристрою виведення залишаються незмінними.",
    "Playback speed multiplier": "Множник швидкості відтворення",
    "Playback pitch in semitones": "Висота тону відтворення, півтони",
    "Playback volume; zero mutes": "Гучність відтворення; нуль вимикає звук",
    "Stereo balance; minus one left, plus one right": "Баланс стерео; мінус один — ліворуч, плюс один — праворуч",
    "Temporary PCM allowance in MiB": "Ліміт тимчасового PCM, МіБ",
    "Preparation and restore allowance in seconds": "Ліміт часу підготовки й відновлення, секунди",
    "&Prepare playback copy": "Підготувати копію для відтворення (&R)",
    "&New playback settings": "Нові параметри відтворення (&N)",
    "Cancel preparation": "Скасувати підготовку (&C)",
    "&Play prepared copy": "Відтворити підготовлену копію (&P)",
    "Pause / &resume": "Призупинити / продовжити (&A)",
    "Go to original &position": "Перейти до позиції в оригіналі (&G)",
    "&Stop playback": "Зупинити відтворення (&S)",
    "Close playback controls": "Закрити параметри відтворення (&L)",
    "Close playback controls and restore the stopped playlist": "Закрити параметри відтворення й відновити зупинений список",
    "Original recording position in seconds": "Позиція в оригінальному записі, секунди",
    "Prepared playback status and source-time qualification": "Стан підготовленого відтворення й точність часу джерела",
    "Discarding cancelled playback preparation": "Видалення скасованої підготовки відтворення",
    "Preparation cancelled. {warnings}": "Підготовку скасовано. {warnings}",
    "Preparing independent playback controls": "Підготовка незалежних параметрів відтворення",
    "Prepared {audio} seconds. Original duration: {source} seconds. Choose Play explicitly. Mapping: {mapping}.": "Підготовлено {audio} с. Тривалість оригіналу: {source} с. Натисніть «Відтворити» явно. Прив’язка часу: {mapping}.",
    "Verifying the original playlist and stopping its player": "Перевірка оригінального списку й зупинення його плеєра",
    "Discarding the private playback copy after Stop": "Видалення приватної копії після зупинення",
    "Choose new playback settings. {warnings}": "Виберіть нові параметри відтворення. {warnings}",
    "Cancellation requested. Waiting for owned preparation and file checks.": "Запитано скасування. Очікуємо завершення підготовки й перевірок файлів.",
    "Prepare playback controls first.": "Спочатку підготуйте параметри відтворення.",
    "Prepared playback stopped; its checked copy remains available.": "Підготовлене відтворення зупинено; перевірена копія залишається доступною.",
    "{state}. This backend does not report a playhead. Prepared duration: {duration} seconds.": "{state}. Цей рушій не повідомляє позицію відтворення. Тривалість підготовленого запису: {duration} с.",
    "{state}: original {position} / {source} seconds; prepared {audio} seconds. Position: {accuracy}; source mapping: {mapping}.": "{state}: оригінал {position} / {source} с; підготовлений запис {audio} с. Позиція: {accuracy}; прив’язка до джерела: {mapping}.",
    "{error} Stop also needs attention: {stop_error}": "{error} Зупинення також потребує уваги: {stop_error}",
    "Closing after the current preparation and owned child have stopped.": "Закриття після завершення поточної підготовки й зупинення дочірнього процесу.",
    "Stopping playback and revalidating the original playlist": "Зупинення відтворення й повторна перевірка оригінального списку",
    "Choose independent playback controls and a local preparation allowance. Prepare does not play audio.": "Виберіть незалежні параметри відтворення та ліміт локальної підготовки. Підготовка не запускає звук.",
    "The selected library or playback recording changed.": "Вибрана бібліотека або запис для відтворення змінилися.",
    "The selected library changed.": "Вибрана бібліотека змінилася.",
    "Playback preparation reached its selected time allowance.": "Підготовка відтворення досягла вибраного ліміту часу.",
    "Discard the prepared derivative before changing playback settings.": "Видаліть підготовлену копію перед зміною параметрів.",
    "The selected recording changed before playback preparation.": "Вибраний запис змінився до підготовки відтворення.",
    "Open the checked playback workspace before preparing controls.": "Відкрийте перевірену робочу область відтворення перед підготовкою параметрів.",
    "Prepare the reviewed playback controls first.": "Спочатку підготуйте перевірені параметри відтворення.",
    "The source recording changed; discard this playback derivative.": "Оригінальний запис змінився; видаліть цю підготовлену копію.",
    "Pause and resume require the current native Windows player.": "Пауза та продовження потребують поточного нативного плеєра Windows.",
    "Start the prepared recording before pausing or resuming.": "Почніть відтворення підготовленого запису перед паузою або продовженням.",
    "Start prepared playback before pausing or resuming.": "Почніть підготовлене відтворення перед паузою або продовженням.",
    "Start the prepared recording before seeking.": "Почніть відтворення підготовленого запису перед переходом до позиції.",
    "The private playback copy changed and was discarded.": "Приватна копія для відтворення змінилася й була видалена.",
    "The original recording changed; its playback copy was discarded.": "Оригінальний запис змінився; його копію для відтворення видалено.",
    "Restoring the checked playlist reached its selected time allowance.": "Відновлення перевіреного списку досягло вибраного ліміту часу.",
    "The original playlist could not be revalidated. Add its current recordings again.": "Не вдалося повторно перевірити оригінальний список. Додайте його поточні записи знову.",
    "Playback window closed before its borrowed player and worker settled.": "Вікно відтворення закрито до завершення роботи спільного плеєра та робочого процесу.",
    "Prepared playback cleanup still owns its player and private PCM.": "Очищення підготовленого відтворення все ще утримує плеєр та приватний PCM.",
    "Prepare the selected playback controls again.": "Підготуйте вибрані параметри відтворення повторно.",
    "Prepared playback PCM was truncated.": "Підготовлений PCM відтворення обрізано.",
    "Prepared playback PCM changed; prepare it again.": "Підготовлений PCM відтворення змінився; підготуйте його повторно.",
    "Stop the owned player and release prepared playback before discarding it.": "Зупиніть плеєр і звільніть підготовлене відтворення перед видаленням.",
    "Choose typed independent playback controls.": "Виберіть типізовані незалежні параметри відтворення.",
    "Choose the existing typed audio budget and callbacks.": "Виберіть наявний типізований аудіоліміт і функції зворотного виклику.",
    "Choose nonempty mono or stereo PCM from 8,000 to 192,000 Hz.": "Виберіть непорожній моно- або стерео-PCM від 8 000 до 192 000 Гц.",
    "The selected playback controls exceed the temporary PCM byte allowance.": "Вибрані параметри відтворення перевищують ліміт байтів тимчасового PCM.",
    "Configure the reviewed local FFmpeg runtime before preparing playback controls.": "Налаштуйте перевірений локальний FFmpeg перед підготовкою параметрів відтворення.",
    "Use the current typed resource coordinator.": "Використовуйте поточний типізований координатор ресурсів.",
    "Configure a positive declared memory allowance.": "Налаштуйте додатний заявлений ліміт пам’яті.",
    "Playback preparation resource admission stopped.": "Очікування ресурсів для підготовки відтворення зупинено.",
    "The selected library changed during playback preparation.": "Вибрана бібліотека змінилася під час підготовки відтворення.",
    "Unexpected playback staging content.": "Неочікуваний вміст тимчасової області відтворення.",
    "Playback preparation exceeded its temporary PCM byte allowance.": "Підготовка відтворення перевищила ліміт байтів тимчасового PCM.",
    "Playback preparation reached its selected free disk reserve.": "Підготовка відтворення досягла вибраного резерву вільного місця на диску.",
    "The selected recording changed while waiting for resources.": "Вибраний запис змінився під час очікування ресурсів.",
    "Playback processing did not preserve its declared frame mapping.": "Обробка відтворення не зберегла заявлену відповідність аудіокадрів.",
    "Verifying the selected recording and local playback processor": "Перевірка вибраного запису й локального процесора відтворення",
    "Preparing independent playback speed, pitch, volume and balance": "Підготовка незалежної швидкості, висоти тону, гучності й балансу",
    "Playback controls prepared. Native playback starts only after explicit approval.": "Параметри відтворення підготовлено. Нативне відтворення почнеться лише після явного підтвердження.",
}


def playback_text(language, message, **values):
    if language != 'uk':
        return message.format(**values) if values else message
    caption = _UK.get(message)
    if caption is None:
        match = re.fullmatch(r'(Original recording position|Prepared playback position) must be a finite number between (\d+(?:\.\d+)?) and (\d+(?:\.\d+)?)\.', message)
        if match:
            name = ('Позиція в оригінальному записі' if match[1] == 'Original recording position'
                    else 'Позиція в підготовленому записі')
            return f'{name} має бути скінченним числом від {match[2]} до {match[3]}.'
        match = re.fullmatch(r'Prepared (\d+(?:\.\d+)?) seconds of playback PCM', message)
        if match:
            return f'Підготовлено {match[1]} с PCM для відтворення'
        return publication_text(language, message, **values)
    return caption.format(**values) if values else caption
