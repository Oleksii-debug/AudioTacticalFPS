# Вісім уже створених оригіналів CI: незмінний пакет приймання

**Статус цього коміту: INERT, `activation_authorized=false`.** Це документаційна публікація вже повністю прочитаних і незалежно статично прийнятих контролів. Вона має єдиного parent **C12 `c12c71fd09681c7bbd650a7ba74a44b254a734e5`**, source root **`23b90756a4febc294f87587c64358855a7557aff`** і незмінний продукт **`9485d25241ac03db11f5078d2956da86d2004b50`**.

Доступна лише документаційна гілка `docs/owned8-originals-c12-638-20261206`. Визначена у workflow окрема операційна гілка `ops/resonance-owned-original-admission-638-20261206` цим записом не створюється. Фактичне виконання цього пакета, читання ZIP CRC та внутрішніх members усіх восьми архівів ще не заявляються.

## Навіщо потрібний цей пакет

Локальний host недоступний, а первинні посилання на вже завершені CI-архіви збережені. Пакет дає змогу пізніше прочитати **ті самі вісім оригіналів** на доступному runner через незмінний спільний `admit_zip`. Передбачено **по одному додатковому raw-download action для кожного оригіналу**. Це явно нове перенесення вже наявних байтів, а не твердження про попередню локальну матеріалізацію. Внутрішні HTTP-запити/retries самої pinned action не прирівнюються до кількості action invocations.

Пакет не є новою продуктовою перевіркою чи додатковим release gate. Він не будує і не встановлює продукт, не запускає pytest/моделі, не змінює джерело, owner, first-freeze або три користувацькі файли. Передача 5df native 15978848244 і Linux 15979553362 сюди не входить.

## Вісім точних оригіналів

Усі розміри та SHA нижче — прив'язки вже одержаних первинних API записів. Їхнє незалежне raw-byte/ZIP CRC приймання цим пакетом поки **NOT_RUN**.

| Компонент | Artifact ID | Run / attempt | Raw ZIP bytes | API SHA256 |
| --- | ---: | --- | ---: | --- |
| managed | 15980771214 | 47629973217 / 1 | 207603 | `2407b378c0194c1b041ee8f94111ac791949959fb3f448be0a812c1e963d5016` |
| piper | 15980949228 | 47633464148 / 1 | 97258 | `a81b1c98c1297a4ba6f22d9855c39b359f1c31895840da12a91d97a6fc2e6dec` |
| midi | 15980814464 | 47634638842 / 1 | 24223 | `cd775c5b177a080ab46467045b80a8436cf14034091c3a929d25e9b13699b815` |
| carr_a1 | 15982268144 | 47629973220 / 1 | 736614 | `4222de5415a2005e10aacab3080d0c5294db2a0b1275e267acc2a1a8e19778fa` |
| native256 | 15983468262 | 47639963836 / 1 | 48047 | `ac03efe606b725f157cf7960b03bc163f44f059ac57bcf0dc682f5413c032489` |
| hymt | 15984982736 | 47634295941 / 1 | 2222093 | `2a119cbdf8237bde95e23b9b8ea19cd16ab8f37d51c40bcd80e8bb9171ca3d9b` |
| studio | 15985084245 | 47629973231 / 1 | 399255 | `8915d4cf810ba12a4041c57b387e9749452099ae5c6606ec73c708e53ff43347` |
| carr_a2 | 15986692775 | 47629973220 / 2 | 5214603 | `342fb74c6ab29c18669c166a0bb24a95e065923e228694b343f06c992be9c644` |

| Компонент | Точна назва артефакту | Фактичний artifact workflow head |
| --- | --- | --- |
| managed | `managed-update-c12c71fd09681c7bbd650a7ba74a44b254a734e5-1` | `c12c71fd09681c7bbd650a7ba74a44b254a734e5` |
| piper | `res04-studio-source-c12c71fd09681c7bbd650a7ba74a44b254a734e5-1` | `c12c71fd09681c7bbd650a7ba74a44b254a734e5` |
| midi | `res05-windows-native-evidence` | `c745875472d611d9c88d80dfa5418708f6ba8e6f` |
| carr_a1 | `carr-windows-2e97d8aac4d85308dbfdfb1ccfc87909deba2dba-1` | `c12c71fd09681c7bbd650a7ba74a44b254a734e5` |
| native256 | `final-fixtures-native-windows-2022-cc3e986e4138a188014eba85520bb2d57c56941f-1` | `cc3e986e4138a188014eba85520bb2d57c56941f` |
| hymt | `hymt3-installed-47634295941` | `a224f03dc35f877cca81e4e89cecf5c342b6e8d2` |
| studio | `carr-audio-c12c71fd09681c7bbd650a7ba74a44b254a734e5-1` | `c12c71fd09681c7bbd650a7ba74a44b254a734e5` |
| carr_a2 | `carr-windows-2e97d8aac4d85308dbfdfb1ccfc87909deba2dba-2` | `c12c71fd09681c7bbd650a7ba74a44b254a734e5` |

