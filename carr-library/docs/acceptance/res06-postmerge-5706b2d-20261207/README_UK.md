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
