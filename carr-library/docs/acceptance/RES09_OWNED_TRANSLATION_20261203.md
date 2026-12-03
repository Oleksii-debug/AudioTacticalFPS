# RES-09: application-owned OPUS-MT integration candidate

Status: implemented candidate; validation pending. This record does not close
RES-09 linguistic quality, Windows accessibility or whole-product acceptance.

## Product behavior

The existing translation dialog now offers **Install local translation**. It
captures the exact sealed helper, model data, notices and current library before
asking for explicit setup consent. Preparation runs as an owned child without
any library argument; the parent registers only after process-family cleanup,
resource release and a fresh current-library/cancellation check. Cancellation
retains any already published manifest path for recovery. The selected profile
is refreshed only after successful registration and local language discovery.
The existing **Local engine profiles** dialog can also register an already
prepared `opus-mt` manifest. Enabled, valid registrations appear in the existing
translation selector. The user does not have to start a separate server or
enter its endpoint. The translation dialog also opens the existing engine
registration dialog directly. Only the two declared directions, English to
Ukrainian and Ukrainian to English, are available; source guessing is disabled
for this owned model.

The existing translation job, approval, structure, receipt, ledger and export
formats are retained. The managed profile includes the exact manifest SHA-256;
changing or disabling the registration cannot borrow an earlier task's
authority. Missing local installations do not disable unrelated explicit
translation connections.

## Execution and identity

The application reuses `EngineProfileStore`, `LocalModelManifest`,
`ResourceBroker`, the owned native-process family and the existing
`ProviderGateway`/`DirectTransport`. No second job store or installer framework
is introduced.

The complete runtime inventory is checked before use, after waiting for
resources and again before a result is accepted. The post-wait registration
must be the original registration, and execution uses the newly admitted
runtime. The fixed first-party worker uses an explicit local interpreter and
models, CPU int8, one to four reserved threads, and the existing bounded source
spans. The same fixed endpoint is reserved through the broker's existing device
lease, so concurrent requests cannot race to bind that port. It forbids outbound Python networking and descendant execution.

Before any selected text is sent, parent and worker authenticate each other by
a fresh, domain-separated `client:`/`server:` HMAC challenge. An unapproved
local caller cannot invoke inference merely by querying the identity route. The exact authenticated TCP connection carries the request;
automatic reconnection is disabled. An occupied port, mismatched proof, exited
worker, cancellation or changed registration is a refusal. Owned process-family
cleanup completes before temporary data and the resource lease are released.
The per-worker HMAC secret travels through an admitted regular stdin file, never
through process arguments. Both setup and runtime remove ambient HIP_PATH.

No model is downloaded or imported when listing, reviewing or registering
profiles. The fixed worker imports CTranslate2 4.9.1 and SentencePiece 0.2.3
only when a direction is actually used.

## Runtime declaration

The ordinary local-model manifest schema remains 1. Its `engine` is `opus-mt`,
and its complete `files` map covers the interpreter, installed runtime and both
converted models. `license_accepted` and `trusted_weights` must be true following
review of the exact installation. Settings have exactly these fields:

```json
{
  "protocol": "carr-opus-mt/1",
  "interpreter": "runtime/python.exe",
  "en_uk": "models/en-uk",
  "uk_en": "models/uk-en",
  "port": 18509,
  "revisions": {
    "en-uk": "708be1d372fe4c358a352f404e6dc9ca0126ba48",
    "uk-en": "09a40f722d6d8b76aaad6fe51a06c914622a13d1"
  }
}
```

Paths are examples relative to the complete installation root. They are not
authority to select a different interpreter or unlisted asset. Both converted
model directories require `model.bin`, `config.json`, `source.spm`,
`target.spm`, and an unambiguous shared vocabulary or distinct source/target
vocabularies. EN→UK supplies `>>ukr<<` as a Marian language token before source
SentencePiece; output is decoded using the target tokenizer.

The owned worker and private preparation strip ambient HIP_PATH before importing
CTranslate2, preventing its Windows fallback from adding an external ROCm DLL
directory to the reviewed CPU runtime.

The two upstream public candidate models are Helsinki-NLP
`opus-mt-tc-big-en-zle` and `opus-mt-tc-big-zle-en` at the exact revisions above.
Acquisition/conversion and linguistic acceptance are a separate real-model
diagnostic. No quality verdict follows from manifest or process tests.

