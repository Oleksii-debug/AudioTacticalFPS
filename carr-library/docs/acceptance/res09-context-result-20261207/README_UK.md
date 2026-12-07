# RES-09 — фактична контекстна інференція Hy-MT3, 2026-12-07

SWARM_LANE_KEY: RES-09 / independent acceptance of explicit context.
CLAIM_SCOPE: separate evidence directory only; no changes to #2857 or #2844, canonical translator, workflow or runtime.
UPSTREAM_IDENTITY: 977b03516ba5768e53f21ab60e86b7954ea67360; executed candidate 895f5cfc0a6f2c5a14cb51e1cfa63f9bf49aace4; canonical source c03bda07538abcb40fefd5f7d52c33bffacfab98.
PURPOSE: record the actual diagnostic result and prevent an unbound context from being promoted into a durable translation approval.

## DONE: actual diagnostic
- Run [47721917567](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47721917567), job 146311276976, SUCCESS, 16 model responses, 8 source/context pairs, 4 per direction.
- [Original artifact 16017859824](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47721917567/artifacts/16017859824), SHA-256 5bacc498ef299c65c8a6fa2efc663b817c6ba39954900bb4258c9d27d62c4daf, 7839 bytes. The local replay independently matches this digest and 10 ZIP entries/CRC; all 16 source, HTTP request, message and raw response hashes plus decoded text match. Rendered prompt bytes are not retained, hence their hashes cannot be independently recomputed.
- 5/5 component hash records before and after generation match the pinned canonical source-lock. Model bytes 8725748608, SHA-256 f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849; native archive llama.cpp b12774. Both model and runtime license file hash records match. This is CI-runner hashing, not a local rehash of the model or an independent legal license text review.
- 24 distinct owned outbound block rules, active inventory before and after, cleanup PASS; order of firewall program inventory changed but its members did not. No network packet capture or independent egress attempt.
- 7 source controller tests passed on Windows. Local independent verifier: 4 unittest methods PASS, 32 rejected negative mutations across archive, wire, assets and firewall.

## DONE: scoped AI linguistic comparison, not human acceptance
Q004 EN→UK: “Весна проламалася навесні, а не взимку.” → “Пружина зламалася навесні, а не взимку.” Corrected.
Q028 EN→UK: “Діти побачили журавлів біля будівельного майданчика.” → “Діти побачили крани біля будівельного майданчика.” Corrected given the explicitly supplied intended sense.
H101 EN→UK: bird sense preserved (журавлі гніздилися); both outputs adequate.
H102 EN→UK: season sense preserved; both outputs adequate.
Q004, Q028, H103, H104 UK→EN: all 4 outputs byte-identical between arms, adequate on this limited set.
2/2 selected semantic failures corrected; 6/6 other examples have no material regression detected by AI review. This is not a representative holdout or proof of general professional quality. Context supplied by author, not inferred by the application. H005 and full long-document quality remain open.

## Promotion blocker, precise source boundary
The 8 pairs intentionally have equal HTTP request hashes while message hashes differ. In the diagnostic context was supplied via an in-process wrapper, not part of the HTTP body or the application's approval and checkpoint. The canonical providers.py LocalTranslationRequest inherits the source-only fingerprint, _local_translation_wire emits q/source/target, translation_request rejects glossary for local, and the canonical bridge source_request accepts exactly q/source/target/format. Therefore the successful diagnostic MUST NOT be deployed as a hidden prompt override: a changed context would otherwise not invalidate the user's approved request. Implement a versioned opt-in context contract (exact source, direction, explicit user-supplied background, profile/model and route/body bound to approval and checkpoint; preserve historical fingerprints; no hidden automatic context; fail closed on unsupported engine, context changes and cancellation). Existing source-only API remains unchanged. Real application admission/resume/export must be tested separately.

## Remaining
- #2844 long paired real run 47715483784 is independent; still in progress at inspection.
- No final compile/install, production activation, paid model API, human linguistic review or NVDA. Keep canonical branch unchanged. Diagnostic pass is not the V3-V release verdict.
