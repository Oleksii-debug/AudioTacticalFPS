# RES-07: чотири діагностичні спостереження

**DONE — source preparation, SYNTHETIC 39 PASS і незалежний review основного
діагностичного коду. Actual native inference — NOT_RUN. Акустичне приймання не
заявлене.**

Кандидат підготовлено на незміненій базі `bcf24e310c96042f811f187e95e07ad8c6271151`.
`source-identities.json` зв'язує п'ять точних файлів; решта production source не
змінена. Фінальний containing commit фіксує ці bytes разом із доказами.

## Один runner, чотири фіксовані cases

Точний push `res07/fourth-speaker-diagnostic-20261204` обирає один job чинного
`res07-native-diarization.yml`. Нові helper/test включені в push.paths. Чинний
product push і всі попередні PR/dispatch матриці збережені. PR для запуску не
потрібен; публікація виконується тільки після окремого review trigger.

| Crop | Baseline | Один новий варіант |
| --- | --- | --- |
| 0–30 с, first-half | streaming/default | streaming, onset 0.5 / offset 0.5 / min_on 0.1 с |
| 30–60 с, baseline | streaming/default | та сама комбінація |

Точні defaults upstream: onset 0.641 / offset 0.561 / min_on 0.511 с. Це **комбінована
зміна**, яка не встановлює окремої причинної ролі кожного параметра. Жодної
мітки мовця, референтного інтервалу чи oracle voice activity рушій не отримує.
Обидві половини вже переглянуті й належать одному запису; це не незалежний
корпус. Публічні runtime/model/PCM pins і всі параметри наведено у
[зафіксованому плані](../../../scripts/qualification/res07/FOURTH_SPEAKER_DIAGNOSTIC.md).

Підготовка завантажує чинні публічні assets один раз. Чотири незалежні перевірені
копії мають окремі outputs, manifests, firewall rules та receipts. Native
виклики послідовні. Чинні 300 с / 64 KiB / 1 MiB на виклик і 20 хв на job
незмінні. Чотири повні timeouts вичерпають зовнішній час ще без preparation;
outer deadline має пріоритет, неповні cases не приймаються. Немає нового build,
інсталятора чи зміни продуктових defaults.

## Фактично перевірено

- `source-qualification.json` і єдиний `synthetic39.log.gz`: 32 старі та 7 нових
  cases, разом 39 PASS, 0 FAIL/ERROR/SKIP. Це синтетичні fixtures; реальних моделей
  цей запуск не виконує. SHA-256 початкового журналу й lossless gzip збережені.
- `trigger-validation.json`: exact push → один entry; решта 11 перевірених
  event/ref сценаріїв незмінні. Віднімання вузького trigger delta відновлює
  byte-for-byte попередній independently reviewed workflow.
- `initial-interrupt-failure.json`: первинна синтетична помилка, коли відкладене
  очищення приховувало interrupt і запускало наступні qualifiers, збережена.
- `fixed-interrupt-review.json`: точний KeyboardInterrupt/SystemExit з cause
  або context знову поширюється; лише перший qualifier викликається, решта NOT_RUN.
- `independent-core-review.json`: первинний review helper/test та попереднього
  workflow. Його старі workflow/doc hashes збережені як історична межа; новий
  exact-push delta має окремий review перед публікацією.
- Final narrow-trigger review: **APPROVE**, recorded in `trigger-validation.json`.
  Reviewer прочитав фактичний diff/header, identities та qualification metadata.
  Додаткових тестів, native inference або незалежного gzip execution він не
  заявляє; окремий receipt-writing command не стартував під час exec outage.

Повні raw RTTM, DER miss/false alarm/confusion, per-speaker/stratum metrics,
interval counts/durations та всі FAIL будуть збережені фактичним native job.
Четвертий мовець FEO072 з попереднього запису лишається FAIL до нових реальних
спостережень. DER не послаблено: overlap-inclusive, collar 0, та сама глобальна
анонімна відповідність. `quality_gate=NOT_DEFINED`, `acceptance=NOT_CERTIFIED`.
Execution PASS сам по собі не означатиме акустичний або продуктовий PASS.