CARR a2 має жорстку очікувану **attempt2**, решта сім — **attempt1**. Власний receiving workflow також обмежений attempt1. MIDI та HyMT мають власні control heads над C12; native256 належить окремому CI-maintenance джерелу `ad59e2c2c32915a94283e66bb62a931338705650`. Їхні результати не переносяться на інший source/owner.

## Історичні результати та межі

- **Managed:** source 17/504 та installed 12/298 залишаються окремими фазами. Окремо — 15 native criteria. Сирі native receipt bodies зберігаються у retained packet; публікуються лише вже визначені безпечні поля.
- **Piper:** попередній повний журнал має 88 модулів / 5 527 основних rows; 305 native checks і 7 фаз — окремі популяції. Фактичні внутрішні receipt поля будуть прочитані тільки зі свого оригіналу.
- **MIDI:** 30 native unique та Unicode 1, що повторює той самий перший native case, не стають 31 unique; extractor 12 також окремий.
- **CARR a1:** зберігається історичний **FAILURE** — 284 завершених модулі, 283 PASS / 1 FAIL, конкретний concurrency/cache випадок у `test_ci_check.py`. Успіх a2 не змінює цей оригінал.
- **Native256:** окреме CI-only R ad59, 256 батьківських cases і 95 subtests. Це не підміна доказів поставленого C12/O8d.
- **HyMT:** current C12 source-built installed scope; outer firewall та server_egress не ототожнюються. Старі d667 runtime counts не підставляються.
- **Studio:** фактичний main job 146020023988 має SUCCESS і 19 успішних виконаних кроків. Окремий conditional job 146020025240 — **SKIPPED**, 0 кроків, без runner. Єдиний запит повного joblog завершився `Transport closed` / **0 B**, без повтору. Внутрішні XML/member/case/subreport counts і кількість skipped testcases все ще **UNREAD**; це не твердження про нуль skips. Будуть збережені саме фактичні XML результати, включно зі skips/adverse outcomes. Різниця між suite header і кількістю testcase elements не оголошується typed subreports.
- **CARR a2:** фактичний job 146048036892 / runner 1000511318 завершився SUCCESS 12:09:41 UTC: 52 виконані кроки SUCCESS, conditional 49–53 SKIPPED. Повний журнал підтверджує 284 модулі / 8 509 основних IDs, окремі 244 typed subtests, installed bulk 7 505 та фактичний install/repair/uninstall PASS. Архів 15986692775 залишається окремим від a1 та O8d owner-wheel. [Повний незмінний оригінал і scoped review](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/17b4507a96a668e343b3673ac40540d9c661f709/docs/release/evidence/2026-12-06-carr-integrated-attempt2-638) уже доступні.

Незмінний common CASE розпізнає `tests/` та `scripts/`. У повному a2 joblog є додаткові 6 `bootstrap/` cases: повний попередній review враховує всі 8 509; CASE-matched population — 8 503. Пакет явно зберігає цю межу та всі 284 strict module receipts; parser не змінено і неповна CASE population не називається повною.

## Спільний reader: попередня помилка та встановлена причина

Історичний прийнятий `bindings.json` містить знімок HOLD із **UNKNOWN** причиною FAILURE 47646256447 / a1 / job 146071782080. Власник diagnosis — **5df/catalog**, збережений перший packet **15986615782 /330345 B /SHA25652cd419171f73fd84b6277fd487246e1d639ce586aa5893f62f2922b212f2ea0**. Ці прийняті bytes тут навмисно збережені без редагування.

**Поточне уточнення з первинного [7457458012](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7457458012): причина вже встановлена, generic e8 не змінювався.** GitHub маскував у full log два синтетичні fixture node IDs; це спричинило відмінність двох очікуваних module digests у позитивному native/Linux wrapper. Точне звіряння C12 sources і збережених arrays виправило лише ті два expected digests; counts/order та 243 інші hashes залишилися точними, старе global comparison залишене false. Подальше приймання того самого retained packet **47649029065 / a1 / job 146080572045** завершилося SUCCESS 12:24:39, усі 15 кроків, без повторного захоплення початкових component artifacts. [Незмінний closeout 217303e8](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/217303e8ae42e44bb24adb682f8a60e68ea838fd/docs/release/evidence/2026-12-06-carr-original-admission-5df) містить final receipt `5582fdcd1579e517b8f06b0f775b5df5c318f362`, 10039 B / SHA256 `fae57648caa5d48602cf36da1690ee0afcae582f54af547f39548d2b294060fc`.

