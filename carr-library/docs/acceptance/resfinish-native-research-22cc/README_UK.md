# Незалежне приймання першого native research route

**DONE у вузькому scope: первинний native Windows source route на exact `22cc52c857de60a6ffe542d3eca80b6d3e693cf1` пройшов незалежну перевірку.** Carry до receiver `59d92dd721e6c7c7152bad87e57087c3a350e45f` залишається **NOT_ESTABLISHED_PENDING_OWNER_INTEGRATION**. Цей висновок не закриває семантичну якість дослідницьких відповідей, весь Plan6 або продукт.

## Первинні джерела

Перший ordinary push run [48494028950](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48494028950), attempt1, виконав обидва Windows2022 jobs: [zero-model-prerequisites](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48494028950/job/148971722184) та [first-ordinary-model-route](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48494028950/job/148972586374). Усі кроки обох jobs завершились success. Початок07:15:03UTC, завершення07:20:47UTC10грудня2026.

| Оригінальний artifact | ID | Bytes | SHA256 | ZIP members |
|---|---:|---:|---|---:|
| ordinary-original.zip |16376640908|63348|`29bb4f93aef008933422c10ac710374fdb6a8938482f0e175243835fca052638`|52|
| prerequisites-original.zip |16376121636|44705|`38c606e5a3429b2f5c7c54c1ea52b13bd2204c329d05b29cb335df75835cfa98`|20|

ZIP збережені без перепакування. GitHub API digest і розмір збігаються з незалежно обчисленими. `original-members.json` містить original ZIP names, CRC32, bytes і SHA256 усіх72 members. Довгий original source path залишається всередині ZIP; розпаковувати його в checkout не потрібно. `run.json`, `jobs.json`, `artifacts.json` — отримані через GitHub API записи, серіалізовані в JSON. Обидва `.log` зберігають отриманий оригінальний decoded log text. Їхні byte hashes наведені в `independent-review.json`.

## Що прийнято

`verify_originals.py` незалежно прочитав ZIP, перевірив CRC/байтові hashes, зв'язав artifacts із exact source/run/attempt, порівняв усі13 source hashes із Git bytes та перевірив SQLite через in-memory `deserialize` і `PRAGMA integrity_check`. Остаточний запуск виконав330 assertions і завершився `PASS_EXACT_SOURCE_SCOPED`. Це offline acceptance audit; під час нього продукт і модель не запускалися повторно.

Нульові prerequisites мають70 passing observer/Stop/firewall controls і228 passing dynamic-menu controls, без failed/skipped. Native synthetic EN та UK мають по113 checks,0errors,82 keyboard events,11 button activations,4 actual menus,11UIA/MSAA states і40wx menu events. Їхній transport явно `SYNTHETIC_NO_NETWORK`, actual model — `NOT_RUN_BY_THIS_PROBE`.

Actual model route виконаний українською:116 checks,0errors,82 native keyboard events,11 observed button activations,4 native menus,11UIA/MSAA states,40wx menu events. Незалежний checker звіряє actual names/roles/focus/read-only flags і повні native text values; CRLF нормалізуються тільки для порівняння Windows text values. Після підготовки synthetic workspace/topic маршрут іде через `wx.UIActionSimulator`, зареєстроване меню, Tab і Space, з exact owned foreground HWND. Це автоматизована native взаємодія.

Ordinary setup/controller запускає pinned Qwen3-4B-Instruct-2507 Q8_0 через llama.cpp b6000. Source review підтвердив: перед запуском `verified_runtime` перевіряє розміри й hashes усіх pinned assets, утримує verified readers на час життя child, звіряє inventory. Native observer делегує оригінальним gateway/DirectTransport/HTTPConnection методам, зберігає їхні первинні request/response bytes та cancellation outcome. Readiness receipt пов'язує owned PID/model/endpoint/source lock; `api_weight_attestation=false` збережено як є.

