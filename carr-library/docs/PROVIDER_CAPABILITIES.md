# Versioned provider capability records

## Scope and status

This implements the capability-record part of original V3-11. It describes the
installed client adapters and already discovered local voices. It adds no
provider, credential, network permission, model installation, voice discovery
or execution path.

Local focused validation on the receiver 9ca13cf1 source plus this new module:
**57 PASS, zero failures or skips**, Python 3.12.16. The first strict-wrapper
attempt ran zero tests because its physical child interpreter could not import
pytest; it remains an environment failure. The direct isolated-interpreter
pytest run then completed the entire module, with a retained JUnit report.
The executor also disconnected before an earlier attempted test-file write;
no execution result is claimed for that interrupted preparation.

Independent source composition with the actual audio owner PR #3680 at
dc07cd3ff14b9618ddb87d860fe7a4f6a7105da2 also passed all three complete
capability/audio/backend-UI modules: **150 PASS, zero failures or skips**.
The registry blob is e9edfa06fbf6a3599f4fd2c907a747b900206f0b and its test
source SHA256 is 6a1eb1510779f406335d89a287d29f1eae57eb08b25f5f75125ed30ac34409b9.
This confirms the real registered audio descriptions in a controlled source
composition. It does not execute a vendor or native UI, and it overlaps the
57 focused cases rather than adding 150 new independent scenarios.

The new source-only workflow reuses the established Plan7 API qualification
pattern and runs the complete new contracts plus existing gateway/controller/
locale modules on Windows and Linux. Current remote qualification and an
independent code review are **PENDING**. No D14 or whole-plan DONE claim is made.

## Public interface

The single module is **carr_library.provider_capabilities**.

| Call | Result |
| --- | --- |
| manifest_for(profile, capability, version=1) | Fresh JSON-compatible record for one capability of an exact, revalidated saved profile. |
| manifests_for_profile(profile, version=1) | Records in the profile's declared capability order. |
| supported_capabilities(version=1) | Names admitted by actual current provider definitions and described by this registry. Unknown newly registered capabilities refuse an incomplete catalog. |
| provider_capability_manifest(version=1) | General adapter/capability/local-or-remote inventory, without inventing user accounts or claiming service availability. Detailed limits require an actual profile. |
| voice_capability_record(voice, version=1) | The existing local engine's already discovered Voice declaration, without discovery or synthesis. |
| capability_record, profile_capabilities, profile_capability_records, SCHEMA | Compatibility names for the concurrently prepared preferences/settings callers; the same implementation and schema, not a second registry. |

Individual API/voice records use carr-provider-capability/1. The aggregate
inventory uses carr-provider-capability-registry/1. Version arguments require
the exact integer 1; booleans, floating-point values and unknown versions refuse.

An API record includes profile ID/fingerprint, provider/model, endpoint/scope,
actual typed request fields, operation routes, application-enforced limits,
exposed parameters, languages/voices, execution behavior, authorization, cost,
privacy, rights and evidence limits. It contains no credential value or opaque
credential reference. The request description names the actual validating
Python type. It is not a replacement JSON validator or an executable plan.

## Implemented adapter descriptions

| Adapter | Declared behavior and limits |
| --- | --- |
| OpenAI-compatible text | Actual chat route; generic text budget from MAX_REQUEST; local response/elapsed-time bounds from existing constants. Model/language availability remains unknown. Local JSON planning is a separate typed variant requiring LOCAL_ONLY, zero reservation and one call. |
| ElevenLabs TTS | Exact selected voice ID and model; requested MPEG media type. A bounded response is not represented as a verified codec, acoustic result or rights clearance. |
| ElevenLabs music | Current 3–600 second integer duration, 4100 character prompt ceiling and fixed instrumental option. This is the application's admitted request range, not a service availability or completion-time promise. |
| ElevenLabs sound effects | Current 1–30 second integer duration and bounded prompt. |
| Google Basic v2 | Fixed NMT route/model, explicit language-discovery operation, 5000 character chunks and current response budget. Code syntax does not imply provider language coverage. |
| Google Advanced v3 | Explicit project/location, exact language/translation routes, same-scope glossary restrictions and endpoint-bound OAuth expiry/renewal behavior. |
| Generic local LibreTranslate | Explicit numeric loopback, no credentials, zero reservation, approved directional language discovery and 5000 character chunks. A model label does not attest installed files. |
| Exact local Hy-MT3 background variant | Existing separate request type/route, English–Ukrainian directions, 16 KiB selected-text and 2 KiB background allowances. Generic local profiles do not acquire this route. |
| Local Qwen | Existing native protocol and fixed English–Ukrainian directions; rendered prompt UTF-8 bytes plus reserved special tokens determine admission. No incorrect generic 5000 character allowance is advertised. |
| Existing optional audio adapter | Only after its request type is registered and the profile is admitted, delegate provider_audio.audio_adapter_manifest() with schema carr-provider-audio-adapters/1. No copied transport or second audio wire schema. |
| Canonical retained remote transcription | Only after the dedicated ElevenLabs transcription profile is admitted, describe existing transcription_remote typed request, limits, review expiry and retention notice. Its worker, retained job and backup integration remain adapter-owned. No stt alias is inferred. |
| Existing local voices | Retain actual declared controls, languages, revision, availability reason and license notice. Shared text/PCM ceilings are upper bounds; the selected engine can impose a smaller segment limit. No implicit engine discovery or new rights claim. |

## Permission and evidence boundaries

A capability record never creates JobApproval. Default/project/task routing
must keep the exact saved profile fingerprint and request approval checks.
LOCAL_ONLY remains the default. Local translation requires its existing
LOCAL_ONLY execution approval; local JSON planning has additional strict
variant constraints. A hybrid project policy cannot silently widen those
execution permissions.

Records distinguish client cancellation from server job cancellation, durable
local operation identity from a server idempotency key, fully buffered responses
from streaming, and user-reviewed estimates from actual bills. There is no
automatic retry, paid fallback, provider polling or rate-limit scheduler in the
current gateway. An uncertain dispatched request retains its reservation for
explicit reconciliation.

The registry makes no free-price claim, universal language-count claim,
zero-retention promise, model-file attestation, live vendor acceptance or output
license guarantee. Loopback records leave the local service's own egress
behavior to its separate runtime admission.

The focused suite compares declared routes with the real typed gateway before
reservation, tests actual constructor boundary admission, and rejects wrong
capabilities/versions. It also checks passive operation, independent returned
records, exact-profile revalidation, private-reference omission, local voice
declarations and inventory closure. Registration-aware audio tests prove
refusal/omission when that gateway extension is absent and verify the actual
delegated record when present; they do not claim absent adapters were executed.

These checks do not execute a remote provider, paid request, neural model,
NVDA or an application installer. Optional owner integrations need their own
composed-source validation before broader acceptance.
