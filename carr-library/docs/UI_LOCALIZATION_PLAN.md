# English default and Ukrainian/Slovak UI localization plan

## Scope and present status

This is the finite delivery plan required by UNIVERSAL_SCOPE_V3_AUDIO_AGENT, V3-10, and the UI/menu/help dimension of FINALIZATION V3-15. It does not add a second language catalogue, translation service or desktop framework.

The current desktop presents English menus, prompts and status text. Its native controls, command registry, progress owner and existing workbench/service boundaries remain authoritative. Ukrainian and Slovak interface translations are planned work; neither translated catalogues nor native-speaker/NVDA qualification are claimed by this document. English interface availability also does not establish manual Windows 11/NVDA acceptance.

| Interface locale | Current state | Required delivery evidence |
| --- | --- | --- |
| English (`en`) | Existing default interface; source and automated native evidence are recorded by their exact tested build | Complete message inventory, automated label/command coverage and separate manual keyboard/NVDA record |
| Ukrainian (`uk`) | Localization plan recorded; translated UI not qualified | Reviewed catalogue, native layout/accelerator checks, independent language review and manual Windows/NVDA record |
| Slovak (`sk`) | Localization plan recorded; translated UI not qualified | Reviewed catalogue, native layout/accelerator checks, independent language review and manual Windows/NVDA record |

These are interface locale identifiers only. They do not assign locale IDs to the canonical 135 target entries, establish a voice/OCR/translation model mapping or claim language quality. The existing language-qualification catalogue retains its original labels, stable entry IDs and evidence boundaries.

## Preserve the existing application

Localization changes presentation through the current wx desktop and native dialogs. It must preserve command IDs, handler ownership, the single desktop executor, resource leases, cancellation, save/recovery behavior and all service permission checks. It must not create another GUI, catalogue, command dispatcher, database or remote translation path.

Keep stored schemas, enum values, provider operation IDs, hashes, source offsets, citations, update metadata and export contracts language-neutral. Display text is separate from these identities. Never translate or normalize user source text, imported bibliographic values, reference samples, file names or saved evidence as a side effect of choosing an interface language.

Canonical language labels are source evidence. A translated display alias may supplement one; it must not rename its stable record or silently replace the original source label. A missing runtime/model stays unavailable regardless of the interface locale.

## Finite coverage inventory

Freeze an inventory against an exact source commit before a locale is called complete. Every message receives a stable presentation key, its owning module, placeholders, context, control type, visibility condition and review state. Record totals from the actual extraction/review; do not estimate coverage percentages from the number of files.

| Surface | Existing owner to retain | Inventory and acceptance items |
| --- | --- | --- |
| Main navigation and library changes | `ui/desktop_app.py`, native menu/keyboard registry, existing library services | Menu text, accelerators, open/create/restore prompts, busy/cancel/error state, unsaved-work confirmation and selection/focus after completion |
| Reading and source review | Existing reader, edit/review and navigation panels | Source versus derived-copy labels, quotation/review states, page/segment movement, current selection and read-only explanations |
| Search and semantic indexing | Existing search dialogs, desktop query jobs and corpus service | Scope/filter names, explicit build/resume/cancel actions, missing/partial/stale index states, bounded-result messages and provenance |
| OCR and selected conversion | Existing OCR language/preset manager, conversion dialogs and owned workers | Explicit model availability, manual/automatic options, confidence/uncertainty descriptions, review-required output and native-converter failure context |
| Voices, recording and Studio | Existing voice registry, Engine Settings, recording and Studio dialogs | Device/capability labels, consent/reference review, saved/bound/revoked profile states, preview/render/export and cancellation |
| Translation, transcription and optional services | Existing provider gateway and connection/workstation dialogs | Selected account/provider, exact external action and budget/consent, token renewal failures, local exports and no-automatic-retry explanations |
| Academic and bibliography tools | Existing bibliography/CSL/Word workbenches and their borrowed workers | Citation/style labels, fresh selection and review confirmation, unsafe-position refusal, preview/commit and export dialogs |
| Backup, recovery and updates | Existing backup/sync dialogs and managed update controller | Included/excluded data, trust-code review, verified restore destination, update source/consent, rollback/repair and preserved-user-data status |
| Help, progress and errors | Existing Help/About/Licenses, progress settings and structured operation status | Accessible names/values, busy versus measured progress, failure/cancel/recovery text, shortcuts, notices and help links |

The inventory includes modeless child windows, context menus, default and destructive buttons, validation errors, empty states, keyboard-query responses and dynamically assembled status text. An untranslated hidden error path counts as uncovered. Upstream diagnostic text may remain verbatim inside clearly localized context; it is not rewritten into an invented translated error.

