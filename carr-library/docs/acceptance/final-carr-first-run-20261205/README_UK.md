# Первинний повний CARR-запуск точного C

Запуск `47513709864`, attempt 1, на `86f04a1eef91e73a1db2989d3e2fed4477734f0c` завершився **FAILURE**. Усі три jobs мали саме цей producer/tree; первинні API-відповіді, артефакти та журнали збережено без змін.

**DONE — власна межа клавіатурного Windows job `145654480102`.** Усі 10 повних модулів дали 320 PASS, без FAIL/SKIP. Усі 14 actual native control-звітів мають PASS, зокрема справжній Save All, клавіатурні маршрути, відновлення чернеток та transcription controls. Це не ручне NVDA-приймання й не приймання якості моделей.

**FAILURE — однаковий дефект AST-фабрики на двох ОС.** Linux job `145654479783` і Windows integrated job `145654479954` відхилили ті самі три сценарії `tests/ui/test_translation_structure.py`: worker не стартував через відсутню справжню лексичну функцію `scope_current` у тестовій фабриці. Production guard залишався цілим. [Однорядкове виправлення й первинний Linux-оригінал](../final-translation-harness-20261205/README_UK.md) зберігають усі дев’ять сценаріїв; повний виправлений модуль дав 9 PASS.

Windows-прогін завершився на source-кроці 11. Повний installed bulk, стандартне install/repair/uninstall та наступні integrated/native межі тут **NOT_RUN**; вони потребують фактичного наступного прогону. Зміна selected test-файлу потребує нового Windows collection й точного наступного control child. Попередні успішні scoped результати залишені зі своєю початковою ревізією, не перейменовані на майбутній producer.

`manifest.json` містить окремі повні source-модулі й їхні первинні підсумки без підсумовування перекривних наборів. `original-evidence.tar.xz` містить оригінальний Windows та keyboard ZIP, обидва повні job logs, кінцевий run/jobs/artifact metadata та похідний keyboard receipt; усі члени звірені байт у байт.
