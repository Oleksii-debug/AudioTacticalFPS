# Первинний збій повного набору Studio на G70

1. Точна перевірка.

   PR head `70fb26ae2cac8bca0a3583f19dc70c360cf1db37`, run `47538139029`, attempt `1`, Windows job `145730101358`. Крок повного набору завершився FAIL 2026-12-05 о 17:22:14 UTC. Це не загальний ліміт 180 хвилин.

2. Первинні результати.

   Артефакт `15944456150` має 379251 байт, SHA256 `aa008e45cf9ef8ace8a21348ee338e8b5bcc5d5b1d7b1af50f5ee13fca8c9659`. Усі 35 ZIP members перевірені за CRC і SHA256. JUnit містить 28949 testcase elements, 4 FAIL, 211 SKIP, 0 ERROR; suite tests=28983 містить додатковий subtest accounting. Останній CASE_END має номер 28949, час набору 4748.029 секунди. Collection preflight не виявив завеликих ID.

3. Конкретні збої.

   `test_res06_artifact_receipts`: 70 PASS / 1 FAIL / 0 SKIP. Це старий G-випадок overwrite-restored-mtime; окреме виправлення в db37 не переносить PASS на цей запуск.

   `test_res03_retained_asset_review`: 9 PASS / 2 FAIL / 0 SKIP. Не відхилено зміну попереднього входу під час хешування наступного та зміну виходу під час перевірки входів. Цей повний модуль присутній в обох звичайних owner маршрутах.

   `test_res04_stage_output_set`: 61 PASS / 1 FAIL / 0 SKIP. Не відхилено first_guard / overwrite / complete.json. Цей модуль відсутній у тодішньому owner receiving inventory319.

4. Межа висновку.

   Аудіотести, production.py, jobs.py та native_file_metadata.py незмінні між G і db37. Три додаткові аудіозбої тому не покриті виправленням assistant service. XML доводить відсутність очікуваного RuntimeError; точна внутрішня причина Windows потребує окремої нативної перевірки. Новий owner утримано до розбору. Тут немає нового коду продукту, запуску, зміни селекторів або послаблення перевірок.

5. Вміст доказу.

   Архів містить оригінальні API run/jobs/artifact, оригінальний ZIP, повні членові хеші, точні XML traces, незмінні вихідні файли та класифікацію маршрутів. Єдина спроба отримати загальний job log повернула Transport closed; оригінальна помилка збережена. Первинний JUnit є доступним доказом конкретних збоїв.
