# RES-06 — приймання до інтеграції та повтор після злиття

Дата: 2026-12-07. Інтеграція #3064: `5706b2d995e8155739306af8417bd62ca05d2e40`. Перед інтеграцією актуальний HEAD `2b49a8edb0645c0c8fb0ace73d90c857e2c4dec9` на 20 комітів випереджав перевірену базу `b3b6b7154c8b8c82cecf98c77cb770a66102574d`. Два вхідні blobs збігалися, зміни лише до workflow і test IDs. Після merge прочитані точні результуючі blobs:
- .github/workflows/res06-composed-source.yml: 17f3720705eeee1cd33206d913259c1a8d138b07
- carr-library/tests/assistant/test_res06_selected_script_binding.py: 3514dd71720868b5281cc6149349f5f8e185adf9

## DONE — джерельний кандидат 312a930d71a0cb1fc38ac7af53654c6133d45bd6

- [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47840664565/job/146703140626): 43 модулі, 1059 PASS.
- [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47840664565/job/146703141230): 43 модулі, 1049 PASS, 0 FAIL/SKIP, усі pytest exit=0, artifact 16069563004. Реальний FFmpeg, staged synthetic handoff, ручний/агентний PCM parity, durable review PASS.
- Команди: python -B scripts/ci_check.py --jobs 2; окремо --allow-loopback для числового loopback fixture. Точні списки модулів і команди — в журналах. Не підсумовувати перекривні набори між ОС.

## DONE — окремий реальний кандидат 7bfcd62700282777fd46c2d6fcf34f98d6206977

[Первинний job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47840930654/job/146704067118), artifact 16069881595. 13 модулів / 1035 PASS, 0 FAIL/SKIP, усі exits=0; всі десять реальних фаз PASS: скасування до моделі, точний перегляд Qwen, typed draft + reopen, скасування до синтезу, дві репліки Piper, повторне використання, вибірковий пересинтез, незалежне відновлення, прямий перегляд Qwen, прямий синтез і replay. П'ять фактичних викликів синтезатора. Qwen2.5-7B-Instruct Q4_K_M, llama.cpp b6000, CPU 2 threads, context 4096, temperature 0, seed 42, n-predict 512. Piper uk_UA-ukrainian_tts-medium ONNX SHA256 7920419ac5f6fd8b6450520f24b52ed5a319cb53dd018fbcd71c9e079cbac84f.

## Межі

Після інтеграції зміни інших напрямів, включно з audio/jobs.py, не покриваються попередніми результатами. На момент первинного запису повторна source qualification та real inference ще не завершилися; див. результати нижче. Optional mixed publication, фізична клавіатура, фактичне озвучення NVDA, слухова якість і комерційний допуск окремо NOT_RUN/не прийняті. Фінальні збірка та інсталяція заборонені до загального приймання. Ця гілка не змінює виконуваний код, приватні матеріали не використовуються. Історичні #3055/#3057 не зливати повторно.

## DONE — повторне приймання після інтеграції 5706b2d

Перевірено первинні журнали 2026-12-07, а не переобчислено старі тести. GitHub compare від 5706b2d підтверджує: f545239fdf1abfa7d73d4a7a77492fe1b9d8325c додає лише цей документ; aaa471dcd3bc5d22419cea995e26e8440a6324f2 змінює лише workflow real-Piper, який перевіряє точний parent та дерево продукту.

- [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47852200226/job/146743531464): 43 модулі, 1059 PASS, 0 FAIL/SKIP, усі pytest exit=0, artifact 16075032152.
- [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47852200226/job/146743531719): 43 модулі, 1049 PASS, 0 FAIL/SKIP, усі pytest exit=0, artifact 16075052801.
- [Реальний Linux Qwen/Piper](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47852379069/job/146744167488): 13 модулів, 1035 PASS, 0 FAIL/SKIP, усі pytest exit=0; 10/10 реальних фаз PASS, 5 фактичних синтезів, artifact 16073659547. Модель/параметри як вище; ONNX і runtime pins перевірені до запуску. Скасування до моделі й синтезу, точний перегляд, typed plan, повторне відкриття, дві репліки, кеш, вибірковий пересинтез, незалежне відновлення, direct review та replay пройшли.
- У двох source jobs optional mixed publication був skipped; це окремий NOT_RUN, не пропущений pytest.

