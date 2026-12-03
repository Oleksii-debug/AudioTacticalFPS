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
- Actual model inference and linguistic acceptance: `NOT_RUN` at this record.
  Original diagnostic run `47017061630` remains preserved. The active-pool
  alternative is run `47029565614`, source
  `ecbc12873332cf7e85e74fb38abcb243533bb2f5`, with an exact identical
  carr-library tree `89ee219ea711cf413b1962a7e5f2f4af00c688bc`.
  Only its workflow runner/evidence exposure changed. The pending model receipt
  points to this actual alternative run; it remains `NOT_REVIEWED`.
  These diagnostics remain separate from the synthetic contract results.
- Native Windows user/NVDA acceptance and final model bundle delivery:
  `NOT_RUN`.
- The earlier MADLAD technical completion remains a linguistic `FAIL`; it is
  not relabeled or substituted as proof for OPUS.

Do not promote this candidate or mark the broad translation requirement DONE
until exact-revision workflow results and independent full-corpus review are
recorded.
