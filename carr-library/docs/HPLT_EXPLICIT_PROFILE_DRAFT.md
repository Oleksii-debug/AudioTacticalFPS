# Explicit HPLT profile and durable translation path

This source-only integration draft is based on canonical72a686e47a7791d1a7b088eedbc5cccadc862749. In particular it preserves providers.py blob61e4569c3f7dd51cedafe1efd1fb0cca9a5cf6ee's exact approval and integer-reservation admission. It does not replace that file with the older qualification prototype.

## Behavior

The new explicitly selected provider is hplt-local-translation and its only model alias is hplt-v2-opus-en-uk-ct2-float32-1. It supports only explicit en→uk and uk→en directions, without automatic language detection, glossary, credentials, remote money reservation or fallback to another provider. Local endpoints retain the existing explicit numeric loopback origin validation and no redirects/proxies/automatic retries.

The actual HPLT text request has the same q/source/target/format fields used by the independently frozen model qualification. It sends no instructions, references or corpus-specific hints. Its distinct typed request includes the exact protocol, route and body in new approvals. Existing Google, LibreTranslate and Qwen profile/request fingerprints remain unchanged; a golden historical LibreTranslate profile/request fixture guards that boundary.

The real gateway, local transport, ledger, selected-source structure, pause/reopen, unresolved-request refusal and exports remain shared. HPLT receives its own durable job version6 and language-cache version5; the previous versions retain their meanings and cannot be reinterpreted as HPLT. Complete-backup validation uses the same extended pure validators and historical source checks. Restoration retains inspectable translation history without restoring connection permission or provider ledger authority.

The settings dialog adds the HPLT choice after every existing choice, preserving their indices and selected profiles. The model alias is fixed and the endpoint field starts empty, requiring the user to supply the actual selected runtime origin. English and Ukrainian captions are supplied. The translation dialog offers the two explicit directions without an automatic-detection entry. Opening either dialog starts no server, requests no model and sends no user text.

## Qualification boundary

This draft does not install or register a runtime. A local API declaration alone does not prove model bytes or linguistic quality; retained exports continue to state that limitation. There is no automatically selected/default HPLT connection, and no existing choice is replaced.

Actual model qualification remains on exact272a99082b3487ef4a8724b039acf0cc98dbda85 with immutable control dd4ec4e9dde3db27dff61e92b9b18077c776206f, unchanged64 corpus plus separate16 holdout. This integration draft is not substituted into that frozen model run. If those outputs qualify, the installed setup/start path must bind the observed conversion files and exact runtime closure under the existing owned input/process lifetime; no converted artifact hash is invented here. The model/API request semantics remain the same.

## Meaningful source coverage

The new offline module tests explicit family/endpoint/credential admission, historical request hash preservation, exact literal wire contents, only the two directions, strict catalog/response handling, protocol-bound approvals, rejection before reservation and profile persistence without altering existing selections.

The new loopback module uses real DirectTransport, gateway and durable application service against an explicitly synthetic HTTP echo. It checks actual pause/reopen without replay, original and structured exports, distinct job/cache versions, cancellation retaining unresolved intent, rejected response without fallback, and complete backup/restore with read-only historical exports.

The existing complete bilingual settings and translation-dialog modules are extended to exercise the actual HPLT form and handlers. Their widget fixture remains presentation-only; it does not claim native Windows or model execution.

All new parsing and source tests are NOT_RUN while the executor is unavailable. Model quality, installed setup and native UI remain separately unqualified. No branch, workflow, application build or installation is part of this draft.
