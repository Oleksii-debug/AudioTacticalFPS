"""RES-13: presentation-only regression; no wx or physical input required."""
import pytest
from carr_library.ui.keyboard_labels import dialog_text, localize_load_notice

FIXED = {
    "Command ID must be a stable lowercase command identifier.": "Ідентифікатор команди має бути сталим і містити малі латинські літери.",
    "Context must be a stable lowercase command identifier.": "Ідентифікатор контексту має бути сталим і містити малі латинські літери.",
    "A command needs a nonempty single-line label.": "Команда потребує непорожньої однорядкової назви.",
    "Register a CommandSpec.": "Зареєструйте опис команди CommandSpec.",
    "The command registry is full.": "Реєстр команд заповнено.",
    "Shortcut bindings must be a bounded command-to-shortcut object.": "Прив’язки клавіш мають бути об’єктом відповідності команд і скорочень обмеженого розміру.",
    "Keyboard settings and their folders must not be symbolic links.": "Налаштування клавіатури та їхні папки не можуть бути символічними посиланнями.",
    "The selected keyboard settings file no longer exists. Choose it again.": "Вибраного файла налаштувань клавіатури більше немає. Виберіть його знову.",
    "The keyboard settings folder is invalid.": "Папка налаштувань клавіатури некоректна.",
    "The keyboard settings path must be a regular file.": "Шлях налаштувань клавіатури має вказувати на звичайний файл.",
    "The keyboard settings file must not have hard links.": "Файл налаштувань клавіатури не може мати жорстких посилань.",
    "The keyboard settings file is invalid or exceeds 64 KiB.": "Файл налаштувань клавіатури некоректний або перевищує 64 КіБ.",
    "Keyboard settings changed while opening them. Try again.": "Налаштування клавіатури змінилися під час відкриття. Спробуйте ще раз.",
    "Keyboard settings changed while reading them. Try again.": "Налаштування клавіатури змінилися під час читання. Спробуйте ще раз.",
    "The keyboard settings file exceeds 64 KiB.": "Файл налаштувань клавіатури перевищує 64 КіБ.",
    "The keyboard settings must contain at most 512 command bindings.": "Налаштування клавіатури можуть містити не більше 512 прив’язок команд.",
    "Keyboard settings validation requires immutable bytes.": "Для перевірки налаштувань клавіатури потрібна незмінна послідовність байтів.",
    "The keyboard settings exceed 64 KiB.": "Налаштування клавіатури перевищують 64 КіБ.",
    "Keyboard settings changed in another window. Reload them before saving your changes.": "Налаштування клавіатури змінено в іншому вікні. Завантажте їх повторно перед збереженням змін.",
    "Keyboard settings changed before saving. Reload them before saving your changes.": "Налаштування клавіатури змінилися перед збереженням. Завантажте їх повторно перед збереженням змін.",
    "Keyboard settings are being saved by another window. Try again.": "Налаштування клавіатури зберігаються в іншому вікні. Спробуйте ще раз.",
    "A main-window menu command must use the main context.": "Команда меню головного вікна має використовувати контекст main.",
    "The command is already registered with different metadata.": "Команду вже зареєстровано з іншими метаданими.",
    "The command is not attached to the current menu bar.": "Команду не приєднано до поточного рядка меню.",
}
PREFIX = {
    "Keyboard settings could not be read: ": "Не вдалося прочитати налаштування клавіатури: ",
    "Keyboard settings could not be saved: ": "Не вдалося зберегти налаштування клавіатури: ",
    "This keyboard combination is unavailable: ": "Ця комбінація клавіш недоступна: ",
    "Unknown command: ": "Невідома команда: ",
    "Command ID is already registered: ": "Ідентифікатор команди вже зареєстровано: ",
    "Duplicate native command: ": "Повторювана системна команда: ",
}
NOTICES = {
    'Keyboard settings could not be loaded. Default shortcuts are active. The existing file was kept. Open Options, Keyboard shortcuts to repair it. ': 'Не вдалося завантажити налаштування клавіатури. Діють типові скорочення. Наявний файл збережено. Для виправлення відкрийте Параметри, Клавіатурні скорочення. ',
    'Some keyboard settings conflict with newly installed commands. Safe defaults are active; conflicting defaults are unassigned. The saved file was kept. Review Options, Keyboard shortcuts. ': 'Деякі налаштування клавіатури конфліктують із новими командами. Діють безпечні типові скорочення; конфліктні типові скорочення не призначено. Збережений файл не змінено. Перевірте Параметри, Клавіатурні скорочення. ',
    'The canonical keyboard preferences were kept unchanged. Review Options, Keyboard shortcuts before using them. ': 'Канонічні налаштування клавіатури залишено без змін. Перед використанням перевірте Параметри, Клавіатурні скорочення. ',
    'The older keyboard preferences were kept unchanged. Review Options, Keyboard shortcuts before using them. ': 'Попередні налаштування клавіатури залишено без змін. Перед використанням перевірте Параметри, Клавіатурні скорочення. ',
}


@pytest.mark.parametrize('message,translated', FIXED.items())
def test_owned_fixed_diagnostics(message, translated):
    assert dialog_text('en', message) == message
    assert dialog_text('uk', message) == translated


@pytest.mark.parametrize('prefix,translated', PREFIX.items())
def test_owned_prefix_preserves_literal_suffix(prefix, translated):
    suffix = r'C:\Копія {literal}\a&b.json: [WinError 5] Ctrl+F8'
    assert dialog_text('en', prefix + suffix) == prefix + suffix
    assert dialog_text('uk', prefix + suffix) == translated + suffix
    assert dialog_text('uk', prefix) == prefix


@pytest.mark.parametrize('prefix,translated', NOTICES.items())
def test_load_notice_localizes_owned_suffix(prefix, translated):
    message = 'Keyboard settings changed while reading them. Try again.'
    assert localize_load_notice('en', prefix + message) == prefix + message
    assert localize_load_notice('uk', prefix + message) == translated + FIXED[message]
    external = 'raw error 42 {literal}'
    assert localize_load_notice('uk', prefix + external) == translated + external


@pytest.mark.parametrize('message', ['', 'raw error 42 {literal}', 'external: Keyboard settings could not be read: x', 'Command ID is already registered'])
def test_unknown_message_unchanged(message):
    assert dialog_text('uk', message) == message
    assert localize_load_notice('uk', message) == message
