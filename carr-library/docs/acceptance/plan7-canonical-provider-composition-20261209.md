# Plan 7 canonical provider composition

This is the original D14/D15 completion work, not a separate definition of a
smaller completed plan. Whole-plan acceptance remains tied to the common product
candidate and the existing D03/D11 release routes.

## Adapter ownership

The accepted #3680 implementation remains the single owner of transcription and
voice registration: `ProviderAudioRequest`, `transcription`, `voice_cloning`,
the existing typed PCM WAV bounds, the existing explicit rights confirmation,
and the existing multipart transport. Its qualified source, loopback and native
tests are retained. The #3682 `stt` and `voice_clone` implementations address the
same protocols and are superseded in this composition. The distinct selected
image OCR adapter and its complete image, approval and wire assertions remain.

The versioned capability catalogue is the #3686 implementation with canonical
audio and OCR reconciliation b0ab3f2e689b124577c5d7e23e92d753c67635d6.
Its 57 original and 29 added capability/mode cases passed on the reconstructed
canonical provider source. There are eight default capability keys, including
`transcription` and `voice_cloning`; no second alias is introduced.

The explicit task mode flows through the normal canonical audio dialog and
gateway. LOCAL_ONLY refuses a remote route before task prompts, credentials,
ledger reservation or dispatch. APPROVED_REMOTE and HYBRID retain exact selected
account identity; HYBRID does not authorize an automatic fallback.

## Preserved failures and correction scope

Published checkpoint 42a611304d8ec664d86097041a0f35d48884827a is not the final
canonical composition. Its source workflow 48330821555 failed on both operating
systems at evidence-directory creation: the directory name and output paths did
not agree. Consequently dependencies were not acquired, required tests did not
run, and no primary artifact was uploaded. It remains FAIL. The successor uses
one output directory consistently, records the source inventory before execution,
and requires every selected module and an unchanged source inventory afterward.

The first local composed cohort exposed three failures in two old transport
fixtures whose SimpleNamespace profiles omitted the newly inspected capabilities
field. The fixtures now explicitly describe their existing LLM/translation
capability. Their HTTP framing, response limits, failure and settlement assertions
are unchanged. Both complete affected modules passed after this correction.

The earlier #3682 fake transport expected a JSON Content-Type in gateway headers.
The canonical transport owns that header; the fake was aligned with that boundary
while the real HTTP loopback assertion of the exact transmitted header remains.
The subsequent canonical audio/OCR/UI cohort passed all 142 cases.

All results above are scoped source or controlled-loopback evidence. Live vendor
accounts, paid services, final application build/install and manual listening are
not claimed. Native preferences and the final full-plan composition have separate
exact-source acceptance receipts.
