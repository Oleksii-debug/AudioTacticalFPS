"""English source captions and Ukrainian translations for backup dialogs."""
from .studio_dialog_language import dialog_translator

_UK = {
    'The library folder changed. Choose the backup again.': 'Папка бібліотеки змінилася. Виберіть резервне копіювання знову.',
    'The library folder changed before backup started.': 'Папка бібліотеки змінилася до початку резервного копіювання.',
    'Choose a parent folder for a backup of libraries and retained import jobs': 'Виберіть батьківську папку для резервної копії бібліотек і збережених завдань імпорту',
    'Backup complete': 'Резервне копіювання завершено',
    'Backup folder: {path}': 'Папка резервної копії: {path}',
    'All completed libraries, original files, saved evidence, notes, tags, searches, '
    'reading positions, bookmarks and saved reading-copy projects are included. '
    'Retained import jobs, required source snapshots and pending reviews are included. '
    'External model packs and credentials require separate recovery; inspect the manifest.':
        'Включено всі завершені бібліотеки, оригінальні файли, збережені джерельні свідчення, нотатки, мітки, пошуки, '
        'позиції читання, закладки та збережені проєкти читацьких копій. '
        'Включено збережені завдання імпорту, необхідні знімки джерел і незавершені перевірки. '
        'Зовнішні пакети моделей і облікові дані потребують окремого відновлення; перегляньте маніфест.',
    'Keep this checksum separately; it is needed to verify a restore:': 'Збережіть цю контрольну суму окремо; вона потрібна для перевірки відновлення:',
    'Select the backup folder': 'Виберіть папку резервної копії',
    'Verify backup': 'Перевірити резервну копію',
    'Paste the manifest checksum saved when this backup was created.': 'Вставте контрольну суму маніфесту, збережену під час створення цієї копії.',
    'Choose a parent folder for the restored libraries': 'Виберіть батьківську папку для відновлених бібліотек',
    'Backup restored successfully. Open the restored libraries now?': 'Резервну копію успішно відновлено. Відкрити відновлені бібліотеки зараз?',
    'Restore complete': 'Відновлення завершено',
    'Open restored libraries': 'Відкрити відновлені бібліотеки',
    'Open later': 'Відкрити пізніше',
    'Restored library folder: {path}': 'Папка відновленої бібліотеки: {path}',
    'You can open it later through Library, Open existing library folder.': 'Її можна відкрити пізніше через меню «Бібліотека», «Відкрити наявну папку бібліотеки».',
    'Initialize a new local repository': 'Створити нове локальне сховище',
    'Create snapshot of all libraries and retained inputs': 'Створити знімок усіх бібліотек і збережених вхідних даних',
    'List completed snapshot identities (payloads not verified)': 'Перелік завершених знімків (вміст не перевірено)',
    'Verify a snapshot using a separately saved SHA256': 'Перевірити знімок за окремо збереженою SHA256',
    'Export a snapshot as an ordinary full backup': 'Експортувати знімок як звичайну повну резервну копію',
    'Restore a snapshot to a new library folder': 'Відновити знімок у нову папку бібліотеки',
    'Incremental backup repository': 'Сховище інкрементних резервних копій',
    'Incremental backup action': 'Дія інкрементного резервного копіювання',
    'Choose one operation. Repositories are local and created only by Initialize. Repositories contain readable backup data. The separate Portable snapshots workflow supports password-encrypted copies. Every restore verifies the complete library backup.': 'Виберіть одну дію. Локальні сховища створюються лише командою створення. Вони містять доступні для читання дані резервних копій. Окремий режим переносних знімків підтримує копії, зашифровані паролем. Під час кожного відновлення перевіряється повна резервна копія бібліотеки.',
    'Choose an explicit incremental backup action.': 'Виберіть конкретну дію інкрементного резервного копіювання.',
    'New folder name': 'Назва нової папки',
    'Enter one new folder name. Existing folders and their data are never overwritten.': 'Введіть одну назву нової папки. Наявні папки та їхні дані ніколи не перезаписуються.',
    'Choose one new folder name, not a path.': 'Виберіть одну назву нової папки, а не шлях.',
    'Choose a parent folder outside the library': 'Виберіть батьківську папку поза бібліотекою',
    'Select an existing incremental backup repository': 'Виберіть наявне сховище інкрементних резервних копій',
    'Optional parent snapshot': 'Необов’язковий попередній знімок',
    'Paste a separately saved predecessor SHA256, or leave empty for an independent first snapshot. For a nonempty repository this must match its current snapshot. The predecessor is fully verified; each new snapshot restores independently.': 'Вставте окремо збережену SHA256 попереднього знімка або залиште поле порожнім для першого незалежного знімка. Для непорожнього сховища сума має відповідати поточному знімку. Попередній знімок повністю перевіряється; кожен новий знімок відновлюється незалежно.',
    'Independently saved snapshot SHA256': 'Незалежно збережена SHA256 знімка',
    'Paste the snapshot SHA256 retained separately when it was created. A listing alone does not establish trust in a changed repository.': 'Вставте SHA256 знімка, збережену окремо під час створення. Сам перелік не підтверджує довіру до зміненого сховища.',
    'Choose a parent folder for the new destination': 'Виберіть батьківську папку нового призначення',
    'An operation is already running. Wait or choose Cancel current operation.': 'Операція вже виконується. Зачекайте або виберіть скасування поточної операції.',
    'The selected library changed before the backup operation started.': 'Вибрана бібліотека змінилася до початку резервного копіювання.',
    'The selected library closed or changed before backup execution.': 'Вибрана бібліотека закрилася або змінилася до виконання резервного копіювання.',
    'Incremental backup result': 'Результат інкрементного резервного копіювання',
    'These are committed descriptor identities, not a verification of their payloads.': 'Це ідентифікатори зафіксованих описів, а не підтвердження перевірки їхнього вмісту.',
    'Keep each snapshot SHA256 separately from the repository.': 'Зберігайте SHA256 кожного знімка окремо від сховища.',
    'Unmarked interrupted reservations are not completed snapshots.': 'Перервані резервування без позначки завершення не є завершеними знімками.',
    'Snapshot SHA256: ': 'SHA256 знімка: ',
    'Full backup manifest SHA256: ': 'SHA256 маніфесту повної копії: ',
    'Files: {files}; bytes: {size}': 'Файлів: {files}; байтів: {size}',
    'Older parent metadata is unavailable. A separately saved child token still restores that full snapshot.': 'Метадані старішого попереднього знімка недоступні. Окремо збережений ідентифікатор наступного знімка все ще дає змогу повністю його відновити.',
    'No completed snapshots are present.': 'Завершених знімків немає.',
    'Local backup repository created:\n': 'Локальне сховище резервних копій створено:\n',
    '\n\nChoose Create snapshot to save data. Initialization alone does not back up a library.': '\n\nВиберіть створення знімка для збереження даних. Саме створення сховища не є резервним копіюванням бібліотеки.',
    'Snapshot published.': 'Знімок опубліковано.',
    'New chunks: {count} ({size} bytes).': 'Нових блоків: {count} ({size} байтів).',
    'Reused chunks: {count} ({size} bytes).': 'Повторно використаних блоків: {count} ({size} байтів).',
    'Keep both checksums separately. Every retained payload was read and verified.': 'Зберігайте обидві контрольні суми окремо. Кожен збережений блок даних прочитано та перевірено.',
    'Includes the same typed state and retained inputs as the complete-library backup. Unmanaged external files and credentials are excluded.': 'Містить той самий типізований стан і збережені вхідні дані, що й повна резервна копія бібліотеки. Некеровані зовнішні файли та облікові дані виключено.',
    'All snapshot payloads and the complete library backup were verified.': 'Увесь вміст знімка та повну резервну копію бібліотеки перевірено.',
    'Ordinary full backup published:\n': 'Звичайну повну резервну копію опубліковано:\n',
    'Keep its manifest checksum separately:\n': 'Зберігайте контрольну суму її маніфесту окремо:\n',
    'Library backup restored:\n': 'Резервну копію бібліотеки відновлено:\n',
    'Open it explicitly through Library, Open existing library folder.': 'Відкрийте її явно через меню «Бібліотека», «Відкрити наявну папку бібліотеки».',
    'Restoration does not resume imports, contact providers or open old Studio outputs.': 'Відновлення не поновлює імпорт, не звертається до постачальників і не відкриває старі результати студії.',
    'The snapshot was saved; its repository writer lock needs cleanup before another publication.': 'Знімок збережено; перед наступною публікацією потрібно очистити блокування запису сховища.',
    'The snapshot was saved; its resource reservation needs review before another operation.': 'Знімок збережено; перед наступною операцією потрібно перевірити резервування ресурсів.',
    'The operation completed, but its temporary verification copy could not be removed.': 'Операцію завершено, але тимчасову копію для перевірки не вдалося видалити.',
    'Retained temporary folder: ': 'Збережена тимчасова папка: ',
    'The snapshot or full backup was published, but disk synchronization did not confirm durability. Keep its identity and verify it before relying on it.': 'Знімок або повну резервну копію опубліковано, але синхронізація диска не підтвердила надійність запису. Збережіть ідентифікатор і перевірте копію перед використанням.',
    'Ordinary backup: existing 512 MiB database and import-journal allowance': 'Звичайна копія: чинний ліміт 512 МіБ для бази даних і журналу імпорту',
    'Large originals and catalog: named large-source-v1 profile, including saved large TXT/PDF requests': 'Великі оригінали та каталог: профіль large-source-v1, включно зі збереженими запитами великих TXT/PDF',
    'Choose the capacity profile for this complete backup. The large profile is required for explicitly prepared large TXT/PDF requests. Individual audio and other sidecar limits remain unchanged.': 'Виберіть профіль місткості повної резервної копії. Для явно підготовлених запитів великих TXT/PDF потрібен великий профіль. Ліміти окремих аудіофайлів та інших супровідних даних залишаються незмінними.',
    'Complete-backup capacity': 'Місткість повної резервної копії',
    'Choose an explicit complete-backup capacity profile.': 'Виберіть конкретний профіль місткості повної резервної копії.',
    'The backup capacity dialog did not confirm closure.': 'Закриття діалогу місткості резервної копії не підтверджено.',
    'Backup capacity dialog cleanup also failed: {error}': 'Також не вдалося закрити діалог місткості резервної копії: {error}',
    'The backup dialog did not confirm closure.': 'Закриття діалогу резервного копіювання не підтверджено.',
    'Backup dialog cleanup also failed: {error}': 'Також не вдалося закрити діалог резервного копіювання: {error}',
    'Backup selection not completed: {error}': 'Вибір параметрів резервної копії не завершено: {error}',
    'Restore selection not completed: {error}': 'Вибір параметрів відновлення не завершено: {error}',
    'Backup restored to {path}; opening confirmation did not complete: {error}': 'Резервну копію відновлено до {path}; підтвердження відкриття не завершено: {error}',
}


def backup_caption(language, value):
    """Translate only known presentation strings, never service identities."""
    if language == 'uk' and isinstance(value, str):
        return _UK.get(value, value)
    return value


def backup_translator(frame):
    return dialog_translator(frame, _UK)
