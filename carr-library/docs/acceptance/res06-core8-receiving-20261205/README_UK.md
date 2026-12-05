# DONE — приймання RES-06/core8, PR #2497

Кандидат вихідного коду: `5a0bed295d974e22881183c7a3d09a2ee057e2df`, tree `a05adc6dd67e6c1b917b36b39aebdc90ed6f3275`; батько `df7591b4bd3b3b554fc59b6c91542fbac2031f88`. Ця proof branch зберігає оригінальний тестовий baseline і докази; вона не є production receiving і не потребує окремого документаційного PR.

## DONE — незалежний перегляд точного коду

Вісім runtime-файлів і сім тестових файлів прочитані безпосередньо з GitHub. Зворотне застосування точних прийнятих donor hunks відновлює кожен оригінальний runtime-файл byte-for-byte, включно з AudioDraftSelection, content/checkpoint authority, Hy та CPU поведінкою. Чотири нові тести тотожні донору; три існуючі файли містять лише прийняті зміни й зберігають новіший owner relocation case. Деталі — independent-source-review.json. Його NOT_RUN позначає окремий статичний етап перед наведеним нижче виконанням.

## DONE — справжній baseline

Тестовий коміт `518e16e5ae10376cde9e4c8bcaf5be7c203d9f85`, tree `784d04e98d531b4189bc39b494ae891f84e51ef0`: сім точних тестових postimages кандидата поверх незміненого runtime батьківської фінальної гілки. Виконано сім повних модулів: **119 FAIL / 103 PASS / 0 ERROR / 0 SKIP**, 222 унікальні випадки, pytest exit1, чистий Git. Оригінальні stdout, JUnit та execution JSON збережені без зміни байтів.

## DONE — виправлений кандидат

На точному `5a0bed29` виконано ті самі сім повних модулів через незмінений строгий `scripts/ci_check.py`: шість офлайн-модулів **169 PASS**, а існуючий дозволений `tests/security/test_update_https.py` окремо через `--allow-loopback` — **53 PASS**. Разом **222 унікальні PASS / 0 FAIL / 0 SKIP**, обидва процеси exit0, жодних deselect/xfail, чистий Git до та після. Перевірено всі15 точних source/test postimages.

| Повний модуль | PASS |
|---|---:|
| assistant/test_res06_strict_plan_clarification_receiver.py | 30 |
| assistant/test_res06_review_display_controls.py | 46 |
| assistant/test_res06_voice_availability.py | 12 |
| assistant/test_res06_voice_review_metadata.py | 18 |
| audio/test_res01_portable_receipt.py | 53 |
| e2e/test_streamed_import_cli.py | 10 |
| security/test_update_https.py | 53 |

Команди та точні head/tree/blob identities містяться в execution JSON. Незмінені оригінали candidate stdout і summary збережені; ci_check сам перевіряє та прибирає свої тимчасові JUnit, тому окремі candidate JUnit тут не заявлено. SHA-256 і byte counts усіх первинних файлів — original-files-manifest.json.

## Межі

Linux Python3.12.16; встановлені лише зафіксовані залежності проекту та trusted-client, pytest9.0.2. Пакет застосунку відсутній; build, встановлення застосунку, нові workflow та producer не запускались. Windows/native/installed/NVDA для цього кандидата — **NOT_RUN**. Завершена саме перевірка та готовність цього скінченного source receiving, а не installed або повна продуктова приймальність. Склад існуючих owner gates не змінено цим PR.
