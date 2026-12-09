# Optional image text extraction

This adapter lets the user send one selected PNG or JPEG to a reviewed
OpenAI-compatible image-capable model. It is an optional API route. The existing
local OCR workflow remains available without enabling this connection.

## Ordinary use

Open **AI and API connections**, choose **Add profile**, and select
**OpenAI-compatible image text extraction (reviewed PNG/JPEG upload)**. Enter the
account name, exact endpoint and model, then choose a local numeric-loopback
service or a remote HTTPS provider. The model must support image input; the
application cannot attest a remote model's availability, languages or accuracy.

The profile has only the `ocr` capability. It participates in the same versioned
capability display and the same library/project defaults as the other accepted
providers. The default policy remains `LOCAL_ONLY`. A remote task needs an
explicit `APPROVED_REMOTE` or `HYBRID` selection plus fresh task consent. A saved
profile or default never grants data-transmission or spending permission.

Choose **Run a reviewed task**, or select the saved image-text default using
**Run a default task**. The first confirmation asks about the user's right to
process and transmit the selected image. Both this and the final data/cost
confirmation default to **No**. Select one permitted image, choose an image
detail value, enter the reviewed maximum cost estimate, and choose a new TXT
destination. The final review shows the exact profile, endpoint, model, task
mode, filename, media type, byte count, SHA256, detail, estimate and destination.

Only the selected immutable image snapshot is transmitted. Its complete bytes
include any embedded image metadata. The local pathname is not a request field;
the provider receives a data URI and a fixed text-extraction instruction. The
provider may retain submitted data according to its terms. Selecting or editing
a profile, displaying capabilities and declining either confirmation make no
provider request.

## Accepted data and response

The application accepts a single decoded PNG or JPEG, at most 8 MiB, 16 million
pixels and 8192 pixels on either side. It verifies and fully decodes the captured
bytes before consent. Truncated JPEG data, animation, mismatched type, invalid
image data and exceeded limits are refused locally. The selected file is read
once; later edits to that file do not change the approved request.

The wire route is one non-streaming `POST /chat/completions`, with the exact
selected model, one fixed instruction and one image. Client detail values are
`auto`, `low`, `high` and `original`; support for each value depends on the
selected model. The adapter does not provide external-image URLs, multi-image
requests, arbitrary tools, automatic retry or a provider fallback.

Only one complete assistant text choice is accepted. Partial, filtered, refused,
tool-bearing, ambiguous, malformed, oversized or secret-reflecting responses are
rejected. An explicitly completed empty text is valid and produces an empty TXT
file. Accepted text is saved atomically as UTF-8. The completion notice presents
up to 4000 characters as an **unverified** preview: check it against the original
image before using it. It does not create an approved quotation or citation.

The gateway keeps the same operation ledger, quota, cancellation, credential
binding and durable uncertainty semantics as the other accepted typed tasks.
No automatic request repeats after cancellation, an uncertain response or a
completed request whose output could not be published. If publication fails
after a result is complete, the message identifies its retained recovery file
and operation instead of inviting a second paid request. Costs in the receipt
are estimates; actual billing remains unknown.

## Qualification and dependencies

The canonical adapter is `provider_ocr.OcrRequest`; no alternate transcription,
voice-cloning, preference or capability registry is introduced. Its UI calls the
elected `ProviderPreferenceStore`/`TaskPolicy` and checks the original library
object, exact profile binding and current policy before review, after consent
and again in the worker. The existing Settings translation-destruction barrier
and the reviewed profile-import implementation are preserved by composition.

Source qualification covers real local image decoding and files, actual
production profile/policy/gateway/ledger behavior, both UI languages with
controlled widgets, and owned loopback TCP protocol and lifecycle tests. These
checks do not attest a vendor's OCR quality, actual charges, a paid API or a
native accessibility journey. Exact Windows/Linux CI and the already owned
combined keyboard/NVDA journey have their own primary receipts; their status
must be read from the PR/evidence, not inferred from source tests. Complete
backup result production is owned by the shared inert-result integration and
must preserve the accepted raw response separately from the TXT derivative.

The optional academic-information route is already supplied by the existing
acquisition service: explicitly selected Crossref, Unpaywall, Europe PMC or
OpenAlex metadata lookup, separate download approval and source provenance.
This image adapter does not add another research provider or widen acquisition
permissions.

## Primary API references

- [OpenAI image and vision input guide](https://platform.openai.com/docs/guides/images-vision)
- [OpenAI Chat Completions reference](https://platform.openai.com/docs/api-reference/chat/create)

The application limits above are its enforced contract, not claims about the
maximum capability, price, retention policy or accuracy of every compatible
service.