| Крок | Перевірений первинний результат |
|---|---|
| Escape question / Cancel consent | Без model POST |
| Перший actual POST | Fixed local profile, loopback127.0.0.1:18089, typed LOCAL_ONLY approval, budget0, max_calls1; original4894-byte request та1289-byte response збережені |
| Review → Save | Завершений перший response, finish_reason=`stop`; generated draft збережений окремо від original note |
| Fresh LibraryApp reopen | Рівно2notes, exact persisted draft дорівнює displayed review, original note і всі payload checksums/anchors збережені; додаткових POST немає |
| Другий actual POST → native Stop | Друге окреме approval; cancel спостерігається через0.188s, UI settled через0.235s; retry=false; response2 відсутній |
| Persistent operation ledger | Перша операція `complete` із response SHA256; друга `uncertain` без output hash. Не перетворюємо cancellation на вигаданий successful answer |
| Original source |78bytes, SHA256`d382d7e61512edb65bcbf64f977b33111484691b27e3213384508ff0b74f45fe`; raw text, offsets[0,78), exact snapshot і unpaginated locator незмінні |
| Owned cleanup | PID7508; controller thread stopped, owned family quiescent; server exit1 збережено як первинний наслідок Stop. Proof worker exit0 |
| Firewall | До/після один exact authenticated executable та owned rule; cleanup тільки після independent process quiescence. Відновлено original profile states; supervisor `ALREADY_RESTORED` посилається на first worker receipt |

Proof worker тривав128.61s при hard limit1200s; native scenario109.547s при bound780s. Acquisition не виконує inference, не реєструє provider. Child-only PowerShell module environment не змінює parent environment. Firewall attempts у первинних receipts мають `NOT_MEASURED`; цей audit не заявляє вимірювання мережевих спроб.

## Матеріальний carry до receiver

`receiver-carry.json` містить exact Git blob IDs і SHA256 для всіх13 source-attested receipt dependencies на обох commits. Це карта13 зафіксованих dependencies; повний transitive import closure не заявляється.

| Стан у59d92dd | Шляхи відносно carr-library/ |
|---|---|
| MISSING,7 |`packaging/setup_local_research_model.py`; `packaging/research-model-setup/source-lock.json`; `src/carr_library/research/local_model_profile.py`; `src/carr_library/research/local_answers.py`; `src/carr_library/ui/research_answers.py`; `tests/ui/native_local_research_smoke.py`; `scripts/native_local_research_model_smoke.py`|
| CHANGED,3 |`src/carr_library/ui/desktop_app.py`; `src/carr_library/providers.py`; `scripts/ci_check.py`|
| IDENTICAL,3 |`src/carr_library/audio/capture_process.py`; `tests/ui/native_federated_provider_smoke.py`; `tests/ui/probe_literature_matrix_providers.py`|

Тому receiver ще не містить випробувану research implementation. Прийнятий exact22cc proof зберігається; переносити його на59d92dd як runtime PASS не можна. Наступний крок — deliberate owner integration із review відмінностей, незалежною semantic qualification та перевіркою спільної композиції. Цей evidence-only branch не переносить actively owned research code і не змінює common release-control.

## Збережений перший failure і checkout fix

[Run48492692065](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48492692065), exact`8315b7cb207bbdf0d66c85565bfb9b844bc903d1`, упав до виконання коду: Windows checkout `Filename too long` для historical extracted original asset. Model job був skipped. Первинний failure збережений у `first-checkout-failure.log` і залишається FAIL.

Owner вже виправив checkout storage alias у`40d8386ddd5bdcd6d7911ae1483de194bfd83483`; exact22cc містить його source freeze/review. Original ZIP member name та78-byte source hash збережено. Успішний перший22cc run підтверджує результат цього виправлення. Новий alias patch чи повтор unchanged model run не потрібні.

## Межі приймання та відтворення

Semantic quality — `NOT_ASSESSED`, fresh quality credit — false. Installed application, installer, physical keyboard і human NVDA — `NOT_RUN`. Один synthetic passage не є acceptance benchmark для дослідницьких відповідей. Наявний native PASS не закриває інші original product gates.

Потрібні Python3.11+ і exact Git objects22cc/59d92dd. З будь-якої директорії:

```bash
python /absolute/path/to/repo/carr-library/docs/acceptance/resfinish-native-research-22cc/verify_originals.py
```

Checker не імпортує product code, не виконує installer, model чи ZIP extraction; Git partial clone може докачати потрібні blobs. Він відтворює `original-members.json`, `receiver-carry.json` та `independent-review.json`. Повторна перевірка тут не потребує CI або модельного запуску.

Два автоматичні environment resets під час аудиту вимагали відновлення локальних файлів. Code/API/log checkpoint і оригінальні ZIP були окремо збережені в Git; остаточний висновок спирається на відновлені й повторно звірені bytes, а не на втрачений локальний стан.