Це уточнення не змінює поточний `activation_authorized=false`: коміт залишається документаційним. Root окремо контролює наступну конкретну прив'язку та активацію.

### Чому така відмінність не перетворюється на вигаданий PASS у owned8

`text_observation` лише описує фактично прочитані CASE/RECEIPT/SUBTEST та обчислює observed node digest. **Він не порівнює їх із prior_log_observations як умовою успіху.** Попередні log observations переносяться в report окремим полем з явним `prior_log_counts_are_not_current_archive_counts=true`. Позитивний common `read_outcomes` не викликається.

`require_pass` незмінного XML reader використовується описово: його відмова зберігається у результаті XML observation і не скасовує приймання точних ZIP bytes/CRC. Семантичний comparison PASS не вигадується, замасковані IDs не нормалізуються і жодний original не підміняється. Жорсткими лишаються integrity/identity/path/type/bounds checks.

## Незмінні читачі й обмеження

Generic reader: commit `45000d5f3d7e8e658467a2527b368e51948d902f`, path `docs/release/evidence/2026-12-06-carr-original-admission-5df/admit_archives.py`, blob `e8a59726df54973ad6be292f0b03843b123a5285`, 35095 B / SHA256 `cafab27cd1822879c74f0e528c97d3bbbd79d61f66c4b432b2d3763760fd899b`.

Він завантажується через `runpy.run_path(..., run_name="archive_reader")`; викликається тільки `admit_zip`, із finite per-artifact bounds та `wanted_members=()`. Його main не виконується. Незмінний XML reader `carr-library/scripts/res15_check_junit.py`: blob `9149f1ea4542011f6c88b9afdc6773b20f81279b`, 5394 B / SHA256 `58aebea9824039994d69a2892942e233976c28ada143a629faf9c295d4248e9b`.

Повний byte/hash/CRC/member pass виконується один раз на архів. Друге локальне читання вибраних текстових members перевіряє їхні admitted size/SHA/Git blob і не є новим raw transport. Bounds, paths, metadata та action pins залишаються у прийнятому коді/config. Публічні inventories, actual summaries і тільки налаштовані original receipt texts виводяться після успішного збереження retention artifact. Приватні model payloads та підписані URL не публікуються.

## Точні прийняті файли

| Файл | Git blob | Байти | SHA256 |
| --- | --- | ---: | --- |
| `read_owned_originals.py` | `a3893dfd27fedaf8d14a2cfaad9eed45025bc122` | 23942 | `e4857aee48c2ea6e5b5417dbc2a2d2221fdb67ccb01a86eb4b0196ee137c218f` |
| `bindings.json` | `f081ee5985c1cfc8d97c13dab9b992fa3a375745` | 60705 | `a0d33a26d603a507cf356b7d8a4e6ea92ea66140de3c13b7ef4375928be45b8d` |
| `.github/workflows/resonance-owned-original-admission.yml` | `9c7f9e574824d8e33f4bea8e9f2d4255de164bbf` | 9758 | `2536bb4e628b64a912107a7daf63f71a7fa572a6707c0d0e46fa8d7417301e1e` |
| `author-review.json` | `1fe5e7d029cde2db96652fd1c82d39c8d077f1e9` | 22190 | `4590cb2210342d2f6ab4360d957c352cba988fcb27b22c6b39830ea11d35a613` |
| `independent-review.json` | `162a62f6d2883323cb2486a35b174e4ef3b99061` | 15004 | `e0bacc5e4a5ad0c5e9100f8cf7abec4a3d53314a2e84c70fa763fefe65723db5` |

[Авторський рецепт](author-review.json) містить повний forward/inverse для 14 wrapper replacements, 4 workflow replacements і data-only config update. [Незалежний review](independent-review.json) має 38 істинних checks, `failures=[]`; усі 8 security/interpretation methods byte-identical до owned7. Старі author-review статуси відображають час до незалежного прочитання; пізніший незалежний висновок — STATIC ACCEPT.

Compile/runtime цього owned8 wrapper — **NOT_RUN**. Нових продуктових перевірок, captures або operational ref у цій публікації немає.