## Catalogue and formatting contract

Use a small presentation adapter over the already shipped Python/wx capabilities after reviewing the existing call sites. No new UI framework or network service is required by this plan. Catalogue data must remain inert: no executable expressions, dynamic imports or file/network authority.

Retain English as the initial default. A later locale selector must be an explicit user setting, separate from document language, OCR candidates, voice language and provider target language. Do not infer an interface change from a document, installed voice or imported profile.

Translate complete messages with named placeholders. A catalogue entry must preserve the required placeholder names and types; paths, counts and service values are interpolated as data after lookup. Use the reviewed locale's plural/number/date presentation rules without changing persisted values. Preserve Unicode input and avoid concatenating translated sentence fragments.

Keep user-defined shortcuts and command IDs unchanged. Review displayed menu accelerators independently per locale and per menu; copying English accelerator positions is not an acceptance check. Native accessible names, visible labels, keyboard help and query-current-operation text must identify the same action.

Allow layouts to accommodate longer labels through the existing sizers/wrapping and native control semantics. Avoid fixed-width truncation of confirmation text, credentials/consent context, current focus or recovery choices. A locale change must not close an active operation or discard a draft. If applying a locale requires reopening the application, use the existing save/close path and explain the requirement before the user agrees.

Missing messages may visibly fall back to the existing English text while the locale is marked partial. Missing catalogue data must not block saving, reading, export, recovery or access to user-owned work. An incomplete locale cannot be advertised as fully translated or qualified.

## Delivery sequence

1. **Inventory the exact build.** Review source literals and dynamic message construction in the existing owners above, then reconcile the inventory with actually reachable menus, dialogs and error paths. Preserve stable command bindings and distinguish presentation text from stored protocol values.
2. **Review terminology and context.** Prepare separate Ukrainian and Slovak glossaries for library/source/revision, reading copy, quotation review, voice/reference/profile, recording/rendering, backup/restore and signed updates. Independent language reviewers resolve ambiguous terms in their actual dialogs. A model-generated translation alone is not a language-review receipt.
3. **Add inert catalogues through the current UI.** Keep English default behavior, share presentation keys across repeated actions and retain explicit parameter/placeholder contracts. Introduce the user preference through the existing typed settings and backup owner; define its migration/default behavior before changing storage.
4. **Execute automated structural and native checks.** Exercise catalogue loading, missing/invalid entries, placeholders/plurals, translated errors, accelerator collisions, focus restoration, long labels and the same command/permission/cancel boundaries. Record exact source, catalogue and installed-package identities. Synthetic tests prove only the behavior they actually execute.
5. **Run independent language and physical accessibility review.** On the declared Windows 11/NVDA profile, use the real keyboard and intended audio devices for the required workflows. Record spoken names, focus order, shortcuts, errors, consent, save/cancel/restore and progress behavior in each locale. Retain failures and unsupported paths.
6. **Publish per-locale qualification states.** Update the existing UI/menu/help capability evidence only after the corresponding catalogue and runtime reviews pass. Keep voice/OCR/ASR quality, private engines, distribution rights and other language dimensions separate.

These are implementation and acceptance stages, not promises of dates, reviewer availability or runtime success. The broader 135-language qualification remains the last expansion stage defined by FINALIZATION.

## Required review scenarios

For each locale, the review pack must cover opening a populated library and a damaged library, searching/building/resuming an index, editing a reading copy without altering its source, saving and cancelling work, OCR language/model absence, recording/rendering and silent progress, optional-network default-No consent, Word citation refusal/commit, complete backup/restore into a new destination, update failure/recovery and application close with unsaved work.

Exercise ordinary and failure states, not only the main menu. A manual record names the exact build, catalogue digest, Windows/NVDA versions, tested device profile, workflow, actual spoken/visible result, reviewer and remaining defect. If physical review or a qualified language reviewer is unavailable, the relevant state stays NOT_RUN or WAITING_INPUT; automated control traversal cannot replace that evidence.

## Evidence and references

- [UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md](UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md), V3-10: English default with a Ukrainian/Slovak localization plan and actual native accessibility acceptance.
- [UNIVERSAL_SCOPE_V3_FINALIZATION.md](UNIVERSAL_SCOPE_V3_FINALIZATION.md), V3-15 and current engineering decisions: independent language-capability dimensions and exact-source evidence.
- [language_qualification.md](language_qualification.md): the existing canonical catalogue, stable identities and qualification records.
- [acceptance.md](acceptance.md): required installed/native acceptance and the distinction between a tested preview and a distributable platform.

This plan changes no production UI, locale setting, language catalogue, model selection, schema or qualification result.
