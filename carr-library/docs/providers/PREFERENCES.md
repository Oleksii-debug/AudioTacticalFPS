# Provider defaults and explicit task modes

Connection preferences save non-secret choices for this library or the current
workspace. A workspace uses its own settings; it does not inherit another
workspace's defaults. New scopes start in `LOCAL_ONLY`.

The existing Settings > AI/API connections window exposes **Connection
preferences**, **Run a default task**, **Review restored choices**, and
**Adapter capabilities**. The first action selects the scope, network mode,
allowed exact accounts and default account for each supported task. Each saved
account is pinned by its current identifier and fingerprint. Renamed,
reconfigured, removed or reconnected accounts require another explicit choice;
there is no automatic replacement or provider fallback.

`APPROVED_REMOTE` and `HYBRID` are selection modes, not data-transfer or spending
permission. A task override binds one exact current account and takes precedence
for that task without changing the saved preferences. The existing final
exact-data, rights and budget confirmation remains default No. Opening settings,
changing defaults and reviewing capability manifests do not contact providers or
read credentials. Actual transcription and voice-cloning tasks retain the
canonical typed audio adapter and existing gateway.

The ordinary Translation window also reads these choices. It selects the exact
workspace default and exposes **Task network mode**. A saved `LOCAL_ONLY` mode
blocks a remote translation until the user explicitly chooses a task mode; a
text-transfer approval does not change it. The selected-account handoff from
Settings still waits for the actual Settings destruction event before opening
Translation. Child destruction events cannot release it.

Every typed request checks the same reviewed preference snapshot, selected
profile and original library before review, after consent, in its queued worker,
and through the existing gateway cancellation observations before dispatch or
upload. A settings mutation at the first cancellation observation after a durable
review is refused before a transport call. Task review records retain metadata,
request hashes, reservation limits and the passive capability manifest; they do
not contain original text, credentials, actual billing claims or portable
execution authority.

## Restored choices

Complete backups retain the exact non-secret preference record. A different
restored library cannot execute those choices until explicit review and rebind.
**Review restored choices** shows every retained scope, starts each new mode at
`LOCAL_ONLY`, starts allowed accounts unselected, and requires choosing current
reconnected accounts or explicitly clearing retained defaults. Both opening and
final application confirmations default to No. Cancel, keep unchanged, stale
source bytes, changed profiles or a replaced library preserve the retained file.
No old profile, credential, budget reservation or task approval is restored.
The transfer backend and same-path distinction are documented in
[PREFERENCE_RECOVERY.md](PREFERENCE_RECOVERY.md).

## Qualification

The local integrated source qualification covers 20 complete modules and 566
passing cases with zero skips. Nineteen modules run offline; the existing four
owned numeric-loopback audio cases run through the strict explicit allowlist.
The first attempt accidentally used offline mode for that loopback module;
its blocked socket-setup failure is preserved alongside the corrected invocation
and unchanged production source hash map. Primary results and full logs are in
[the qualification record](../acceptance/res14-provider-preferences-20261209/result.json).

The branch workflow requires the same whole modules on Windows and Linux,
records the exact commit and source bytes, and never accepts skipped tests.
Native Windows keyboard/NVDA mode/default/override/restoration qualification is
pending in the existing combined Plan 7 provider journey. This source result
does not claim native UI completion, external provider execution, model quality,
application build/install, or whole Plan 7 completion.
