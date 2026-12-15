"""Ukrainian captions for the optional selected-image adapter and its review."""

UK = {
    'ocr': 'Розпізнавання тексту зображення',
    'OpenAI-compatible image text extraction (reviewed PNG/JPEG upload)':
        'Розпізнавання тексту зображення через сумісний API OpenAI (погоджене надсилання PNG/JPEG)',
    'Use a dedicated compatible text-reasoning, transcription or image-text profile.':
        'Використайте окремий сумісний профіль для текстової моделі, транскрибування або розпізнавання тексту зображень.',
    'Choose a supported ordinary filename and matching media type.':
        'Виберіть звичайне ім’я файлу з підтримуваним розширенням і відповідним типом даних.',
    'Select a dedicated image-text profile for the compatible provider.':
        'Виберіть окремий профіль сумісного постачальника для розпізнавання тексту зображень.',
    'Choose one PNG/JPEG image within 8 MiB and a supported image-detail setting.':
        'Виберіть одне зображення PNG/JPEG розміром до 8 МіБ і підтримуваний рівень деталізації.',
    'The installed image-validation component is unavailable.':
        'Установлений компонент перевірки зображень недоступний.',
    'Choose a valid single PNG/JPEG image, at most 16 million pixels and 8192 pixels per side.':
        'Виберіть коректне однокадрове зображення PNG/JPEG: до 16 мільйонів пікселів і до 8192 пікселів на кожному боці.',
    'Choose one unchanged ordinary local PNG or JPEG file, at most 8 MiB.':
        'Виберіть один незмінений звичайний локальний файл PNG або JPEG розміром до 8 МіБ.',
    'Use the typed image-text request.':
        'Використайте спеціальний запит розпізнавання тексту зображення.',
    'The selected image exceeds the encoded request budget.':
        'Вибране зображення перевищує дозволений розмір закодованого запиту.',
    'Unsupported or incomplete image-text response; no text was accepted.':
        'Відповідь розпізнавання зображення непідтримувана або неповна; текст не прийнято.',
    'Invalid bounded image-text transport request.':
        'Некоректний запит надсилання зображення або перевищено його допустимий розмір.',
    'The typed image-text adapter is not registered.':
        'Адаптер розпізнавання тексту зображень не зареєстровано.',
    'I am allowed to process this image and send its complete bytes, including embedded metadata, to the selected provider. Continue to select one image?':
        'Я маю право обробити це зображення та надіслати всі його дані, зокрема вбудовані метадані, вибраному постачальнику. Перейти до вибору одного зображення?',
    'Permission for selected image': 'Дозвіл на використання вибраного зображення',
    'Select one permitted PNG or JPEG image': 'Виберіть одне дозволене зображення PNG або JPEG',
    'PNG and JPEG images (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg':
        'Зображення PNG і JPEG (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg',
    'Image detail': 'Деталізація зображення',
    'Use auto, low, high or original. The selected model may not support every value.':
        'Введіть auto, low, high або original. Вибрана модель може підтримувати не всі значення.',
    'Text files (*.txt)|*.txt': 'Текстові файли (*.txt)|*.txt',
    'Save the image text as a new UTF-8 TXT file.':
        'Збережіть текст зображення в новому файлі TXT у кодуванні UTF-8.',
    'Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\nTask: image text extraction\nTask network mode: {mode}\nSelected image: {source}\nFormat: {format}\nSize: {size} bytes\nImage SHA256: {sha256}\nImage detail: {detail}\nEstimated cost approved: USD {value}.\nOutput: {output}\nOnly this immutable image snapshot, including embedded metadata, will be sent. The local pathname is not a request field. The provider may retain the image according to its terms. One request only; no automatic retry or fallback. Recognized text is an unverified derivative and must be checked against the image. Send this exact task now?':
        'Постачальник: {name}\nАдреса: {endpoint}\nМодель: {model}\nЗавдання: розпізнавання тексту зображення\nМережевий режим завдання: {mode}\nВибране зображення: {source}\nФормат: {format}\nРозмір: {size} байтів\nSHA256 зображення: {sha256}\nДеталізація зображення: {detail}\nПогоджена оцінка вартості: {value} USD.\nРезультат: {output}\nБуде надіслано лише цю незмінну копію зображення, зокрема вбудовані метадані. Локальний шлях не є полем запиту. Постачальник може зберігати зображення відповідно до своїх умов. Лише один запит; без автоматичного повтору або зміни постачальника. Розпізнаний текст є неперевіреним похідним матеріалом; його потрібно звірити із зображенням. Надіслати саме це завдання зараз?',
    'The provider completed the request without recognizing visible text.':
        'Постачальник завершив запит, не розпізнавши видимого тексту.',
    'Unverified image text preview (up to 4000 characters):\n{text}':
        'Попередній перегляд неперевіреного тексту зображення (до 4000 символів):\n{text}',
    'The image-text task failed. No automatic retry was made. Check the destination, selected profile and saved operation before running another request.':
        'Не вдалося виконати розпізнавання тексту зображення. Автоматичного повтору не було. Перед новим запитом перевірте місце збереження, вибраний профіль і записану операцію.',
}
