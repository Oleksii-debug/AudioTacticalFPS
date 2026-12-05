# Остаточний CARR: три перевірочні межі після інтеграції

## DONE — джерельне виправлення

Локальний незмінний code donor `c315fb067adc74cfc7ec3812fd4adc681c97ac7f`
має одного батька: фактичний owner C3
`0a05d75e202530f76bf39b8b5786e4ef78715ccf`. Змінено рівно чотири
helper/test files; усі 720 доставлюваних production, bootstrap, packaging,
build-declaration, ASR-tool та документних inputs збережені byte-for-byte.
Повна карта й Git blobs наведені у [source-correspondence.json](source-correspondence.json).
SHA256 її канонічної впорядкованої карти: `82e46dd6cf3526706b665345f25d28ed9206bfec6d5a4951ebd2ec74d777ef35`.

1. Fault hook assistant checkpoint тепер приймає й перевіряє фактичні
   stage/parent/target identities перед тим самим синтетичним `OSError`.
   Перевірки незмінності оригіналу, прибирання stage і відновлення queued job збережені.
2. Piper qualification observer тепер бачить і штатний `synthesize_admitted`.
   Він передає той самий resource lease звичайному dispatcher, фіксує лише
   успішно отриманий PCM та зберігає первинні exception/cancellation без retry.
   Точні голос, мова й порядок двох синтезованих текстів перевіряються незмінним oracle.
3. Corrupt literal fixture змінює один символ у межах початкової довжини.
   Це доходить до первинної перевірки збереженого вмісту, а не до ранішої
   перевірки розміру. Початковий error regex і no-mutation assertion збережені.

## DONE — повні локальні модулі

| Повний модуль | Фактичний результат | Оригінал |
| --- | ---: | --- |
| durable review handoff | 20 PASS, без FAIL/SKIP; strict owned child із numeric loopback | [durable-required.log](durable-required.log) |
| translation checkpoint validation | 14 PASS, без FAIL/SKIP; whole-module pytest | [checkpoint-source.log](checkpoint-source.log) |
| local director Piper | 98 PASS, без FAIL/SKIP; усі попередні 94 cases та 4 нові lease/error cases | [piper-required.log](piper-required.log) |
| registered profile handoff | 90 PASS, без FAIL/SKIP; strict owned child | [piper-required.log](piper-required.log) |

Разом 222 PASS у чотирьох повних модулях. Piper використовує синтетичний
speech engine зі справжніми production dispatch і FFmpeg; новий neural-model
або Windows-native запуск цим результатом не заявляється. Первинний локальний
Piper FAIL і доказ двох справжніх engine calls при порожньому старому observer
також збережені.

## DONE — первинний C2 FAILURE і прийняті окремі результати збережено

Фактичний C2 `8ff9c9265a697cd0b6306f83e9ae375081f975a3`, CARR run
`47517827214`: keyboard job `145667214394` і Linux job `145667214625`
завершилися SUCCESS. Windows job `145667214644` завершився FAILURE у
`Require assistant modules with exact native and local-network scopes`.

Оригінальний assistant набір виконав усі 145 модулів: 142 PASS, 3 FAIL;
за фактичними XML — 7080 cases PASS, 3 FAIL, 0 SKIP. Пізніші integrated
bulk/build/install stages залишилися NOT_RUN. Цей FAILURE не замінений
наступними локальними PASS.

[Оригінальний архів](original-C2-evidence.tar.xz) містить 17 точних файлів:
три provider artifacts, три повні decoded job logs, автентичні provider metadata,
три вузькі traceback та похідний опис. Кожний запис перевірено після створення
архіву. [Маніфест](original-C2-manifest.json) містить точні SHA256/bytes,
фактичні XML counts та три початкові test IDs.

## DONE — точна відповідність source collection без підміни контролів

Незмінний original validator повторно виконався на справжньому S2
`7b34a90be005cdd93d07347c3a1ba652d663f95c` і прийняв оригінальний R3 ZIP:
872 inputs, 298 selected modules, focused 3441, bulk 7060 + 121 = 7181.
Це **COLLECTION_ONLY**, не виконання цих тестів.

Фактичні C3 і цей CARR donor зберігають 871 observed input та той самий
раніше прийнятий bound focused controller `18ab35ce46a85f0bfac116dfc790d8b1af765460`.
Це одна явна історична control transformation, а не новий виняток. Усі 298
selected test modules і всі нові candidate paths перевірено: жоден із чотирьох
helper/test changes не входить до R3 input map. Source S validator не запускався
під вигаданою identity контрольного C; original receipt прив’язаний саме до S2.

## IN_PROGRESS — новий повний CARR та остаточна доставка

CARR workflow, усі команди, селектори, platform policies й дедлайни незмінні.
Новий повний workflow має виконатися на власному exact public harness head.
C3 owner і source-native виконуються на власних незмінних ревізіях; їхні
фактичні результати записуються окремо. Готовність інсталятора, native PCM
і публікація випуску тут не заявляються.
