# Canonical provider history: completed source acceptance

## Accepted source and public identity

**PASS for the scoped source implementation and explicit compatibility carry.**
The public passive-read/reconciliation correction is
`192e587e3f002e79bdf897b13b9681462e502476`, a normal child of
`fdb599e41236663369052d045730e0eb0c3d2467`. Its full tree
`161b065a9066d881f4a3cbcb50375640008c061e` equals the tested local
`a83ea8e6170b0543c28042abe4f264e9f699b25a`. Primary GitHub commit
metadata and all four public postimages were independently read back.

There is one `ProviderHistory` and one `provider_job_backup` producer under
`state/provider-jobs`. The ordinary Connections controller and the bounded
plan runner use that same response-retention boundary. This review does not
introduce or elect the separate historical `provider-results` store.

## Corrected passive inspection and reconciliation

Constructing History or reading its rows does not create, initialize or migrate
the live ledger. An existing original ledger is read through an existing-only,
read-only connection with identity revalidation. A fresh or restored history
therefore remains byte-identical and does not create `api-operations.sqlite`.
Only an explicit write path initializes a writer.

Explicit no-charge reconciliation checks the original ledger file identity and
the retained operation's job, request hash, estimate and approval digest inside
the existing operation lock and `BEGIN IMMEDIATE` transaction, before changing
state. The coherent integrated interface is `expected_binding` together with
`expected_ledger_identity`; the earlier alternative keyword API must not be
overlaid on this source. Previously corrected actual-currency display and
post-confirmation library-root checks are inherited from fdb.

The complete primary nine-module source gate passed **122 cases, zero failures
and zero skips**. All 500 recorded source hashes match the immutable tested
commit and stayed unchanged. The original 19-case binding donor remains exact
Git blob `1c7dd5db0b2cd227a4d82b041eccd42b3c48cbd3`; four additional direct
cases cover passive fresh/restored reads, no optional-table migration and a
binding change injected after the actual operation lock. The 25 finite-job and
11 backup cases are included in 122, not added a second time.

Primary log SHA256:
`76d3fd4054b2f4cd72013ed65e94708711f83ce894dd801a5f923622b89a5d9c`.
The earlier missing-binding/passive-read failures remain failures at their
original sources. The adjacent machine review records all module counts and
source comparisons.

## Retained results and source carry

The existing one-file media donor
`5eb39207918db302b6271907fe20a38b2128a726` passed all **14 cases** against
fdb's identical local tree `b44d590ae0b417a16ae5ad2471ecf8928e9ae70b`.
These are five finite-plan media roundtrips, five actual ordinary-controller
routes, three completed-response/publication failures and one real child exit77
backup chain. All 596 materialized files remained unchanged: 595 match that
Git tree and the one donor module matches blob
`98d70c10aa282c1035c95074a8440149d0df5f86`.

The source evidence binds exact raw JSON separately from decoded output,
including legitimate empty OCR/transcription text. It retains immutable
selected inputs, profile/model/request provenance, unknown billing and any
already completed response when later publication fails. Full backup,
independent restore, rebackup and a second restore preserve the interrupted
reserved operation without creating live authority or sending another request.
The original eight-pass/six-failure media baseline remains separate.

The complete raw/derived renderer, retained-response/artifact/recovery methods,
original-ledger RESERVED snapshot hook and eight typed/controller/backup modules
are unchanged from fdb to 192e's identical a83 tree. The changed lazy-reader and
atomic reconciliation paths have the separate 122-case source proof above.
This explicitly carries the 14-case result; it does not claim that those 14
cases were rerun at 192e. The old constructor's later creation of a ledger in
the earlier media fixture is not itself passive-read evidence.

Primary media log SHA256:
`b7962e06b53300b00e6d7833893d0cc0466227c1ec3d54284d6d18b16ebd7adb`.
Primary media JUnit SHA256:
`4e81cbd03f2eefc540d3332362bbc6226b6dae1c2525ffe0e4e4ae14b021a636`.

## Completion boundary

This accepts the canonical source components. The final common receive still
needs the already owned preferences, closed B component and existing native
journeys. The restored native plan fixture must observe the current immediate
pre-consent refusal when no original accounts exist; it must not restore old
authority merely to reach the superseded pair of approval dialogs. The existing
fresh 2/2 completion-speech correction remains required. Actual keyboard/NVDA
acceptance, vendor/model quality, final installation and whole Plan 7 completion
are not inferred from these source results.

## Primary sources

- [Public correction](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/192e587e3f002e79bdf897b13b9681462e502476).
- [Existing implementation PR](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3707).
- [Primary media result](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3635#issuecomment-7557307381).
- [Independent complete source/media review](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3682#issuecomment-7557555665).
- [Public correction readback](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3707#issuecomment-7557501163).
