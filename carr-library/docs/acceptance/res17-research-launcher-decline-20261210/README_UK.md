# DONE — source-перевірки відмови двох research CMD

Дата: 2026-12-10. Вузький компонент D17; receiver-основа `a6df5ec9b2da37f80d7df8a820fc6be94f101ca6`.

## Що завершено

Існуючий `windows_installer_launchers_smoke.py` отримав явний параметр `--local-research-helpers`.
Він додає дві перевірки справжніх установлених `SetupLocalResearchModel.cmd` і
`StartLocalResearchModel.cmd`: вибір зовнішнього шляху, відповідь `NO`, успішне
завершення після належного запиту згоди та незмінність вибраного дерева,
запечатаних допоміжних файлів і installation marker.

Start отримує навмисно невалідний синтетичний manifest: відмова не повинна його
декодувати, перевіряти або запускати. Обидві команди проходять через існуючий
owned-process runner з read-only stdin, обмеженим виводом і завершенням усієї
власної родини процесів. Новий код не завантажує та не запускає модель.

Звичайний виклик зберігає початкові **14** перевірок. З новим параметром виконуються
ті самі 14 та дві додаткові: **16**, `local_research_helpers=DECLINE_CHECKED`.
Без параметра поле має `NOT_RUN`. Старі optional gates, `model_inference=NOT_RUN`
та `nvda=NOT_RUN` збережені.

## Фактична перевірка джерела

- Три повні smoke/stream/routing модулі: **12 PASS, 0 FAIL, 8 Windows-only SKIP**.
  Чотири skips належать незміненим оригінальним CMD сценаріям, чотири — новим research CMD,
  кожен із LF/CRLF stdin. Linux не видається за native Windows.
- Сім окремих чинних controller/consent випадків: **7 PASS**, 40 інших випадків модуля
  свідомо не запускалися повторно.
- Нові source-тести проходять реальні запити controller з `NO`, захищають межі
  download/start, відхиляють неправильний exit, відсутній prompt, продовження після
  згоди та зміну fixture/helper/marker. Перевірка CLI виконує справжню `exercise`
  з ізольованою native-межою, зберігаючи всі 14 початкових викликів.
- Матриця справжніх Windows CMD/JobProcess тестів розширена двома research wrappers:
  перевіряє точний isolated helper, LF/CRLF, exit propagation, read-only stdin і
  owned-family cleanup. Її native виконання тут **NOT_RUN**.
- Усі 18 імпортованих product-файлів звірені з frozen receiver; актуальний
  `audio/jobs.py` отриманий окремо та перевірений за Git blob перед фінальним прогоном.
  Нові research source/notice/controller blobs також перевірені за Git SHA.
- Точні команди, SHA256/Git blobs і JUnit: [source-receipt.json](source-receipt.json),
  [source-smoke.xml](source-smoke.xml), [source-controller.xml](source-controller.xml).

## Включення у спільний Windows-комплект

```powershell
& $installed -I -B -X utf8 scripts/windows_installer_launchers_smoke.py --bundle $bundle --local-research-helpers
```

Запускати вже встановленим interpreter пакета. Власник спільного candidate workflow
додає цей параметр до native та qualified-owner запусків. Поточні owner-local і
bootstrap читачі використовують успішний exit; exact-14 assertion у перевірених
packaging/scripts/readers не знайдено. Жодний workflow у цьому donor не змінений.

**Межі:** установлені research CMD ще мають пройти спільний native package gate.
Немає приймання model inference, незалежної якості, ручної NVDA, підписаного
релізу або всіх початкових планів. Агреговані D17-B/D17-C не підвищені.
