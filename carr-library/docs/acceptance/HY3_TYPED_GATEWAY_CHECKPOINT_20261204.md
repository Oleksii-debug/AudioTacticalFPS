# Hy3 typed machine-draft gateway checkpoint

This source-only component is based on application 75ffb29717a42551e1d248a17be595ac572446fc and follows the immutable reading-copy handoff 88a654dab677a8b91b4dcb62ed0404ec771325c8. It is not an application release or a completed runtime integration.

## Fixed protocol and original evidence

The new installed package module translation_hymt3_protocol.py is byte-identical to qualified protocol blob 375ecceec345453044854d9f1b2d4bb77edb58f8. The complete 20-method test body is retained; only its import is changed to the installed package. The official source-only prompt, two routes, integer token vector, explicit recipe, model alias, 1280/768 token limits and all original special-token refusals remain exact.

Actual native proof aace423abba72883729b5e40e272dc8a8e1c77d1 admits the fixed runtime/model/ownership/protocol observations. General unattended translation remains refused. A valid wire receipt establishes a machine draft, not accuracy, quotation authority or human approval.

## Typed gateway boundary

HyMT3TranslationRequest is distinct from every old request family. Its logical fingerprint binds the exact profile, original source and pair, protocol and recipe, tokenizer request and exact runtime-registration digest. ProviderProfile keeps its original eight fields. Every old request fingerprint and wire path stays in its original branch.

The Hy3 profile has one fixed credential-free numeric loopback origin and model alias. The text operation requires an internal GatewayContext from the future owned runtime scope and a durable original-retention callback. This context does not itself prove runtime admission. The runtime owner must create it only after whole-file/model/loaded-role verification, must keep its checkpoint live through the two requests, and must invalidate it on scope exit. The forthcoming service/runtime checkpoint will supply that owner; no persisted state or user URL can construct the callback.

One existing provider-ledger guard and one reservation cover tokenize and completion. The original first exchange and exact derived second request are retained before the second send. Sent incomplete work becomes uncertain, and a second attempt at the same operation cannot replay it. Retention and ledger failures retain the first error. No credentials are acquired by this family.

The language operation is explicitly a shipped adapter declaration for EN/UK machine drafts. It does not discover a server, start a model or claim all vendor languages are qualified. Existing provider language families are unchanged.

## Exact private-byte accounting

Original request/response bodies use canonical base64 with exact byte count and SHA-256. Invalid UTF-8 is retained without replacement decoding. Each accepted response remains capped at 1 MiB. The current transport already probes at most one byte beyond that allowance to detect an oversized body; the new journal can preserve that rejected 1,048,577-byte observation, but can never admit it as a complete response. No request, inference or accepted-response budget is raised.

The canonical journal, including runtime path/name, source digest, full observed token-control projection, four base64 bodies, their lengths/hashes, phase and a bounded failure type, is capped at 4 MiB. Error text and stacks are not added. Requests are still admitted below the existing 512 KiB transport cap, and the fixed protocol makes them much smaller: source plain text is at most 16 KiB before JSON escaping; the second body has at most 1280 integer IDs. The two bounded response base64 bodies require at most 2 * 4 * ceil(1,048,577 / 3) ASCII bytes. The actual encoder measures the complete journal before every retention.

padded_journal returns exactly two fields, wire and padding. Zero padding has length 4 MiB minus the actual canonical journal length. Therefore the canonical wrapper is exactly 4 MiB + 22 ASCII envelope bytes for every admitted journal. The padding never enters source text, tokenize content, the completion vector or editor output. Actual JSON file writes in the source fixture verify the invariant across every exchange phase.

The forthcoming TranslationStore integration must put this wrapper inside the existing pending intent before any send, using its current locked atomic publication and unchanged 64 MiB per-job and snapshot accounting. This checkpoint supplies the exact bounded representation and gateway sequencing; it does not yet claim that service integration has happened. It cannot guarantee physical-disk availability. Failed storage must remain an original failure and must prevent the next request.

## Transport and cancellation

The existing address-pinned, no-proxy/no-redirect DirectTransport remains the HTTP owner. The new family admits only POST /tokenize and POST /completion and uses the fixed 180-second absolute deadline; old families keep their original limits. It records only entity bytes actually returned by HTTPResponse, including a bounded incomplete-read partial. No unread socket bytes are claimed.

For this new family, body retention and response/connection close preserve the first error. A late Stop retains observed completion bytes but does not produce a completed ledger claim. The actual process-family owner, input-handle retention, resource reservation, application lease and post-settlement loaded-role validation are still to be wired and reviewed.

Chunk planning uses a conservative 512-byte source-segment allowance, preserving every original code point and boundary whitespace. It is not a token-count substitute: actual native tokenization must still admit the complete vector before completion. The actual corpus's maximum observed input/output counts were 95/75, so the protocol's 1280/768 caps do not establish long-chunk performance or long-book accuracy. The 180-second request limit stays fixed.

## Source contracts and execution scope

The whole retained protocol module has 20 methods. The new gateway module has 16 methods and 23 declared pytest cases, using a real SQLite ledger and bounded private JSON files with explicitly inert transport/context fixtures. Cases cover one-operation/two-wire accounting, exact durable ordering, malformed UTF-8, partial bodies, lost/mutated observations, callback and ledger secondary failures, Stop, no replay, wrong source/runtime approval, static language declarations, padding/base64 bounds, the existing rejected over-limit byte and exact source preservation.

All source execution is NOT_RUN. There is no model download, native process, application build/install, workflow or ref in this checkpoint. Service state, runtime owner, setup/registration and their complete source contracts remain separate required work before product use.
