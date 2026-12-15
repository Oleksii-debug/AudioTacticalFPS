# Structured document translation through the current service

## Behavior

The translation workspace now accepts an explicitly ordered selection of up to
32 current library documents, inclusive source-position ranges, or actual EPUB
chapters. Its catalog has bounded 50-book pages. Selected text remains available
as a separate editable source. Switching to editable text explicitly discards
the retained-source context and requires a new review.

The shared ReadingDesk adapter captures exact active revisions, retained asset
hashes, metadata, page order and source ranges. It revalidates the whole selection
after capture and again before each remote request. Captured text verification
flags are history only. Neither a translation nor its exported provenance grants
quotation authority.

The structure profile keeps paragraphs and blank lines. Explicit Markdown mode
also retains ATX heading levels and markers and fenced code without sending the
code as translatable text. The original UTF-8 bytes and line endings remain
unchanged. This profile does not claim arbitrary Word/PDF page-layout preservation
or complete Markdown interpretation.

## Existing provider and recovery owners

Plain Basic v2 and Advanced v3 jobs retain their released schemas 1 and 2.
Structured jobs use schema3 in the same state/translation namespace and current
TranslationService, provider gateway, credential vault and integer USD ledger.
Advanced jobs retain exact project/model/glossary receipts. Literal sections
have no remote request, reservation, operation identity or reported model.

Preview binds profile, text, structure, language inventory, pair, glossary, title
and reviewed budget. Queuing sends no text. An explicit Run uses the exact saved
job digest under its native job lock. Durable request intent precedes every
remote call; accepted chunks are saved before progress/cancellation. Uncertain
charges remain Attention and are not automatically retried.

Complete backup validates the exact historical sealed source pages and metadata
in addition to the pure job envelope. Historical revisions and archived libraries
remain valid recovery data. Restore preserves exact job bytes and offline export,
while original root/profile/ledger approvals cannot authorize new requests from
the restored copy. Provider credentials and billing ledgers are not in the backup.

## Exports

The existing create-only export produces original.txt, translated.txt, bilingual.txt,
an editable narration derivative and the final translation-provenance.json.
Structured jobs additionally export structured-translation.json and escaped
structured-bilingual.html. The original/source-context records, section order,
heading levels and hashes accompany the derivative. No original document is
overwritten. A final provenance manifest marks a completed export.

## CLI

The existing launcher adds the translation command. Configure/select a provider
through the current connection workflow; secrets are never command arguments.

    python -m carr_library translation --data-dir LIBRARY profiles
    python -m carr_library translation --data-dir LIBRARY languages --profile PROFILE
    python -m carr_library translation --data-dir LIBRARY preview --profile PROFILE --input SOURCE.md --markdown --source en --target uk --budget-micros 1000000
    python -m carr_library translation --data-dir LIBRARY inspect --job JOB
    python -m carr_library translation --data-dir LIBRARY read --job JOB --part structure
    python -m carr_library translation --data-dir LIBRARY export --job JOB --destination NEW_DIRECTORY

Language refresh additionally needs --refresh --allow-network and
--approve-profile with the inspected fingerprint. Queue uses the same reviewed
source options plus --approve-profile, --approve-preview and --approve-transfer.
Run needs --job, --allow-network and --approve-job-sha256. Reinspect a paused job
before an explicitly reviewed continuation; a stale digest cannot run.

Use --selection instead of --input for a UTF-8 array of ordered selection
objects. Each object supplies workspace, edition, kind and selected first/last
positions; topic and expected title are optional. The whole-document profile
starts at1 with no last position. A range requires both first and last. Chapter
means one actual EPUB reading chapter, with first equal to its ordinal.
The CLI binds an existing library read-only for source capture and never creates
or migrates a missing research database.

## Local Hy-MT3: terminology and keyboard route (UA/EN)

This route applies to the explicitly selected credential-free English/Ukrainian
Hy-MT3 profile, not to Google glossaries or to the Qwen adapter. Follow the
separate [Ukrainian setup guide](LOCAL_TRANSLATOR_SETUP_UK.txt) or
[English setup guide](LOCAL_TRANSLATOR_SETUP_EN.txt). Start the owned
translator, wait for Ready, choose its exact loopback endpoint and explicitly
fetch languages. Use en → uk or uk → en with zero remote reservation.

In the Translation dialog, select a document or enter the original text,
choose the paragraph/Markdown structure, and leave the optional background
empty when reviewing terms. Navigate by Tab/Shift+Tab; activate the named
buttons with Space. The terminology modal has separately named controls,
including a read-only exact fragment, not just its short list preview.

