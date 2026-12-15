# RES-07: відновлені перевірки експорту субтитрів і Stop

## Прийнятий обсяг

DONE — scoped Linux source-перевірка на `810f2fadbe18ce1d5133258f14ffd2b47217a45e`. База: `a0d170d0dcdf2136c7d98b94f7b38f9a5ed39a92`. Це перенесення вже наявного коду з handoff `bbfd5c2c889d81347121333b834bb786b64bbda4`, зі збереженням перевірки `expected_completion_sha256` поточного receiver. Усі три зміни належать одному наявному маршруту редагування субтитрів.

До виправлення звичайний exporter опублікував видимий сегмент `250 → 250 мс` у SRT та WebVTT. Початкові прийняті ASR-дані залишають нульові інтервали; експорт видимого тексту потребує явної корекції часу. Тепер непридатний SRT/VTT відхиляється до створення staging-каталогу, а TXT/JSON і вихідні дані зберігаються. Stop перевіряється під час читання блоками 64 КіБ, сканування глибини JSON, перед і після JSON-парсера. Сам `json.loads` не переривається посеред власного виклику.

## Виконані перевірки

- До production-зміни: точні два test-файли handoff, **14 FAIL / 83 PASS / 0 SKIP**, exit 1. Первинні FAIL збережені.
- Після зміни: чотири повні модулі — subtitle core, subtitle safety, subtitle editor та reviewed-transcript consistency, **140 PASS / 0 FAIL / 0 SKIP**, exit 0.
- Обидва змінені test-файли побайтово відповідають handoff. Усі сторонні функції/класи receiver збережені за AST. `from_verified` зберігає чинні параметри, locks, перевірку completion SHA та змінив лише передавання cancellation до decoder.
- `git diff --check`: PASS.

Тести працювали на Linux, CPython 3.12.16 / pytest 9.0.2 з реальними тимчасовими файлами й синтетичним worker protocol. Вони не виконують реальний Whisper або нове розпізнавання мовлення.

Команда після виправлення з `carr-library/`:

```text
python -m pytest -q tests/test_transcription_subtitles.py tests/test_transcription_subtitle_safety.py tests/ui/test_transcription_subtitle_editor.py tests/test_res07_transcript_consistency.py --junitxml=repaired.xml
```

`acceptance.json` містить точні Git/blob/SHA256, перелік усіх невдалих baseline cases та незмінені первинні журнали/JUnit. Нових release CEU або повного Плану 5 цим записом не закрито: Windows саме цієї композиції, реальний ASR, якість мовлення, фізичний оператор та фінальна збірка/інсталяція мають окремі вимоги.

## Доприймання звичайного інтерфейсу

Root review виявив, що початковий перенесений core ще не включав наявну в handoff українську/англійську відмову до вибору папки. На початковій UI-композиції обидва оригінальні locale cases дали **2 FAIL**; файли `ui-before.*` зберігають цю подію окремо від початкових 14 FAIL.

На `0593a9f3a3119b79aab3aa1317f655b6a1e48381` відновлено точні два handoff blobs: subtitle editor і його тести. Звичайний експорт усіх форматів тепер повідомляє ідентифікатор сегмента й необхідність виправити час українською або англійською до відкриття picker. Повтор тих самих чотирьох повних модулів, із двома відновленими locale cases, завершився **142 PASS / 0 FAIL / 0 SKIP**. Це повтор і доповнення попереднього набору 140, не 282 незалежні перевірки. Попередні журнали та `acceptance.json` не змінено. Точні source/evidence SHA — в `ui-integration.json`; реальний wx/NVDA та фізичний оператор не заявляються.