## Owner-local Windows preparation

The candidate source also adds explicit optional OPUS model/evidence inputs to
the existing Windows bundle and owner-delivery builders. The transferred input
is limited to converted model data, upstream notices and the diagnostic's
existing before/after inventories. The native supplement is not transferred.
Default model inclusion additionally requires the exact source-approved
`ACCEPTED` receipt covering all 64 cases, both original notes and both complete
long documents. The receipt binds the original frozen run's 22 output,
provenance and independent-review files. Its current source status is
`NOT_REVIEWED`; application/coverage success cannot promote that verdict.
The reusable data producer reacquires and converts with the original pinned
script, compares complete source and converted inventories to that actual run,
and preserves the original metadata and semantic review fields. The final owner
workflow receives only this public model data, prepares the runtime on Windows,
runs the unchanged full probe through the installed owned provider, and requires
every original/source/translated section to match the independently reviewed
reference before exposing the one final transfer archive.

SetupLocalTranslation.cmd calls a first-party helper that reuses the existing
Piper CPython/native preparation block. It obtains that private closure on the
owner's PC and installs only pinned Windows CTranslate2, SentencePiece, NumPy
and PyYAML wheels. Torch and Transformers are absent from the inference runtime.
The helper checks input identities before any download, probes imports from
the private interpreter, and publishes a complete ordinary LocalModelManifest
without replacing an existing directory. The installed helper captures the
shared Piper and native preparer bytes before downloads; later execution uses
those captured SHA-checked bytes. Optional --library registration uses
the returned manifest hash; otherwise the user reviews it in the existing UI.

This source implementation is not a prepared model archive or a quality pass.
Actual converted inputs, Windows preparation and installed inference remain
required before this route may be delivered as ready.

## Evidence and remaining gates

- Initial implementation base: `6fb797caaaa8eff63e63105635f19b3b3c8236cc`.
- Focused source and installed-wheel Windows/Linux validation is defined in
  `.github/workflows/res09-owned-translation.yml`.
- Component tests distinguish synthetic tokenizers/models from actual owned
  worker startup, authenticated TCP and process-family cleanup.
- Independent review identified a post-resource-wait binding defect before
  publication. The candidate now compares registrations before launch and uses
  the post-wait runtime; a regression fixture proves that changing it starts
  neither process nor source transmission.
- Additional independent review tightened the handshake to require proof from
  the client before granting a connection access to inference. Actual TCP
  fixtures pipeline a model request after missing, wrong or malformed proof
  and require refusal without any model invocation.
- Local execution for this change: `NOT_RUN`. The shared executor became
  unavailable during candidate dependency installation. No local pass is
  claimed from the preceding product revision.
- Windows job `143958705559` of run `47019908926`, source
  `8766a4d9a563ac91e22aa1f32154c9f931a50a37`, completed on 2026-12-03:
  ten existing translation/provider/registry/UI suites passed (211 tests).
  The worker suite had 48 passes and a pytest setup/teardown error because a
  65,537-byte parameter expanded into a Windows environment variable. The
  follow-up changes only that parameter's display IDs, retaining its bytes and
  assertions. Subsequent owned-TCP and installed-wheel steps were skipped.
  New setup/UI/quality-gate cases remain unexecuted at this record.
- The Linux sibling job `143958705805` of run `47019908926`, at the
  same exact source `8766a4d9a563ac91e22aa1f32154c9f931a50a37`, completed
  successfully on 2026-12-03 at 04:18 UTC. It recorded 377 test executions with
  zero failures or skips, including source and installed-wheel authenticated
  TCP and actual Python worker cleanup. The scoped source-contract work is
  DONE for that recorded Linux revision; this does not close the later
  stdin/HIP_PATH, setup/UI or Windows gates. Exact scope is recorded below.
