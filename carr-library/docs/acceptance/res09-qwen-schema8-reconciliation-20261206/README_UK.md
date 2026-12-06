# RES-09 — узгодження історичного Qwen /7 і нового /8

База handoff: `e790b57029b2b2f6f97db1a63d2f6e80cf954615`. Канонічна гілка звірена на `c03bda07538abcb40fefd5f7d52c33bffacfab98`.
У каноні Qwen /7 означає identifier-only, /8 — URL-aware; у handoff /7 означало URL-aware. Протокол і функції сегментації до _unique збігаються. Це колізія двох Qwen writer-ів, а не колізія Hy/Qwen, яку канон уже розрізняє за моделлю.

Кандидат: новий handoff writer використовує /8; /5 і /6 залишаються незмінними. Для /7 вибір ґрунтується на точній послідовності схвалених request fingerprints, бюджеті/allocations і SHA-256 прийнятих фрагментів; жодного переписування checkpoint або повторного дозволу. Розходження без однозначного підтвердження відхиляється. Resume, renderer і структурований export використовують один вибір.

Команда: `cd carr-library && python -m pytest -q tests/loopback/test_translation_qwen_adapter.py tests/loopback/test_res12_qwen_versioned_backup.py`.

Тести розширені на обидва напрями і чотири історії (/6, /7 identifier, /7 URL, /8), включно з pause/reopen/export, нульовим бюджетом та відмовою після мутації approval/allocations. CI та повний локальний прогін NOT_RUN на момент публікації. Канонічна гілка не змінена; перенесення resolver до її наявного job_splitter потребує окремої перевірки Hy /6,/7 і Qwen /5,/6,/7,/8. Це кандидат, не мовне приймання і не випуск продукту.
