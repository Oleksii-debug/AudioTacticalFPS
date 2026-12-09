# First f02 development calibration — independent acceptance

**Accepted scope: the first complete development calibration, exact source/model binding, and deterministic frozen selector. D12-B and production adoption remain HOLD.**

## Primary execution

- Source `f02e23c8958d6eddcda833c671252ad091bc14e2`, tree `ac9c6b3072ca2591e3cbc09b27ab8b0991b17467`.
- [Run 48329388292](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48329388292), first attempt, job `148393316739`, SUCCESS; 2026-12-09 14:53:23–14:55:28 UTC.
- Artifact `16297832912`: original ZIP 33,124 bytes; verified GitHub SHA256 `f8e7c83334879c8fc6fcfa01db0ee28a8b4c2c3bbf127e52d5e0a5d5682cbe21`. All 20 primary files are preserved byte for byte with their own inventory.
- Scores: 185,721 bytes, SHA256 `4dfdf9824144d69ca3b93e8f19428e79a3b6374ca57db2d4e0e2614e8aee9b43`; selection: 65,293 bytes, SHA256 `b32dacd506c31fa338d31a1a0258b24552ed12463c2faed25c42fb1be59f5ef0`.

## Exact selected rule

Preserve the complete original MiniLM `.25` eligibility and ordering. Admit that whole query list only when its maximum eligible BGE logit is **at least −5.68773078918457**. The selected MiniLM fallback is **disabled (`null`)**. It is not `.65`.

| Development scope | Positive queries retained | Negative queries admitted |
|---|---:|---:|
| Overall | 12/12 | 1/12 |
| Ukrainian | 4/4 | 1/4 |
| English | 4/4 | 0/4 |
| Slovak | 4/4 | 0/4 |

These are development selection counts. They are not independent acceptance estimates. The immutable fixture has 16 documents and 24 queries, SHA256 `3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683`.

## Independent replay and source evidence

The committed `features` and selector reproduce the stored selection exactly. A second exhaustive arithmetic enumeration matches **all 138 grid cells, all 60 feasible cells, and the final tie-break**. No model was run during this review. The permitted MiniLM grid remains `.45/.50/.55/.60/.65/disabled`; BGE candidates remain distinct finite observed query maxima plus disabled. Every positive must survive overall and in each language. Selection minimizes false admissions, then chooses the highest fallback and BGE floor, with disabled sorting highest.

All **384 MiniLM observations** were tied back to exact frozen document text and the expected edition/import ordinal. All **384 window-v1 locators** were independently reconstructed from workspace, fixture-derived edition, stable recorded revision, import ordinal, full source SHA, and span `0:len(text)`; zero mismatches. Every query contains the same 16 unique document editions, one workspace, and stable revisions. All **95 original `.25` eligible BGE pairs** appear once, in original order, with finite scores. The complete BGE maxima were recomputed; no `.30/.40` prefilter or early-stop collection occurred. This locator reconstruction is specific to this full-window fixture.

Recorded semantic, baseline evaluator, cascade evaluator, collector, verifier, protocol and lock hashes all match exact f02 source bytes. The protocol is 5,566 bytes, SHA256 `12d032dd9446db9b277425b778d716ce2035ae3db4ed8f52f5c894ffb58b0b40`. The MiniLM acquisition, approved manifest and native report agree on revision `faf4aa4225822f3bc6376869cb1164e8e3feedd0` and ONNX SHA `634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99`. BGE agrees on revision `6f5ff65298512715a1e669753bc754d2bc8f367b` and ONNX SHA `912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`. All other model file identities are preserved in JSON.

FastEmbed 0.9.1, ONNX Runtime 1.32.0, tokenizers 0.23.3 and NumPy 2.3.5 match installed dependencies. CPU provider, two threads, batch one and 512 pair tokens are bound. The actual process reports 21.8976723 seconds and peak working set 2,069,606,400 bytes; the external wrapper reports 23.3880252 seconds. These are calibration-process measurements.

The two process-scoped outbound firewall rules cover both actual Python executable paths. Exact owned-rule and program sets match before and after inference. Native checks and owned cleanup succeed; original Domain/Private/Public profiles were enabled and are verified restored by the workflow. Socket calls are blocked. Native connection attempts are **NOT_MEASURED**, so this receipt does not assert zero attempts. The original job also reports 124 passing source cases across six suites, zero skips or failures; those suites were not rerun here.

## Remaining acceptance boundary

The run marks qualification `NOT_DECIDED`, independent cohort `NOT_RUN`, and production activation false. It does not execute ordinary `LibraryApp.search` with the selected rule. It cannot itself close D12-B.

The existing owner has already frozen continuation `493798eefef9182501838093a2992b711931b24b`, with selected-profile SHA256 `5d89e968474d5476e5d78cf99e41278bacb994082c92b2e18c77d68645000857`, to apply this exact pair to all five unchanged original retrieval axes. Its source and actual result require a separate receipt. Subsequent ordinary application integration and any required independent qualification must explicitly bind the chosen runtime.

The separate 80-pair lineage (`364a57ff…` → `f28ea640…`) selected a different OR rule. Its development counts and failure/success status are never substituted for this 24-query lineage. Historical failures remain unchanged. No inference, CI, corpus generation, threshold change, production edit or unseen-cohort inspection was performed by this review.