- Original real-model diagnostic `47017061630`, source
  `b3bfffc2c986236ce2e5ed9a577e509666df6ea0`, completed with failure on
  2026-12-03 at 03:58:47 UTC. Acquisition, conversion, four strict component
  suites (538 passes), both direct inference smokes and unchanged-model
  verification passed. The full application probe then failed during its
  first EN-to-UK resume phase with the gateway's generic ProviderError.
  Neither direction produced a complete quality or structured-document packet.
  This is an incomplete application experiment, not a linguistic verdict.
  Its original logs are preserved in artifact `15682644385` (411,013 bytes,
  SHA-256 `8e49859239a3c69bb4556d133f62d654212fcd116e01d680c86a948122dbc59e`).
  The read-only slim artifact reader `47042164198` completed successfully
  and exposed 11 completed EN-to-UK requests followed by a pre-native
  `ValueError`. The server was alive before harness cleanup. The exact
  failing token is not identified by that log; the completed-reader section
  below records the preserved bytes and the separate tokenizer diagnostic.
  No inference-code change or linguistic verdict follows from this evidence.
- The workflow-only alternative remains run `47029565614`, source
  `ecbc12873332cf7e85e74fb38abcb243533bb2f5`, with the exact original
  carr-library tree `89ee219ea711cf413b1962a7e5f2f4af00c688bc`.
  It completed with an incomplete application failure; see the later actual-run section below. The pending model receipt
  points to this alternative and stays `NOT_REVIEWED`. No contract success,
  direct smoke or incomplete application experiment promotes that verdict.
- Native Windows user/NVDA acceptance and final model bundle delivery:
  `NOT_RUN`.
- The earlier MADLAD technical completion remains a linguistic `FAIL`; it is
  not relabeled or substituted as proof for OPUS.

Do not promote this candidate or mark the broad translation requirement DONE
until exact-revision workflow results and independent full-corpus review are
recorded.

## Exact historical Linux contract closure

This section records job [143958705805](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47019908926/job/143958705805)
at source `8766a4d9a563ac91e22aa1f32154c9f931a50a37`, using workflow blob
`158a195ab82c34ceb7f1811aac10708c5bc23d94` on Ubuntu 24.04 / Python 3.11.
The evidence artifact is `15684951606`, named
`RES09-owned-translation-contracts-ubuntu-24.04-8766a4d9a563ac91e22aa1f32154c9f931a50a37`,
239,200 bytes, SHA-256
`fbe8a9eb0f9ff8efc2195959e1bebf4671fabf8dfe707c58796426b6e2079316`.

| Suite under carr-library/tests | Source passes | Installed-wheel passes |
| --- | ---: | ---: |
| assistant/test_translation_worker.py | 49 | 49 |
| assistant/test_translation.py | 41 | — |
| assistant/test_translation_advanced.py | 17 | — |
| assistant/test_translation_local_wire.py | 34 | — |
| assistant/test_res09_local_header_budget.py | 24 | — |
| audio/test_engine_profiles.py | 38 | — |
| audio/test_engine_registry_transaction.py | 12 | — |
| audio/test_model_inventory.py | 7 | — |
| ui/test_translation_dialog.py | 16 | — |
| ui/test_translation_locale.py | 6 | 6 |
| ui/test_res15_translation_lifecycle.py | 16 | — |
| assistant/test_translation_runtime.py, explicit loopback | 25 | 25 |
| test_translation_cli.py | — | 12 |
| Total test executions | 285 | 92 |

Every listed execution had zero failures and zero skips. Dashes identify suites
not selected for that installed/source step. The actual TCP tests used
synthetic inference; they proved same-connection mutual authentication and
denied missing, wrong or malformed client proofs. The actual fixed Python
worker handled /languages, cancellation and process-family cleanup before
resource release, with runtime/registration admission doubled by the test.
No CTranslate2 model was invoked by these process tests.

| Recorded file | Tested blob |
| --- | --- |
| assistant/translation_worker.py | `ebc3cabf6f6f323f624353c6bfaacc41bb674101` |
| assistant/translation_runtime.py | `03fe26174f642ef1c74ed898857816f18b2c8b97` |
| providers.py | `3303faf0f166420d4fe27d6ebf3d565e1d9a4b58` |
| assistant/translation.py | `a8386b90d498e9a042820c0d4c9017cf5c109000` |
| tests/assistant/test_translation_worker.py | `0c446244256b580ad3ba7eb8d589dde73ec7c1f3` |
| tests/assistant/test_translation_runtime.py | `5467d0b3ab3d70b84a9c147d2f6a99171e40bf67` |

The full-corpus probe blob at this source was
`48dfc841f65baae52cedc31f51641d00eeddbe2f`; this contract workflow did
**not** execute that probe.

