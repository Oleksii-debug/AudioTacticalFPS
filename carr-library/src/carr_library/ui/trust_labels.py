"""Native signed-update captions; owner terms and release notes remain literal."""
from .studio_dialog_language import dialog_translator

UK = {
    "License and signed updates": "Ліцензія й підписані оновлення",
    "License and update status": "Стан ліцензії та оновлень",
    "Private perpetual installation. Local operation does not require an account or periodic connection. Reading, export, backups, recovery and existing outputs remain available.": "Приватна безстрокова інсталяція. Локальна робота не потребує облікового запису чи періодичного з’єднання. Читання, експорт, резервні копії, відновлення й попередні результати залишаються доступними.",
    "Read signed client status": "Перевірка стану підписаних оновлень",
    "Refresh license status": "Оновити стан ліцензії",
    "Import signed permission file": "Імпортувати підписаний дозвіл",
    "Check renewal now": "Перевірити продовження дозволу",
    "Check configured online source": "Перевірити налаштоване джерело в інтернеті",
    "Check offline update repository": "Перевірити локальне сховище оновлень",
    "Choose the signed offline repository folder": "Виберіть теку з підписаним сховищем оновлень",
    "Check signed update": "Перевірка підписаного оновлення",
    "Review signed update": "Перегляд підписаного оновлення",
    "Verified update details": "Перевірені відомості про оновлення",
    "Download verified package": "Завантажити перевірений пакунок",
    "Prepare signed update package": "Підготовка підписаного пакунка оновлення",
    "Cancel": "Скасувати",
    "Close": "Закрити",
    "Update setup information": "Як налаштовуються оновлення",
    "Signed update setup": "Налаштування підписаних оновлень",
    "Signed updates are available from the owner's configured HTTPS source or an offline repository.": "Доступні підписані оновлення з налаштованого власником HTTPS-джерела або з локального сховища.",
    "Signed offline update checks are available.": "Доступна перевірка підписаного локального сховища оновлень.",
    "No signed update source has been configured for this installation.": "Для цієї копії не налаштовано джерело підписаних оновлень.",
    "Updates and renewal never remove access to reading, export, backups, recovery or prior outputs.": "Оновлення й продовження дозволу не забирають доступ до читання, експорту, резервних копій, відновлення та попередніх результатів.",
    "This copy has no update source approved by its owner. Obtain a complete new application package from the owner and install it in a new folder. Your research library is separate; reading, export, backups and prior outputs remain available.": "Для цієї копії немає схваленого власником джерела оновлень. Отримайте у власника повний новий пакунок програми та встановіть його в нову теку. Дослідницька бібліотека зберігається окремо; читання, експорт, резервні копії та попередні результати залишаються доступними.",
    "Updates connect only after you choose Check. The installed owner profile fixes the publisher trust, product, channel and server. A downloaded file or a pasted address cannot replace that trust. If the profile is missing, ask the owner for a complete installation package with updates configured.": "З’єднання для оновлень починається лише після вашої команди «Перевірити». Установлений профіль власника визначає довіреного видавця, продукт, канал і сервер. Завантажений файл або введена адреса не можуть підмінити цю довіру. Якщо профілю немає, попросіть власника надати повний інсталяційний пакунок із налаштованими оновленнями.",
    "Use Cancel current operation to stop checking, downloading or preparing a folder. A cancelled transfer keeps only an unverified resumable prefix; a package already verified and saved stays available.": "Щоб зупинити перевірку, завантаження або підготовку теки, виберіть «Скасувати поточну операцію». Після скасування завантаження може залишитися лише неперевірена частина для продовження; уже перевірений і збережений пакунок залишається доступним.",
    "Configured update source: {endpoint}": "Налаштоване джерело оновлень: {endpoint}",
    "Product: {product}; channel: {channel}; installed build: {build}": "Продукт: {product}; канал: {channel}; установлена збірка: {build}",
    "Product: {product}": "Продукт: {product}",
    "Channel: {channel}": "Канал: {channel}",
    "Version: {version}; build {build}": "Версія: {version}; збірка {build}",
    "Source commit: {source_commit}": "Версія вихідного коду: {source_commit}",
    "Data schema: {data_schema}": "Схема даних: {data_schema}",
    "Target: {target}": "Пакунок: {target}",
    "Bytes: {length}": "Байтів: {length}",
    "Package SHA256: {sha256}": "SHA256 пакунка: {sha256}",
    "This action prepares the verified package. It does not interrupt open work or replace the running application.": "Ця дія готує перевірений пакунок. Відкрита робота не переривається, а запущена програма не замінюється.",
    "Verified package ready": "Перевірений пакунок готовий",
    "Verified package and next step": "Перевірений пакунок і наступний крок",
    "Verified package: {path}\n\nChoose a new application folder to prepare the complete package. After preparation, open that folder and run Install.cmd. Keep this application and your library in their current folders until you choose to switch. Use Backup before opening existing data with another version.": "Перевірений пакунок: {path}\n\nВиберіть нову теку програми, щоб підготувати повний пакунок. Після підготовки відкрийте її та запустіть Install.cmd. Цю програму й бібліотеку залиште в поточних теках, доки самі не вирішите перейти на нову версію. Перед відкриттям наявних даних іншою версією створіть резервну копію.",
    "Prepare new application folder": "Підготувати нову теку програми",
    "Choose the parent folder for the new application": "Виберіть батьківську теку для нової програми",
    "New application folder name": "Назва нової теки програми",
    "Preparing new application folder": "Підготовка нової теки програми",
    "New application folder ready": "Нова тека програми готова",
    "Prepared folder: {path}\n\nOpen this folder and run Install.cmd. This operation prepared verified files only. The running application, your selected library, models and previous outputs were not activated or replaced.": "Підготовлена тека: {path}\n\nВідкрийте її та запустіть Install.cmd. Ця операція лише підготувала перевірені файли. Запущену програму, вибрану бібліотеку, моделі й попередні результати не активовано й не замінено.",
    "Open prepared folder": "Відкрити підготовлену теку",
    "The verified folder is ready, but Windows could not open it: {path}": "Перевірена тека готова, але Windows не зміг відкрити її: {path}",
    "Signed update operation stopped: {error}": "Операцію з підписаним оновленням зупинено: {error}",
    "Signed client status is unavailable. Reading, saving, export, backup and recovery remain available.": "Не вдалося отримати стан підписаних оновлень. Читання, збереження, експорт, резервне копіювання й відновлення залишаються доступними.",
}


def translator(parent):
    return dialog_translator(parent, UK)


def readable_status(controller, tr, value=None):
    raw = controller.status_text() if value is None else value
    text = "\n\n".join(tr(part) for part in raw.split("\n\n"))
    source = getattr(controller, "source", None)
    if source is not None:
        text += "\n\n" + tr("Configured update source: {endpoint}", endpoint=source.endpoint)
        text += "\n" + tr("Product: {product}; channel: {channel}; installed build: {build}",
                          product=source.product, channel=source.channel, build=source.current_build)
    return text
