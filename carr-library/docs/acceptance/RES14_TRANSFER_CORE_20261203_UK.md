# Передача ядра та окрема локальна підготовка Windows

Статус: **IN_PROGRESS; нове приймання NOT_RUN**.

База: `1cf244b32cb4f5bf60a3c1331198b47ccecd885d`.
Публікація цієї зміни не є прийманням установленого чи фінального продукту.

## Причина

Чинний приватний OCR-збирач додає Microsoft native supplement, тоді як
канонічний create_delivery відмовляє в передачі такого пакета. Старий
successful installed receipt не надає права передати його runtime.
Цю відмову збережено. FFmpeg gate також не змінено.

Новий профіль створює ядро без native-runtime і без FFmpeg. На комп'ютері
отримувача окремий явний Install.cmd готує точний runtime та нову
локальну копію. Штатне встановлення і Windows-приймання виконуються на цій
новій копії. Передане ядро й установлена копія мають різні маніфести.

## Реалізація

- assemble --transfer-core зберігає чинні 55 залежностей та OCR, але не
  завантажує і не додає supplemental native runtime.
- bind-core приймає точний Windows receipt для локально доповненої копії,
  перевіряє всі сім чинних умов, обидва інвентарі, штатний installation marker
  і наявний native verifier.
- Відмінність інвентарів допускає тільки дев'ять файлів точного native
  supplement. Початкові файли ядра, source identity та інші прапорці зберігаються.
- Контрольні суми DLL, оригінальних ліцензій і source lock беруться з чинних
  перевірених джерел. Прапорець у квитанції не може дозволити інший payload.
- deliver-core передає тільки ядро. Windows receipt, маніфест ядра,
  маніфест установленої копії та їхній зв'язок зберігаються окремо.
- create_delivery змінює тільки інструкцію першого запуску, якщо запечатаний
  інвентар містить Install.cmd та всі сім файлів native-setup. Обидві runtime transfer перевірки
  залишаються незмінними.

## Узгоджений маршрут установлення

Ця композиція використовує наявний owner-local native setup з точної ревізії
3ede9ed6ef498b422adb232a1febccf300947b28, доповнений сумісністю з уже
встановленим ядром. Install.cmd перевіряє запечатаний комплект, показує план,
отримує явне підтвердження двох закріплених входів і викликає чинний offline
installer у новій локальній папці. Початковий комплект не переписується.
ResearchLibrary.cmd і CheckInstallation.cmd знаходять установлену копію за
квитанцією, прив'язаною до точного початкового маніфесту.

Пакувальна перевірка вимагає Install.cmd та всі сім файлів tools/native-setup.
Той самий повний набір визначає інструкцію першого запуску. Неповний маршрут
відхиляється до передачі. Windows-кваліфікація має виконати саме запечатаний
Install.cmd, зберегти обидва маніфести й звірити всі файли обох ZIP.

Ревізія складання базується на 8b1a39fb693148aad0b8c211674a3c26559f8b9e,
зберігає виправлення f438b4cf279bf51559f62277db8a34255e5c9d15 і приймає
transfer-core з 8d73da51e859c8a426d928ff2495f9e4f8b1e5db. Результати попередніх
ревізій не переносяться на новий встановлений комплект.

## Команди кваліфікації

Це команди розробника/CI. Користувач запускає Install.cmd клавішею Enter.

1. python -B packaging/res10_private_package.py assemble --work <new-work> --source-commit <exact-SHA> --transfer-core
2. Запустити на Windows owner-local setup для <new-work>/bundle, отримати
   <local-bundle>, виконати штатне Install.cmd та чинні desktop/OCR/contracts
   перевірки. qualification.json має описувати маніфест <local-bundle>.
3. python -B packaging/res10_private_package.py bind-core --core <new-work>/bundle --installed-bundle <local-bundle> --qualification <qualification.json> --source-commit <exact-SHA> --output <new-core-evidence>
4. Відтворити ядро з того самого first-party wheel через assemble --transfer-core --wheel <exact-Windows-wheel>.
5. python -B packaging/res10_private_package.py deliver-core --bundle <reconstructed-core> --evidence <new-core-evidence> --source-commit <exact-SHA> --output <new-delivery>

Для запуску пакувальних команд із source checkout потрібен чинний PYTHONPATH=src.
Після цього треба незалежно звірити кожен файл обох ZIP з core manifest.
Supplemental native DLLs і локально доповнена копія не входять у ZIP поставки;
перевірений OCR з відповідними вихідними кодами залишається в оголошеному профілі.

## Виконані й невиконані перевірки

До зміни на точній базі 1cf244b:
tests/packaging/test_res10_private_package.py — **20 PASS / 2 FAIL**,
Python 3.12.16, pytest 9.0.2. Обидва FAIL — історичні позитивні очікування
передачі native runtime, яку тепер правильно відхиляє production gate.
Їх оновлено на явне очікування відмови; позитивна перевірка перенесена
на справжню native-free ZIP-передачу.

Попередній локальний варіант трьох production-файлів пройшов py_compile.
Після цього executor став unavailable. Нові тести не завершили запуск;
підсумкові API-відновлені файли ще не виконувалися. Статичне виправлення
тестових bindings і суворої типізації receipt зроблено після цього.

Потрібні перевірки на точному опублікованому SHA:

- tests/packaging/test_res10_core_delivery.py — NOT_RUN.
- tests/packaging/test_res10_private_package.py після зміни — NOT_RUN.
- Чинні create_delivery/native preparation/Windows bundle модулі — NOT_RUN
  на новій композиції.
- Реальна core assembly → local native setup → offline installation →
  сім Windows gates → bind-core → deliver-core → ZIP readback — NOT_RUN.

Не прийняті цим обсягом: NVDA, підписаний випуск, аудіо/моделі,
усі функції платформи та повна фінальна поставка.