A direct source comparison with composed revision
`f57c6d330053e3bddc8c6c2f5fab196874185533` found all of providers.py and
assistant/translation.py byte-identical. The worker before main(), including
inference and the mutual-HMAC HTTP server, and the runtime
_AuthenticatedTransport class are also byte-identical. The runtime changes
are the argv-to-read-only-stdin secret channel and HIP_PATH removal; the worker
main() adds bounded stdin admission. Their new assertions, setup/provisioning,
direct-library UI, newer full-corpus managed probe and Windows execution are
outside this historical PASS. No whole-file/current-product PASS is transferred
across those differences.

## Current source result and fixture correction

On 2026-12-03 at 04:42 UTC, Linux job [143990082963](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47029351313/job/143990082963), source `2a6d42a34d6833a320229eb57063ba20ddea7008`, recorded 268 passes, four failures and zero skips across the 11 source suites. Ten suites passed, including all 54 worker and 13 translation-locale cases; the RES-15 lifecycle suite had 12 passes and four failures because its extracted-handler fixture supplied immutable `object()` where settlement now stores the dialog's setup-active flag. The later packaging/setup, owned-loopback and installed-wheel steps did not run. Original artifact `15685694316` is 234,541 bytes with SHA-256 `033d855802fd1c3516550b33824d65dbac6277325c7c1325962a46463b811ddf`. Test-only correction `72e45204b485e21d841932e27a7ee82046c6affc` replaces that fixture with a mutable namespace and adds setup-state/stale-callback assertions while retaining all 16 cases and existing assertions; every production and workflow file remains identical to its f57 parent. Its single follow-up run `47037494281` is pending execution in this record. No failed or unexecuted scope is marked passed.


## Shared packaging fixture correction

Earlier Linux job [143964958014](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47021764374/job/143964958014), exact source `35489f32ae17e52d490455fff5cca6c7b50fece9`, completed on 2026-12-03 at 04:44 UTC. Its eleven source suites passed 260 cases. The shared packaging step passed all six Piper and 24 bundle cases; translation setup had 24 passes and one failure because a global test patch to `sys.platform` made the real Linux filesystem guard try `ctypes.WinDLL`. Subsequent owned/installed steps did not run. Original artifact `15686741647` is 236,915 bytes with SHA-256 `a91af19ace041119ea04782af12f73ff911ea8b38b6fe4a47b25b63d6615a1f5`.

The reviewed test-only correction in `tests/packaging/test_local_translation_setup.py` (Git blob `3f1fb5b24fb1172b77b796692506616a0e8b52e3`) gives only the setup helper a local platform proxy in the two affected fixtures. The real filesystem guards keep the host platform, and an added assertion verifies that it was not changed. Existing consent, no-download, native-snapshot, HIP removal and publication assertions are retained. Production code and workflow gates are unchanged. Corrected execution is pending; this observed fixture failure does not create a model-quality verdict.


## Другий фактичний OPUS-прогін: підтверджено незавершений application path

[Run 47029565614](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47029565614), job `143990774905`, точний `ecbc12873332cf7e85e74fb38abcb243533bb2f5`, виконався на Ubuntu 26 (`20261122.9.1`). Завантаження й конвертація pinned моделей, усі чотири повні компонентні модулі (129 + 345 + 15 + 49 = 538 PASS, без FAIL/SKIP) та звірення файлів після запуску завершилися успішно. Це повторний компонентний контекст, а не нові функції чи мовне приймання.

Повний application probe знову зупинився на рядку 446 під час відновлення першого EN→UK завдання після збереженої паузи, повторного відкриття та негативних перевірок профілю/каталогу. Консоль містить загальний `ProviderError`; конкретна причина цим журналом не встановлена.

Із 21 очікуваного файла отримано 16 provenance-файлів загальним розміром 55 942 байти; `runtime-evidence.json`, обидва quality-review і обидва structured-translation мають явний `NOT_PRODUCED`. Кожний raw_base64 packet незалежно декодовано та звірено за строгим UTF-8, точним розміром, SHA-256 і надрукованим payload. Source-before/after та converted-before/after для кожного напряму побайтово збігаються. [Самодостатній запис із точними UTF-8 байтами всіх 16 файлів](product-finish-20261203/opus-ecbc-incomplete-evidence.json) зберігає ці дані та межі висновку.

