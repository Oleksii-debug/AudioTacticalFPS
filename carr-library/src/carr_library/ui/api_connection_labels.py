"""Ukrainian captions for connection settings; stored provider values stay literal."""
from .provider_ocr_labels import UK as OCR_UK

UK = {
    "Local research (Qwen3)": "Локальні дослідження (Qwen3)",
    **OCR_UK,
    'Reviewed provider plans (&J)': 'Погоджені плани запитів (&J)',
    '&History and costs': 'Історія та витрати (&H)',
    'Test co&nnection': 'Перевірити підключення (&N)',
    'Test connection': 'Перевірка підключення',
    'Connection testing uses a real provider operation and may incur a charge. You must select and review the exact permitted input. Continue to the existing task review?':
        'Перевірка підключення виконує справжню операцію провайдера й може бути платною. Потрібно вибрати й переглянути саме дозволені вхідні дані. Перейти до перегляду завдання?',
    'Connection test: this is a real provider operation and may incur a charge. It is not a free credential-only check.':
        'Перевірка підключення: це справжня операція провайдера, яка може бути платною. Це не безкоштовна перевірка лише облікових даних.',
    'Text length: {characters} characters. SHA-256: {digest}':
        'Довжина тексту: {characters} символів. SHA-256: {digest}',
    'Exact synthetic test text: {text}': 'Точний синтетичний текст перевірки: {text}',
    'Translate this English test text to Ukrainian.': 'Перекласти цей англійський тестовий текст українською.',
    'Provider voice ID: {voice}': 'Ідентифікатор голосу провайдера: {voice}',
    'Duration: {seconds} seconds': 'Тривалість: {seconds} с',
    'Send this exact task now?': 'Надіслати саме це завдання зараз?',
    'Add this exact task to the plan? No request will be sent until the complete plan is reviewed and approved.':
        'Додати саме це завдання до плану? Запит не буде надіслано, доки весь план не буде переглянуто й погоджено.',
    'The provider task review is incomplete. Reopen this dialog.':
        'Перегляд завдання провайдера неповний. Знову відкрийте це вікно.',
    'The provider result was saved to {output}, but its private history could not be completed. Operation {operation}. Do not repeat the paid request.':
        'Результат провайдера збережено в {output}, але його приватну історію не вдалося завершити. Запит {operation}. Не повторюйте платний запит.',
    'Verified raw recovery copy: {path}': 'Перевірена копія початкової відповіді для відновлення: {path}',
    "The selected library changed. Reopen translation before reviewing a request.":
        "Вибрана бібліотека змінилася. Знову відкрийте переклад перед переглядом запиту.",
    "The selected translation connection changed or was removed. Reopen AI/API connections and select it again.":
        "Вибране підключення перекладу змінено або видалено. Знову відкрийте підключення ШІ та API й виберіть його.",
    "AI and API connections":
        "Підключення ШІ та API",
    "Default: LOCAL ONLY. Profiles do not enable automatic external requests.":
        "Типово — лише локальна робота. Профілі не вмикають автоматичні зовнішні запити.",
    "Saved provider accounts":
        "Збережені підключення до постачальників",
    "Connection status":
        "Стан підключення",
    "&Add profile":
        "Додати профіль (&A)",
    "&Edit profile":
        "Змінити профіль (&E)",
    "&Remove profile and key":
        "Видалити профіль і ключ (&R)",
    "E&xport profiles":
        "Експортувати профілі (&X)",
    "&Import profiles":
        "Імпортувати профілі (&I)",
    "Run a re&viewed task":
        "Виконати погоджене завдання (&V)",
    "Cl&ose":
        "Закрити (&C)",
    "{name}: {provider}, {model}, {scope}":
        "{name}: {provider}, {model}, {scope}",
    "local service":
        "локальний сервіс",
    "remote, approval required":
        "зовнішній сервіс; потрібне погодження",
    "Select a saved provider profile.":
        "Виберіть збережений профіль постачальника.",
    "No profiles. Local voices and local music do not require API keys.":
        "Профілів немає. Локальним голосам і локальній музиці ключі API не потрібні.",
    "{name}\nEndpoint: {endpoint}\nModel: {model}\nCapabilities: {capabilities}\nCredential: {credential}\nNo requests have been sent by opening this dialog.":
        "{name}\nАдреса: {endpoint}\nМодель: {model}\nМожливості: {capabilities}\nОблікові дані: {credential}\nВідкриття цього вікна не надсилає запитів.",
    "stored in Windows vault":
        "збережено в диспетчері облікових даних Windows",
    "not connected":
        "не підключено",
    "Provider adapter":
        "Адаптер постачальника",
    "Local or remote OpenAI-compatible text model":
        "Локальна або зовнішня текстова модель із сумісним API OpenAI",
    "ElevenLabs speech, music and sound effects":
        "ElevenLabs: мовлення, музика та звукові ефекти",
    "Google Cloud Translation Basic v2 (NMT)":
        "Google Cloud Translation Basic v2 (NMT)",
    "Google Cloud Translation Advanced v3 (NMT; IAM/ADC OAuth)":
        "Google Cloud Translation Advanced v3 (NMT; IAM/ADC OAuth)",
    "Local LibreTranslate service (explicit loopback; no credentials)":
        "Локальний LibreTranslate: явно вибрана адреса цього комп’ютера, без облікових даних",
    "Local Qwen 2.5 translation (English/Ukrainian; reviewed runtime)":
        "Локальний переклад Qwen 2.5: англійська й українська; перевірений рушій",
    "Local English/Ukrainian translator (Hy-MT3)":
        "Локальний перекладач англійської та української (Hy-MT3)",
    "Address shown by your local translator":
        "Адреса у вікні локального перекладача",
    "Friendly account name":
        "Зрозуміла назва підключення",
    "Advanced v3 project":
        "Проєкт Advanced v3",
    "Google Cloud numeric project number":
        "Числовий номер проєкту Google Cloud",
    "Advanced v3 location":
        "Регіон Advanced v3",
    "Model location: global, or the same region as your existing glossary (for example us-central1)":
        "Регіон моделі: global або регіон наявного глосарія, наприклад us-central1",
    "Selected llama.cpp b6000 origin; explicit loopback IP and port":
        "Адреса вибраного llama.cpp b6000: явна локальна IP-адреса та порт",
    "Selected local translator origin; loopback IP and port":
        "Адреса вибраного локального перекладача: локальна IP-адреса та порт",
    "Your reviewed local runtime label; the API does not attest model files":
        "Назва переглянутого локального рушія; API не підтверджує файли моделі",
    "API base URL (loopback IP for local service)":
        "Базова адреса API; для локального сервісу — IP-адреса цього комп’ютера",
    "Installed model ID or provider model ID":
        "Ідентифікатор установленої моделі або моделі постачальника",
    "Connection profile":
        "Профіль підключення",
    "Network location":
        "Розташування сервісу",
    "User-installed loopback service":
        "Установлений користувачем сервіс на цьому комп’ютері",
    "Remote HTTPS provider; per-task approval required":
        "Зовнішній постачальник HTTPS; кожне завдання потребує погодження",
    "Capability for this profile and model":
        "Можливість цього профілю й моделі",
    "Speech synthesis":
        "Синтез мовлення",
    "Music generation":
        "Створення музики",
    "Sound effects":
        "Звукові ефекти",
    "OAuth access token":
        "Токен доступу OAuth",
    "API key":
        "Ключ API",
    "IAM/ADC OAuth access token (masked), not an API key or JSON file. Leave blank only to keep an unchanged profile credential.":
        "Токен доступу OAuth IAM/ADC (прихований), не ключ API чи файл JSON. Залишайте порожнім лише для збереження облікових даних незміненого профілю.",
    "API key (masked). Leave blank for local access or to keep an unchanged profile key.":
        "Ключ API (прихований). Залиште порожнім для локального доступу або збереження ключа незміненого профілю.",
    "OAuth token expiry":
        "Строк дії токена OAuth",
    "Actual expiry with UTC offset, for example 2026-11-27T15:30:00Z. This app does not discover ADC files, run gcloud or refresh tokens.":
        "Фактичний строк дії зі зміщенням UTC, наприклад 2026-11-27T15:30:00Z. Програма не шукає файли ADC, не запускає gcloud і не оновлює токени.",
    "OAuth credential update":
        "Оновлення облікових даних OAuth",
    "Replace credential; require fresh approval for saved jobs":
        "Замінити облікові дані; збережені завдання потребуватимуть нового погодження",
    "I confirm this renews the same account; preserve exact existing approvals":
        "Підтверджую поновлення того самого облікового запису; зберегти наявні точні погодження",
    "Profile saved. No credential test or generation request was sent.":
        "Профіль збережено. Запитів на перевірку облікових даних чи генерацію не надсилалося.",
    "Remove {name} and its saved API key?":
        "Видалити {name} і збережений ключ API?",
    "Remove connection":
        "Видалення підключення",
    "Profile removed.":
        "Профіль видалено.",
    "Export profiles without API keys":
        "Експорт профілів без ключів API",
    "JSON files (*.json)|*.json":
        "Файли JSON (*.json)|*.json",
    "Profiles exported without keys or credential references. Reconnect on the destination computer.":
        "Профілі експортовано без ключів і посилань на облікові дані. На іншому комп’ютері підключіться знову.",
    "Import profiles without API keys":
        "Імпорт профілів без ключів API",
    "{name}\nEndpoint: {endpoint}\nModel: {model}\nCapabilities: {capabilities}\nLocation: {scope}":
        "{name}\nАдреса: {endpoint}\nМодель: {model}\nМожливості: {capabilities}\nРозташування: {scope}",
    "Add {count} connection profiles?\n\n{profiles}\n\nExisting profiles will be kept. Keys and task approvals are not imported. Reconnect external accounts before use. Every task still needs separate approval.":
        "Додати профілі підключення: {count}?\n\n{profiles}\n\nНаявні профілі буде збережено. Ключі та погодження завдань не імпортуються. Перед використанням зовнішніх облікових записів підключіться знову. Кожне завдання потребує окремого погодження.",
    "Review imported connection profiles":
        "Перегляд профілів для імпорту",
    "Imported {count} profiles. No requests were sent. Reconnect external accounts and review each task before running it.":
        "Імпортовано профілі: {count}. Запитів не надіслано. Підключіть зовнішні облікові записи та погодьте кожне завдання перед виконанням.",
    "The selected export contains no connection profiles.":
        "Вибраний файл експорту не містить профілів підключення.",
    "The selected profile export is invalid or exceeds its size limit.":
        "Вибраний файл експорту профілів пошкоджений або перевищує дозволений розмір.",
    "Import an exported profile file without keys or credential references.":
        "Імпортуйте експортований файл профілів без ключів і посилань на облікові дані.",
    "Review the imported connection profiles before adding them.":
        "Перегляньте профілі підключення перед додаванням.",
    "Imported profiles are visible, but directory synchronization failed. Reopen connection settings before repeating the import.":
        "Імпортовані профілі вже доступні, але синхронізація папки не завершилася. Перш ніж повторювати імпорт, відкрийте налаштування підключень знову.",
    "Task":
        "Завдання",
    "Task data":
        "Дані завдання",
    "Only this exact text will be sent to the selected service.":
        "Вибраному сервісу буде надіслано лише цей точний текст.",
    "Voice":
        "Голос",
    "Provider voice ID":
        "Ідентифікатор голосу постачальника",
    "Duration":
        "Тривалість",
    "Duration in seconds for this request":
        "Тривалість цього запиту в секундах",
    "Approved estimated cost":
        "Погоджена оцінка вартості",
    "Enter your reviewed maximum estimate in USD. Provider billing can differ; unknown cost requires review.":
        "Введіть переглянуту максимальну оцінку в доларах США. Рахунок постачальника може відрізнятися; невідома вартість потребує перевірки.",
    "Choose a new result file":
        "Виберіть новий файл результату",
    "Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\nTask: {capability}\nText length: {characters} characters.\nEstimated cost approved: USD {value}.\nOutput: {output}\nOne request only. No automatic retry or fallback. The provider may retain submitted text according to its terms. Send this exact task now?":
        "Постачальник: {name}\nАдреса: {endpoint}\nМодель: {model}\nЗавдання: {capability}\nДовжина тексту: {characters} символів.\nПогоджена оцінка вартості: USD {value}.\nРезультат: {output}\nЛише один запит. Без автоматичної повторної спроби чи заміни постачальника. Постачальник може зберігати надісланий текст відповідно до своїх умов. Надіслати саме це завдання зараз?",
    "Approve task data and estimated cost":
        "Погодити дані завдання й оцінку вартості",
    "Running approved provider task":
        "Виконання погодженого завдання постачальника",
    "Provider output saved: {output}. Recorded cost is an estimate; actual billing was not supplied by the provider.":
        "Результат постачальника збережено: {output}. Записана вартість є оцінкою; постачальник не надав фактичного рахунку.",
    "Enter a nonnegative decimal amount in USD.":
        "Введіть невід’ємну суму в доларах США; десятковий роздільник — крапка.",
    "Enter a USD amount from 0 to 10000 with at most six decimal places.":
        "Введіть суму в доларах США від 0 до 10000, не більше шести цифр після крапки.",
    "OpenAI-compatible speech recognition (reviewed audio upload)":
        "Розпізнавання мовлення через сумісний з OpenAI API (погоджене надсилання аудіо)",
    "ElevenLabs voice cloning (authorized recordings)":
        "Клонування голосу через ElevenLabs (записи з дозволом власника голосу)",
    "Select a supported audio upload task.":
        "Виберіть підтримуване завдання надсилання аудіо.",
    "The selected profile does not support this audio task.":
        "Вибраний профіль не підтримує це аудіозавдання.",
    "I own this voice or have the speaker's permission to create a voice profile. I am allowed to send the selected recordings to this provider. Continue to select recordings?":
        "Це мій голос або я маю дозвіл мовця створити його голосовий профіль. Я маю право надіслати вибрані записи цьому постачальнику. Перейти до вибору записів?",
    "I am allowed to send the selected recordings to this provider for transcription. Continue to select recordings?":
        "Я маю право надіслати вибрані записи цьому постачальнику для розпізнавання мовлення. Перейти до вибору записів?",
    "Permission for selected recordings": "Дозвіл на використання вибраних записів",
    "Select permitted PCM WAV recordings": "Виберіть дозволені записи PCM WAV",
    "PCM WAV recordings (*.wav)|*.wav": "Записи PCM WAV (*.wav)|*.wav",
    "Voice profile name": "Назва голосового профілю",
    "Name for this voice in the selected provider account": "Назва цього голосу у вибраному обліковому записі постачальника",
    "Recording language": "Мова запису",
    "Optional ISO language code, such as uk or en. Leave blank for provider detection.":
        "Необов’язковий код мови ISO, наприклад uk або en. Залиште порожнім, щоб мову визначив постачальник.",
    "Save this provider result as a new JSON file.": "Збережіть результат постачальника в новий файл JSON.",
    "{source}: {seconds:.3f} seconds, {size} bytes. Upload name: {name}.":
        "{source}: {seconds:.3f} с, {size} байтів. Назва під час надсилання: {name}.",
    "Voice cloning": "Клонування голосу",
    "Speech recognition": "Розпізнавання мовлення",
    "not applicable": "не застосовується",
    "provider detection": "визначає постачальник",
    "Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\nTask: {task}\nSelected immutable audio snapshots:\n{inventory}\nVoice name: {voice}\nRecording language: {language}\nEstimated cost approved: USD {value}.\nOutput: {output}\nOnly these audio bytes will be sent, using generic sample names. The provider may retain the recordings according to its terms. One request only; no automatic retry or fallback. A created voice may require the provider's verification before use. Send this exact task now?":
        "Постачальник: {name}\nАдреса: {endpoint}\nМодель: {model}\nЗавдання: {task}\nВибрані незмінні копії аудіо:\n{inventory}\nНазва голосу: {voice}\nМова запису: {language}\nПогоджена оцінка вартості: USD {value}.\nРезультат: {output}\nБуде надіслано лише ці аудіодані під нейтральними назвами зразків. Постачальник може зберігати записи відповідно до своїх умов. Лише один запит; без автоматичного повтору чи заміни постачальника. Створений голос може потребувати перевірки постачальником перед використанням. Надіслати саме це завдання зараз?",
    "Provider verification required before use.": "Перед використанням потрібна перевірка постачальником.",
    "The provider reported that verification is not required.": "Постачальник повідомив, що перевірка не потрібна.",
    "Voice ID: {voice}. {status} No speech request was made.": "Ідентифікатор голосу: {voice}. {status} Запит на озвучення не надсилався.",
    "Transcript preview (up to 4000 characters):\n{transcript}": "Попередній перегляд розпізнаного тексту (до 4000 символів):\n{transcript}",
    "The provider completed the request without recognizing speech.": "Постачальник завершив запит, але не розпізнав мовлення.",
    "voice_cloning": "Клонування голосу",
    "transcription": "Розпізнавання мовлення",
    "Use bounded plain text for the audio task.": "Введіть звичайний текст у межах допустимої довжини для цього аудіозавдання.",
    "Choose a complete PCM WAV file within the 20 MiB audio limit.": "Виберіть повний файл PCM WAV розміром до 20 МіБ.",
    "Select one to five PCM WAV files, at most 20 MiB in total.": "Виберіть від одного до п’яти файлів PCM WAV загальним розміром до 20 МіБ.",
    "Use an exact typed audio upload request.": "Створіть аудіозавдання через відповідну команду програми.",
    "The audio cannot be framed unambiguously for this reviewed task.": "Не вдалося однозначно підготувати аудіодані для цього погодженого запиту.",
    "The reviewed audio request exceeds its byte limit.": "Погоджений аудіозапит перевищує допустимий розмір.",
    "Choose a complete PCM WAV with one or two channels and positive duration.": "Виберіть повний PCM WAV з одним або двома каналами й ненульовою тривалістю.",
    "Use a simple WAV upload name without a path.": "Використайте просту назву WAV без шляху до папки.",
    "Audio selection cancelled before transmission.": "Вибір аудіо скасовано до надсилання даних.",
    "This audio upload supports PCM WAV files only.": "Для цього надсилання підтримуються лише файли PCM WAV.",
    "Choose voice registration or speech transcription.": "Виберіть створення голосового профілю або розпізнавання мовлення.",
    "Confirm permission to process and upload the selected audio and voice.": "Підтвердьте дозвіл на обробку й надсилання вибраного аудіо та голосу.",
    "Select distinct WAV uploads within the file and byte limits.": "Виберіть різні WAV-зразки в межах допустимої кількості й загального розміру.",
    "Select the dedicated ElevenLabs instant voice registration profile.": "Виберіть окремий профіль створення голосу ElevenLabs.",
    "Select the dedicated compatible transcription profile.": "Виберіть окремий сумісний профіль розпізнавання мовлення.",
    "Unsupported or incomplete audio provider response; no result was accepted.": "Відповідь аудіопостачальника неповна або не підтримується; результат не прийнято.",
    "The selected local audio changed or could not be read safely.": "Вибраний локальний аудіофайл змінився або його не вдалося безпечно прочитати.",
    "A source-language hint only applies to transcription.": "Мову оригіналу можна вказати лише для розпізнавання мовлення.",
    "Transcription requires exactly one WAV file and no voice name.": "Для розпізнавання потрібен рівно один WAV-файл; назва голосу не застосовується.",
    "Choose an ISO 639 language code or leave it empty for detection.": "Введіть код мови ISO 639 або залиште поле порожнім для автоматичного визначення.",
    "Choose a two-letter ISO 639-1 language code or leave it empty for detection.": "Введіть дволітерний код мови ISO 639-1 або залиште поле порожнім для автоматичного визначення.",
    "Selected audio exceeds the 20 MiB total limit.": "Загальний розмір вибраного аудіо перевищує 20 МіБ.",
    "Use a dedicated compatible text-reasoning or transcription profile.": "Використайте окремий сумісний профіль для текстової моделі або розпізнавання мовлення.",
    "The speech/music adapter supports speech, music, sound effects and voice registration.": "Цей адаптер підтримує озвучення, музику, звукові ефекти й створення голосового профілю.",
    "Voice registration requires its dedicated instant-voice-cloning profile.": "Для створення голосу потрібен окремий профіль instant-voice-cloning.",
    "Invalid typed audio upload route or multipart framing.": "Неприпустимий маршрут або формат підготовленого аудіозапиту.",
    "Only the typed audio upload adapter may send multipart data.": "Надсилати аудіофайли може лише відповідний адаптер аудіозавдань.",
    "The selected structured provider returned an unexpected content type.": "Вибраний постачальник повернув відповідь у неочікуваному форматі.",
    "Choose a new output file in a local folder.": "Виберіть новий файл результату в локальній папці.",
    "The audio task encountered a local file error. No automatic retry was made. Check the destination and the saved operation before running another request.":
        "Під час аудіозавдання виникла помилка локального файлу. Автоматичного повтору не було. Перед новим запитом перевірте шлях результату та збережену операцію.",
    "The audio provider task failed. No automatic retry was made. Review the connection and the saved operation before running another request.":
        "Завдання аудіопостачальника не виконано. Автоматичного повтору не було. Перед новим запитом перевірте підключення та збережену операцію.",
    "Recover the complete result from {path}.": "Відновіть повний результат із файлу {path}.",
    "A partial result may remain at {path}.": "Частина результату може залишитися у файлі {path}.",
    "The provider completed but its output could not be saved. {recovery} Operation {operation}; do not repeat the paid request.":
        "Постачальник завершив завдання, але зберегти результат не вдалося. {recovery} Операція {operation}; не повторюйте платний запит.",
    "Provider operation cancelled before transmission.": "Операцію постачальника скасовано до надсилання даних.",
    "Provider operation stopped before transmission. No request was sent.": "Операцію постачальника зупинено до передавання даних. Запит не надсилався.",
    "Provider operation did not complete. Review its uncertain charge status before retrying.":
        "Операцію постачальника не завершено. Перед повтором перевірте її невизначений стан оплати.",
    "Provider operation stopped before transmission. No request was sent. The local reservation could not be settled; review the ledger before retrying.":
        "Операцію постачальника зупинено до передавання даних. Запит не надсилався. Локальний резерв не вдалося закрити; перед повтором перевірте журнал операцій.",
    "Provider operation did not complete. Review its uncertain charge status before retrying. The local reservation could not be settled; review the ledger before retrying.":
        "Операцію постачальника не завершено. Перед повтором перевірте її невизначений стан оплати. Локальний резерв не вдалося закрити; перевірте журнал операцій.",
    "Operation already recorded; reconcile its result before any retry.":
        "Операцію вже записано; перед повтором звірте її результат.",
    "Provider operation is active or its local lock is unavailable.":
        "Операція постачальника ще виконується або її локальне блокування недоступне.",
    "The approved call count or budget would be exceeded.":
        "Було б перевищено погоджену кількість запитів або бюджет.",
    "Reconcile the previous uncertain or interrupted request before continuing this job.":
        "Перш ніж продовжити завдання, звірте результат попереднього запиту з невизначеним станом або перерваного запиту.",
    "Review and approve the exact task before running it.": "Перед виконанням перегляньте й погодьте це точне завдання.",
    "This provider, model or task data is outside the approved job.": "Цей постачальник, модель або дані не входять до погодженого завдання.",
    "This profile does not provide the requested capability.": "Цей профіль не підтримує потрібної можливості.",
    "LOCAL ONLY blocks every remote provider request.": "Режим «ЛИШЕ ЛОКАЛЬНО» блокує всі запити до зовнішніх постачальників.",
    "Authorize this exact local service before sending it task data.": "Погодьте цей точний локальний сервіс перед передаванням даних завдання.",
    'The selected library changed. Reopen translation before reviewing a request.': 'Вибрана бібліотека змінилася. Знову відкрийте переклад перед переглядом запиту.',
    'The selected translation connection changed or was removed. Reopen AI/API connections and select it again.': 'Вибране підключення перекладу змінено або видалено. Знову відкрийте підключення ШІ та API й виберіть його.',
    'Connection &preferences': 'Налаштування підключень (&P)',
    'Run a &default task': 'Завдання з типовим підключенням (&D)',
    'Adapter capa&bilities': 'Можливості адаптера (&B)',
    'Preference scope': 'Область налаштувань',
    'This library': 'Ця бібліотека',
    'Current workspace': 'Поточний робочий простір',
    'Connection preferences': 'Налаштування підключень',
    'Task network mode': 'Мережевий режим завдань',
    'Allowed accounts': 'Дозволені підключення',
    'Default account for a task': 'Типове підключення для завдання',
    'Clear a task default': 'Прибрати типове підключення для завдання',
    'LOCAL ONLY — no remote requests': 'ЛИШЕ ЛОКАЛЬНО — без зовнішніх запитів',
    'APPROVED REMOTE — exact reviewed account and data only': 'ПОГОДЖЕНІ ЗОВНІШНІ ЗАПИТИ — лише точні переглянуті підключення й дані',
    'HYBRID — explicit local or remote task choice; no fallback': 'ГІБРИДНИЙ — явний вибір локального або зовнішнього завдання; без автоматичної заміни',
    'Mode override for this task only': 'Інший режим лише для цього завдання',
    'Select accounts available to project defaults. Every task still needs its own review. An explicit task override never changes this list.': 'Виберіть підключення, доступні для типових завдань проєкту. Кожне завдання потребує окремого перегляду. Явний вибір для одного завдання не змінює цей перелік.',
    'Connection preferences saved. No task or network access was approved.': 'Налаштування підключень збережено. Жодного завдання чи мережевого доступу не погоджено.',
    'Installed adapter capabilities; model quality and provider rights require separate review.': 'Можливості встановленого адаптера; якість моделі й права постачальника потребують окремої перевірки.',
    'Task network mode: {mode}. Only this exact account is allowed. Project defaults do not approve requests.\n': 'Мережевий режим завдання: {mode}. Дозволено лише це точне підключення. Типові налаштування проєкту не погоджують запитів.\n',
    'Choose a valid library or project preference scope.': 'Виберіть коректну область налаштувань бібліотеки або проєкту.',
    'Choose LOCAL ONLY, APPROVED REMOTE or HYBRID.': 'Виберіть режим ЛИШЕ ЛОКАЛЬНО, ПОГОДЖЕНІ ЗОВНІШНІ ЗАПИТИ або ГІБРИДНИЙ.',
    'Choose an exact saved provider account.': 'Виберіть точне збережене підключення постачальника.',
    'Choose a saved provider account.': 'Виберіть збережене підключення постачальника.',
    'A saved provider choice changed or was removed. Select the account again.': 'Збережене підключення змінено або видалено. Виберіть його знову.',
    'Choose distinct saved accounts for this project.': 'Виберіть різні збережені підключення для цього проєкту.',
    'Choose one default account for each supported task.': 'Виберіть одне типове підключення для кожного підтримуваного завдання.',
    'Unsupported provider preferences.': 'Непідтримуваний формат налаштувань підключень.',
    'Unsupported saved provider choice.': 'Непідтримуваний формат збереженого вибору підключення.',
    'Review one exact account for this provider task.': 'Перегляньте одне точне підключення для цього завдання.',
    'Reopen the provider task preferences.': 'Знову відкрийте налаштування завдання постачальника.',
    'Provider preferences changed after review. Review the task again.': 'Налаштування підключень змінилися після перегляду. Перегляньте завдання знову.',
    'This account is outside the reviewed provider task.': 'Це підключення не входить до переглянутого завдання.',
    'LOCAL ONLY blocks remote accounts. Explicitly review a task mode override.': 'Режим ЛИШЕ ЛОКАЛЬНО блокує зовнішні підключення. Явно перегляньте інший режим цього завдання.',
    'Provider preferences belong to another library or have an unsupported format.': 'Налаштування підключень належать іншій бібліотеці або мають непідтримуваний формат.',
    'Choose reviewed provider preferences.': 'Виберіть переглянуті налаштування підключень.',
    'Provider preferences changed. Reopen them before saving.': 'Налаштування підключень змінилися. Відкрийте їх знову перед збереженням.',
    'The chosen default account does not support this task.': 'Вибране типове підключення не підтримує це завдання.',
    'Too many saved provider preference scopes.': 'Збережено забагато областей налаштувань підключень.',
    'Provider preferences exceed their size limit.': 'Налаштування підключень перевищують допустимий розмір.',
    'No default account is saved for this task. Choose an account explicitly.': 'Для цього завдання не збережено типового підключення. Виберіть підключення явно.',
    'The chosen account does not support this task.': 'Вибране підключення не підтримує це завдання.',
    'The default account is not allowed for this project. Review its account list.': 'Типове підключення не дозволене для цього проєкту. Перегляньте перелік підключень.',
    'This reviewed provider job already exists. Review its operation before retrying.': 'Це переглянуте завдання вже існує. Перевірте його операцію перед повторною спробою.',
    'Task review was published but not synchronized. No request was sent.': 'Перегляд завдання записано, але не синхронізовано. Запит не надсилався.',
    'Review the provider task policy before running it.': 'Перегляньте режим завдання постачальника перед запуском.',
    'The selected library changed. Reopen connections before reviewing a task.': 'Вибрана бібліотека змінилася. Знову відкрийте підключення перед переглядом завдання.',
    'Choose a supported task from the selected account.': 'Виберіть підтримуване завдання вибраного підключення.',
    'Review restored choices (&W)': 'Переглянути відновлені налаштування (&W)',
    'Review restored connection choices': 'Перегляд відновлених налаштувань підключень',
    'Restored connection choices came from {source} and contain {count} scopes. Reconnect accounts first, then review each scope and select current accounts. Previous request permissions, credentials and budgets are not restored. Continue?': 'Налаштування підключень відновлено з {source}; кількість областей: {count}. Спочатку підключіть облікові записи заново, потім перегляньте кожну область і виберіть поточні підключення. Попередні дозволи на запити, облікові дані та бюджети не відновлюються. Продовжити?',
    'Review mode for {scope}; saved mode: {mode}': 'Перегляньте режим для {scope}; збережений режим: {mode}',
    'Scope: {scope}. Previously allowed account IDs: {accounts}. Select current accounts available to defaults. None are selected automatically. Every request still needs separate data and cost approval.': 'Область: {scope}. Ідентифікатори раніше дозволених підключень: {accounts}. Виберіть поточні підключення, доступні для типових завдань. Автоматичного вибору немає. Кожний запит усе одно потребує окремої згоди на дані й вартість.',
    'Review {task} default for {scope}; saved account: {account}': 'Перегляньте типове підключення для {task} в області {scope}; збережене підключення: {account}',
    'Keep restored choices unchanged': 'Залишити відновлені налаштування без змін',
    'Clear this task default': 'Прибрати типове підключення цього завдання',
    '{task}: {account}': '{task}: {account}',
    '{task}: no default': '{task}: типового підключення немає',
    'none': 'немає',
    'Scope: {scope}\nMode: {mode}\nAllowed accounts: {accounts}\nDefaults: {defaults}': 'Область: {scope}\nРежим: {mode}\nДозволені підключення: {accounts}\nТипові підключення: {defaults}',
    'Apply only these reviewed choices to the current library?\n\n{choices}\n\nThis does not approve any request, restore any credential or budget, or enable automatic fallback. Original retained choices change only if you choose Yes.': 'Застосувати лише ці переглянуті налаштування до поточної бібліотеки?\n\n{choices}\n\nЦе не погоджує жодного запиту, не відновлює облікових даних або бюджету й не вмикає автоматичного резервного виклику. Збережені початкові налаштування зміняться лише після вибору «Так».',
    'Apply reviewed connection choices': 'Застосувати переглянуті налаштування підключень',
    'Restored connection choices were left unchanged.': 'Відновлені налаштування підключень залишено без змін.',
    'Reviewed connection choices saved. Every task still needs separate approval.': 'Переглянуті налаштування підключень збережено. Кожне завдання все одно потребує окремої згоди.',
    'Provider preferences are empty or exceed their size limit.': 'Налаштування підключень порожні або перевищують допустимий розмір.',
    'Unsupported portable provider preferences.': 'Непідтримуваний формат переносних налаштувань підключень.',
    'The provider preference origin must be an absolute library path.': 'Джерело налаштувань підключень має бути абсолютним шляхом до бібліотеки.',
    'The provider preference origin is not valid Unicode.': 'Шлях джерела налаштувань підключень містить некоректні символи Unicode.',
    'The restored library changed during preference review.': 'Відновлена бібліотека змінилася під час перегляду налаштувань.',
    'These preferences already belong to this library; use the normal settings editor.': 'Ці налаштування вже належать поточній бібліотеці; скористайтеся звичайним редактором налаштувань.',
    'Review the restored provider choices before applying them.': 'Перегляньте відновлені налаштування підключень перед застосуванням.',
    'Choose typed provider preferences for every restored scope.': 'Виберіть перевірені налаштування підключень для кожної відновленої області.',
    'Review each restored preference scope exactly once.': 'Перегляньте кожну відновлену область налаштувань рівно один раз.',
    'Restored provider preferences changed; review them again.': 'Відновлені налаштування підключень змінилися; перегляньте їх знову.',
    'The selected current account does not support this task.': 'Вибране поточне підключення не підтримує це завдання.',
    'Preferences were published, but directory synchronization failed. Review them before use.': 'Налаштування записано, але синхронізація каталогу не вдалася. Перегляньте їх перед використанням.',
    'Provider preferences are invalid. No default account or remote mode was enabled.': 'Налаштування підключень некоректні. Типове підключення та режим зовнішніх запитів не ввімкнено.',
    'Provider preferences changed. Review the task again.': 'Налаштування підключень змінилися. Перегляньте завдання знову.',
    'Restored provider choices are inactive. Use Review restored choices before saving settings.': 'Відновлені налаштування підключень неактивні. Перед збереженням скористайтеся дією «Переглянути відновлені налаштування».',
    'Review the current physical library for this provider task.': 'Перегляньте поточну бібліотеку для цього завдання постачальника.',
    'The current library identity is invalid. Review its settings.': 'Не вдалося підтвердити ідентичність поточної бібліотеки. Перегляньте її налаштування.',
    'The library identity could not be synchronized. Review the settings again.': 'Не вдалося синхронізувати ідентифікатор бібліотеки. Перегляньте налаштування знову.',
    'The selected library changed before review completed.': 'Вибрана бібліотека змінилася до завершення перегляду.',
    'The selected library changed before settings were saved.': 'Вибрана бібліотека змінилася до збереження налаштувань.',
    'The selected library changed during preference review.': 'Вибрана бібліотека змінилася під час перегляду налаштувань.',
}
