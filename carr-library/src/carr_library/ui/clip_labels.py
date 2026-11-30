"""Fixed captions for the native clip editor; source values stay canonical."""
from .studio_dialog_language import dialog_translator, accessible_caption

_UK = {
    "Chapter audio clips": "Аудіокліпи глави",
    "Clips keep an independent PCM WAV/RF64 copy. Their start does not move spoken lines.\nMusic and ambience duck under speech, microphone and sound-effects tracks.\nSave settings before Preview. Copy and Cut keep the original audio; Paste uses this project session.\nSplit uses a sample boundary outside fades. Join combines adjacent selections of the same source.\nCrossfade overlaps two adjacent clips with paired fades and retains the original chapter extent.\nConsolidate bakes adjacent clips of one track into new PCM; original audio and controls remain saved.": "Кліпи зберігають незалежну копію PCM WAV/RF64. Їхній початок не зміщує репліки.\nМузика й фон приглушуються під мовлення, мікрофон і звукові ефекти.\nЗбережіть параметри перед прослуховуванням. Копіювання та вирізання зберігають оригінал; вставлення діє в цьому сеансі проєкту.\nПоділ відбувається на межі кадру поза плавними переходами. Об'єднання поєднує суміжні фрагменти одного джерела.\nПерехресний перехід накладає два суміжні кліпи та зберігає початкову тривалість глави.\nКонсолідація створює новий PCM із суміжних кліпів однієї доріжки; оригінал і параметри зберігаються.",
    "Start in chapter, seconds": "Початок у главі, секунди",
    "Start in original audio, seconds": "Початок в оригінальному аудіо, секунди",
    "Selected duration, seconds; blank uses remaining audio": "Тривалість фрагмента, секунди; порожнє поле — решта аудіо",
    "Gain, decibels: minus 60 to plus 12": "Підсилення, децибели: від мінус 60 до плюс 12",
    "Stereo balance: minus 1 left, 0 center, plus 1 right": "Стереобаланс: мінус 1 ліворуч, 0 центр, плюс 1 праворуч",
    "Fade in, seconds": "Плавний початок, секунди",
    "Fade out, seconds": "Плавне завершення, секунди",
    "Chapter": "Глава",
    "Clip": "Кліп",
    "Clip name": "Назва кліпу",
    "Track role": "Роль доріжки",
    "Move to chapter": "Перемістити до глави",
    "Minimum chapter duration, seconds": "Мінімальна тривалість глави, секунди",
    "Split position from clip start, seconds": "Позиція поділу від початку кліпу, секунди",
    "Adjacent clip to join, consolidate or crossfade": "Суміжний кліп для об'єднання, консолідації або переходу",
    "Crossfade duration, seconds": "Тривалість перехресного переходу, секунди",
    "No audio starts until Preview is chosen.": "Аудіо не почнеться до вибору прослуховування.",
    "Clip editing status": "Стан редагування кліпів",
    "Choose a chapter.": "Виберіть главу.",
    "Choose an existing clip.": "Виберіть наявний кліп.",
    "Choose a track role.": "Виберіть роль доріжки.",
    "Retain a local PCM WAV or RF64 clip": "Зберегти локальний кліп PCM WAV або RF64",
    "PCM audio (*.wav;*.rf64)|*.wav;*.rf64|All files (*.*)|*.*": "Аудіо PCM (*.wav;*.rf64)|*.wav;*.rf64|Усі файли (*.*)|*.*",
    "Copy or cut a retained clip in this project session first.": "Спочатку скопіюйте або виріжте збережений кліп у цьому сеансі проєкту.",
    "Choose another adjacent clip in this chapter.": "Виберіть інший суміжний кліп цієї глави.",
    "Choose another destination chapter.": "Виберіть іншу главу призначення.",
    "Every clip parameter needs an explicit field.": "Для кожного параметра кліпу потрібне окреме поле.",
    "Enter clip parameters as finite numbers.": "Введіть параметри кліпу як скінченні числа.",
    "Enter crossfade duration as finite seconds.": "Введіть тривалість переходу як скінченне число секунд.",
    "Enter a number for {field}, using a decimal point.": "Введіть число в полі «{field}», використовуючи десяткову крапку.",
    "&Add local audio": "Додати локальне аудіо (&A)",
    "&Save clip settings": "Зберегти параметри кліпу (&S)",
    "&Remove clip": "Видалити кліп (&R)",
    "&Move to chapter": "Перемістити до глави (&M)",
    "Set chapter &duration": "Установити тривалість глави (&D)",
    "&Preview saved clip": "Прослухати збережений кліп (&P)",
    "&Copy clip": "Копіювати кліп (&C)",
    "Cu&t clip": "Вирізати кліп (&T)",
    "Paste c&lip at start": "Вставити кліп у заданій позиції (&L)",
    "Spl&it clip": "Розділити кліп (&I)",
    "&Join adjacent clips": "Об'єднати суміжні кліпи (&J)",
    "Consolidate into &new audio": "Консолідувати в нове аудіо (&N)",
    "Cross&fade adjacent clips": "Перехресний перехід суміжних кліпів (&F)",
    "Close clip editor": "Закрити редактор кліпів",
    "sfx": "Звукові ефекти",
    "ambience": "Фон",
    "music": "Музика",
    "microphone": "Мікрофон",
    "{title} — {track}, start {seconds:g}s": "{title} — {track}, початок {seconds:g} с",
    "{title} — {seconds:g}s": "{title} — {seconds:g} с",
}


def clip_translator(parent):
    return dialog_translator(parent, _UK)


def clip_number(text, value, field):
    try:
        return float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(text("Enter a number for {field}, using a decimal point.", field=text(field))) from exc