Оригінальний artifact `15689762190`: 410 982 байти, SHA-256 `0e94e66aa90ce301b164e9bc123ec2b7503a1b5d5bb2e8432fd921f70afc14f5`. Це прочитана metadata GitHub; окремий byte-audit усього ZIP не заявлено. Квитанція якості залишається `NOT_REVIEWED`. Результат не дозволяє включити моделі як кваліфікований перекладач, послабити перевірки або видати фінальний пакет. Збережений server log оригінального прогону вже прочитано окремим read-only reader; результати та наступну перевірку точного кодування незмінного корпусу наведено нижче.

## Прочитано оригінальний server log: відмова перед наступним native segment

Read-only [run 47042164198](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47042164198/job/144032949138), commit `a86409ea55ae9652b23e16e80df9185914af25ca`, завершився успішно. Його фактичний журнал починається о 06:04:24 UTC; metadata завершеного run оновлено о 06:04:35 UTC 2026-12-03. Він прочитав саме artifact `15682644385` оригінального `b3bfffc2c986236ce2e5ed9a577e509666df6ea0`; acquisition, conversion та inference цей reader не запускав.

[Окремий запис точних байтів і меж діагнозу](product-finish-20261203/opus-original-rejection-evidence.json) містить дев'ять невеликих файлів, разом 11 094 байти. Для кожного незалежно звірено розмір та SHA-256. Текстові payload збережено точно; для двох JSON відновлено серіалізацію та підтверджено відповідність оригінальному хешу: direct-smoke має 509 байтів із кінцевим LF, live-languages — 110 байтів без кінцевого LF. Download action також надрукував SHA-256 оригінального ZIP, що збігається з metadata; окремий незалежний byte-audit усього ZIP не заявлено.

Server log має 45 рядків: по 11 `request_ready`, `segment_start`, `segment_complete` і `request_complete`, а потім один `inference_rejected` із класом `ValueError`. Усі завершені запити — EN→UK. Послідовність довжин джерела дорівнює `[13, 58, 82, 64, 51, 40, 42, 42, 41, 43, 42]`, а вхідних токенів — `[4, 17, 23, 18, 15, 13, 12, 10, 11, 10, 10]`. Це узгоджується з трьома частинами початкової нотатки та Q001–Q008 незмінного probe. Після помилки немає наступного `request_ready` або `segment_start`: за точним frozen worker відмова відбулася під час перевірки/кодування джерела, allowance або підготовки повних source spans, до наступного native inference.

Наступний очікуваний елемент послідовності — Q009, “The temperature fell from −3 to −12 degrees Celsius.”, 52 символи, SHA-256 `5a26ab68587dac1bc91ff2d60773deeaa0bd9a65847f022c98e1c7cf458c91df`. Це висновок зі frozen порядку та завершених запитів. Журнал не містить хешу відхиленого запиту, тексту винятку чи конкретного проблемного токена, тому сам знак мінуса ще не оголошено доведеною причиною.

Процес сервера був живим перед cleanup: `client_exit_status=1`, `alive_before_cleanup=true`, `server_wait_status=143`. Код 143 належить завершенню harness під час cleanup; він не доводить самовільний crash або нестачу пам'яті. Два direct smoke мають реальні короткі переклади EN→UK та UK→EN, але не замінюють повних 64 випадків, обох нотаток і довгих документів.

Усі 16 provenance-файлів оригінального reader мають ті самі розміри, SHA-256 і decoded payload, що й уже збережені точні байти ecbc record. Новий запис посилається на них без повторного копіювання 55 942 байтів. П'ять повних runtime/quality/structured outputs залишаються `NOT_PRODUCED`; мовне приймання — `NOT_REVIEWED`.

Для локалізації відмови опубліковано окремий tokenizer-only [run 47048006112](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47048006112), commit `421bdb28c61bb6aabb2434982d35774c99f6b0e7`. Стан на 06:22 UTC: `queued`. Він захоплює всю незмінну послідовність запитів із явно синтетичними identity responses та перевіряє справжні pinned SentencePiece assets і словники; реконструйований CT2 vocabulary визнається точним лише при збігу з фактичним converted inventory. Це `NO_INFERENCE` / `NOT_PERFORMED` для мовного review. Жодної виробничої зміни, послаблення захисту, DONE для широкого RES-09 чи дозволу на фінальний модельний пакет цей запис не створює.