## Поточна межа

Свіжий HEAD 005cac12a10121581295e7664aabc9d3f02b3bad містить наступні зміни суміжних компонентів, зокрема UI schedule/templates, media worker і audio/music.py. Не переносити PASS на нього автоматично. Цей окремий кандидат від HEAD активує існуючий source workflow, включно з 508 mixed imports і bounded continuation. До завершення журналів — NOT_RUN/QUEUED. Фізична клавіатура, реальне озвучення NVDA, слухова якість і комерційний допуск залишаються окремими відкритими воротами. Не компілювати та не інсталювати фінальний застосунок.


## DONE — повна двоплатформна кваліфікація 508 матеріалів і виправлення бюджету

Початковий кандидат f70e511d46e4675a394597c3b1ef20b461aff6cb: [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47865408850/job/146790279684) 44 модулі / 1064 PASS (508 матеріалів, 253.41 с); [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47865408850/job/146790279003) 43 модулі / 1049 PASS, окремий mixed suite FAIL — 600s TimeoutExpired під час імпорту, до перевірки пошуку. Реальний кандидат b615d6c6e091fceeeae3dae1317d6ce9f67b5c05: [первинний job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47865560675/job/146790817237), 16 модулів / 1357 PASS, real Qwen/Piper PASS. Не переносити на нові зміни медіа.

Кандидат 21c8f84e671c147d90a5d3044128cc3ba4213c8f (#3101), базове джерело a21b86eb58351d31de870081257d94e65d21d39f. Перевірено первинні журнали і всі JUnit-рядки: 
- [Linux](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47877182166/job/146831906296): 44 модулі / 1064 PASS; mixed 5 PASS, pytest 216.42s, runner 216.89s; artifact 16086440668.
- [Windows](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47877182166/job/146831906936): 44 модулі / 1054 PASS; mixed 5 PASS, pytest 522.50s, runner 523.67s; artifact 16087780250.
- Обидві ОС: 0 FAIL/SKIP у всіх 44 модулях, усі pytest exit=0; усі шість JSON-квитанцій прийняті CI, 504 цільових матеріали (126 TXT/PDF/DOCX/EPUB кожного формату) + 4 іншої бібліотеки. Сценарії: повне вичерпання, розріджені сторінки після reopen, cancel/retry cursor, ізоляція бібліотек та зміни колекції, literal/legacy guards. Окремі 114 registered-profile cases, 59 staged-render cases, 20 durable review cases і manual/agent PCM parity пройшли на кожній ОС. FFmpeg реальний, синтез у цій source-кваліфікації синтетичний.
- Команди: python -B scripts/ci_check.py --jobs 2 <selected suites>; python -B scripts/ci_check.py --allow-loopback tests/assistant/test_res06_durable_review_handoff.py; mixed suite через задокументований wrapper з лімітом Windows 1800/1500s, Linux 600/540s. Не підсумовувати перекривні набори.
- DONE: #3101 squash-merged у resonance/cloud-handoff як 36eb9dc3223475cd795a15f0ea333a364c620c14. Точний workflow blob після merge b8c292ec594f5ecdfd1788a61e4f76e4899f4481 дорівнює кандидату. До merge blob 17f3720705eeee1cd33206d913259c1a8d138b07 збігався з базою. Це виправлення бюджету кваліфікації, не доведена оптимізація швидкості імпорту; новий Windows-прогін вклався навіть у старі 600s.

## Межа на 36eb9dc

Незмінні від b615d6c точні Git blobs: assistant/llm.py 6a8c0c7aed641adc3aa979b627481ec61f440243; assistant/production.py 4a2f8b8d42f24a0df87cf741654a7762766efc54; assistant/service.py cee7f1b7a2b84d360ff45773ecf1591cd882a488; audio/jobs.py f32691c78b13c1c9b45d853ee20b2adb9d56989c; audio/studio_document.py 792a5f7606d44e4550dd84d4be2aa6bacc9bbd4b. Змінені clips.py, media_worker.py, voice_profile_backup.py та reader/ukrainian_stress.py. Це лише точна звірка джерела, не новий інференс. Реальне нативне керування, фізична клавіатура, фактичне озвучення NVDA, слухова якість і комерційний допуск залишаються окремими відкритими воротами. Не компілювати та не інсталювати фінальний застосунок.
