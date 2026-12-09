# Provider defaults and explicit task modes

Open Settings → AI and API connections → Capability defaults. Select a saved
account separately for text, speech, recognition, music, sound effects,
translation, image text or cloning, then save. Each selection retains the exact
profile ID and fingerprint. Renaming, changing or removing that account requires
another explicit review; the first remaining account is never substituted.

The initial mode is LOCAL ONLY. APPROVED REMOTE admits only the selected remote
account. HYBRID admits the explicitly selected local or remote account; it is
not an automatic routing or fallback policy. Each task still needs its exact
data, model, account and integer budget reviewed. The task-mode dropdown and an
explicit account selection override the saved choices only for that task.
Cancelled dialogs, capability inspection and saved defaults send no requests.

Translation preview binds the chosen mode along with the exact source, language
pair, profile, glossary, background and budget. A changed mode requires a new
preview. Saved translation jobs retain their original approved mode; a later
library default cannot grant an old job new permission. Missing or uncertain
operations retain the existing no-repeat rule.

`api-preferences.json` is a strict, bounded, non-secret complete-backup sidecar.
It contains only the schema version, the library scope fingerprint, selected
mode and per-capability account ID/fingerprint. A copied, moved or restored
library preserves those original bytes for inspection but uses LOCAL ONLY and
no default account until the user saves fresh choices in that library. The
backup carries no credential, provider ledger or live task authorization.

Settings publication shares the ordinary library writer lock and uses an
expected-state check. If another window changes defaults or an account changes
after the dialog opened, saving is refused without replacing the current file.
Invalid, oversized or linked files are refused; they do not activate remote
requests. Disk/publication failures retain the previous value or clearly report
the already-published value and synchronization warning.

## Українською

Відкрийте «Налаштування» → «Підключення ШІ та API» → «Типові підключення».
Для кожної можливості можна вибрати окремий збережений обліковий запис або
залишити «Без типового підключення». Кнопка «Зберегти типові налаштування»
зберігає вибір. «Скасувати» та Escape залишають налаштування без змін.

«ЛИШЕ ЛОКАЛЬНО» забороняє зовнішній запит. «ДОЗВОЛЕНИЙ ЗОВНІШНІЙ» працює
лише з явно вибраною зовнішньою службою. «ЗМІШАНИЙ» дозволяє явно вибрану
локальну або зовнішню службу; автоматичної підміни постачальника немає.
Типове підключення не є дозволом на передавання даних. Перед кожним завданням
потрібно перевірити й погодити його точний вміст, обліковий запис і бюджет.

Після відновлення копії старі налаштування доступні як історія, але зовнішній
режим і типові підключення не активуються. Для нового завдання знову виберіть
потрібний обліковий запис. Ключі та попередні дозволи на запити не відновлюються.

## Qualification boundary

Focused source suites execute real profile files, atomic publication, complete
backup/restore, durable translation checkpoints and actual UI event handlers
with controlled widget presentation. Owned numeric-loopback fixtures validate
HTTP behavior without external providers. Native Windows/NVDA acceptance is a
separate retained workflow. No synthetic source test establishes vendor model
quality, current pricing, a paid service result or final installer acceptance.