- **Review local terminology... / Переглянути локальну термінологію...**:
  choose a source fragment, read its entire exact text, enter an exact source
  phrase and the intended target phrase, then Add term / Додати термін.
  Choose a phrase that occurs only once within that fragment. For repeated
  ambiguous words, choose distinct longer source phrases when possible.
  The source phrase must be shorter than half the fragment; each phrase is
  limited to 160 UTF-8 bytes, one to eight nonoverlapping pairs per fragment,
  2048 UTF-8 bytes of serialized terminology per fragment. Do not enter a
  complete reference translation. Untranslatable literal fragments cannot
  receive terms.
- Review the list, remove incorrect entries or clear terms, then Accept
  terminology / Прийняти термінологію. Cancel discards the modal edits.
  Accepting terminology alone does not transmit text. A changed source,
  account or pair requires re-review or clearing the old selection.
- Preview / Переглянути shows the exact reviewed inventory and SHA-256.
  Translate / resume / Перекласти / продовжити asks for explicit approval
  of the selected local endpoint and digest. Zero remote reservation is
  required. Explicit background and terminology are separate modes.
- Stop or close the active job, inspect its saved state, and restart the
  owned runtime if it stopped. Saved jobs / Збережені завдання reopens the
  immutable approved source and terms. Resume only on the same permitted
  profile and inventory; do not retry an uncertain operation. A new review
  is required for changes. Export derivative / Експортувати похідну версію
  produces a new folder; compare the original and translation before use.

Terms are hints, not a guarantee of correct sense or inflection. Real production
wire evidence in run 48396647418 showed that even assisted translation can
confuse a seasonal inspection with inspection of a mechanical spring.
Do not declare linguistic quality accepted from successful HTTP or source
tests alone.

### CLI: exact reviewed terminology for a local document

Start with the configured profile ID (PROFILE) and its fingerprint (FP)
from `profiles`. If needed, approve the separate loopback inventory refresh.
The following commands are examples; substitute actual paths and digests.

    python -m carr_library translation --data-dir LIBRARY languages --profile PROFILE --refresh --allow-network --approve-profile FP
    python -m carr_library translation --data-dir LIBRARY preview --profile PROFILE --input SOURCE.md --markdown --source en --target uk --budget-micros 0 --list-fragments

Save a UTF-8 JSON object with exactly two fields: fragments_sha256 from
the listed inventory and terminology, an array of the same length and order as
fragments. Use null for untouched or literal fragments; use arrays of
[source phrase, target phrase] pairs for reviewed translatable fragments.
Do not copy the full target text into a phrase. Re-list after source changes.

    python -m carr_library translation --data-dir LIBRARY preview --profile PROFILE --input SOURCE.md --markdown --source en --target uk --budget-micros 0 --terminology-file TERMS.json
    python -m carr_library translation --data-dir LIBRARY queue --profile PROFILE --input SOURCE.md --markdown --source en --target uk --budget-micros 0 --terminology-file TERMS.json --approve-profile FP --approve-preview REVIEW_SHA256 --approve-transfer
    python -m carr_library translation --data-dir LIBRARY inspect --job JOB
    python -m carr_library translation --data-dir LIBRARY run --job JOB --allow-network --approve-job-sha256 JOB_SHA256
    python -m carr_library translation --data-dir LIBRARY read --job JOB --part terminology
    python -m carr_library translation --data-dir LIBRARY read --job JOB --part translation
    python -m carr_library translation --data-dir LIBRARY export --job JOB --destination NEW_DIRECTORY

The loopback permission flag is required even for local HTTP; it is not
permission for paid or external inference. Reinspect before continuing a
paused job. Swap en and uk for the reverse direction and review the new
inventory and approval, not the previous digest.

## Verification boundary

New tests exercise real SQLite sources, actual durable provider jobs with synthetic
transport, partial resume, strict schema/byte bounds, Basic/Advanced receipts,
current native handler workers, CLI isolation and complete backup/restore/rebackup.
The native wx probe selects an actual retained book through the source-picker
dialog and exports its structured derivative. Network answers remain synthetic;
real paid-provider quality and billing are separate owner-account acceptance.

These reconstructed source/tests are NOT_RUN locally while the executor is
unavailable. Required source, installed and Linux suites and the existing native
translation probe must execute on the integrated source. Source review alone is
not a PASS result. The original 17/53 dependency profiles are unchanged.
