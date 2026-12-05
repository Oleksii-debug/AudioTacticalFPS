# Вибір належного аудіовиходу NVDA — DONE для реалізації та переносних перевірок

Виправлено реальний збій Windows run [47508319362](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47508319362) на `de26a2ffda0dd7a94988d0e3a4c2e7d6135002cf`: підписаний VB-CABLE Pack46 надає два активні render endpoint одного належного адаптера. Попередній вибір вимагав рівно один endpoint адаптера й зупиняв підготовку до запуску NVDA. Оригінальний повний журнал збережено в архіві.

Тепер підготовка явно запитує Speakers через нативний `PKEY_AudioEndpoint_FormFactor` (`VT_UI4`, значення 1). Залишено точне зіставлення повного instance ID адаптера, непрозорого endpoint ID і повної топології до та після захоплення. Без явного селектора попередня відмова за неоднозначності залишається чинною. Два придатні Speakers, повторні endpoint ID, неправильний тип властивості, зміна топології та помилки очищення не дають прийняти результат. Глобальний вихід не перемикається.

Власна документація виробника описує Speakers і Line Out як різні виходи того самого драйвера; обидва мають stereo 48 kHz за замовчуванням. Тому формат або порядок переліку не використовуються як ідентифікатор. Джерела: [VB-CABLE Reference Manual, сторінка 6](https://vb-audio.com/Cable/VBCABLE_ReferenceManual.pdf), [Microsoft FormFactor](https://learn.microsoft.com/en-us/windows/win32/coreaudio/pkey-audioendpoint-formfactor), [Windows SDK mmdeviceapi.h](https://github.com/microsoft/win32metadata/blob/main/generation/WinSDK/RecompiledIdlHeaders/um/mmdeviceapi.h).

Усі 35 початкових методів двох змінених модулів збережено; додано 19 регресій. Обидва повні модулі: 54 PASS, 0 FAIL, 0 SKIP. Повний незмінений перелік восьми модулів source-origin / receipt / cleanup / portable NVDA: 170 PASS, 0 FAIL, 0 SKIP. Контроль кількості у Windows workflow оновлено з 151 до фактично виміряних 170.

Це не результат виконання NVDA на новому коді: змінений Windows runtime залишається `NOT_RUN` до завершення нового точного запуску. Оригінальний запуск уже виконав нативні reader/research та перевірку підписаного драйвера, але actual NVDA був пропущений після помилки підготовки. Параметри підпису, походження Python, володіння процесами, профілем, драйвером і захопленням не послаблено.

`qualification.json` містить SHA-256 усіх змінених кодових файлів і первинних журналів. `raw-evidence.zip` містить початкову помилку Windows і повні нові журнали без підміни native-результату переносними тестами.
