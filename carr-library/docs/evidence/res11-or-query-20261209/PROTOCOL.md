# Frozen OR-query prerequisite diagnostic — 2026-12-09

## Scope and provenance

This additive diagnostic starts from exact source `364a57ff3c99a4821ac87832e14866ea8298a6fb` (tree `7210410667c3d6ce6804e8273ce627b2ac40572e`). It is separate from the concurrent 24-query calibration on another branch. No score, threshold, label or fixture is imported from that work.

The independently authored 80-pair calibration and the v2 selector were frozen before the one actual MiniLM Windows run `48326908810`. Its source-only, offline receipt selected exactly:

- BGE full-pair raw logit **>= -3.7381036281585693**, OR
- MiniLM full-query/full-source cosine **>= 0.6326559498999541**.

The selection receipt SHA256 is `af15753e1eb1411823e2a2ca84660572763de4ce74dbe03f54606a0e6d3f0212`; MiniLM raw receipt is `a89388f2c3c7b91afc3a7f59b56afdf12da6b06c56bcaef0e21230e942063a01`; unchanged cached BGE raw receipt is `5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f`. The original v2 protocol SHA256 is `79aa625036d8224cfa8a542df507a01739cdd109f0f624d3bd0e8535da5a8cbd`. Exact selection and MiniLM receipt bytes are copied here; BGE receipt, fixture, selector and original protocol are inherited unchanged.

Calibration admitted 40/40 positive and 10/40 negative pairs. Each query language retained 20/20 positives. There were **zero wholly negative queries**: each of the 20 queries was paired with two relevant and two irrelevant documents. These pair results do not estimate whole-library query FPR. Original regression failures and both killed local attempts remain recorded. This is a new fixed diagnostic, not a retrospective pass of the original .95 policy.

## Frozen runtime behavior

The unchanged production MiniLM ranker runs exactly once with its original .25 eligible-window cutoff, 128-token complete inputs, CPUExecutionProvider, two model threads and embedding batch size 16. No prominence or alternate ranking rule is activated. Existing scope, exact edition/revision/window identifiers, source authorization, lexical/RRF behavior, cancellation, 500-candidate and per-call 60-second limits remain.

A transient cache observer delegates the actual get_many and put_many calls. It captures the normalized f64 vectors actually used by the original rank invocation, including fully warm or mixed cache hits and normalized writes when persistence is unavailable. It never normalizes cached vectors again. Foreign model caches remain untouched; absent or unavailable persistence remains unavailable. Exact four-field application locators are required even when persistence is disabled. This diagnostic is not a new general arbitrary-key direct-rank API.

Using the same math.fsum cosine arithmetic and (-score, key) ordering, the observer must reproduce **exactly** the original >=.25 eligible-key list. A disagreement, missing vector or invalid normalized vector is an execution error. No vectors, source cache identities or cache contents are exported; transient captured vectors are discarded after the call.

Any original eligible source window meeting the fixed MiniLM cosine boundary admits the entire original list. Otherwise the pinned BGE cross encoder examines original eligible windows in original order, one complete query/source pair at a time, stopping at the first logit meeting the fixed BGE boundary. Every executed BGE pair must fit its unchanged complete 512-token boundary and match actual untruncated runtime tokenization. An admitted query returns every original eligible key, unchanged and in original order. A query with no witness returns an empty semantic list. Neither branch verifies an answer or filters individual passages.

BGE uses the existing exact INT8 ONNX revision `6f5ff65298512715a1e669753bc754d2bc8f367b`, CPUExecutionProvider, two threads, batch size **1**. The official assets, publisher checksums, base card/license provenance and bounded acquisition helper are unchanged. Runtime versions remain fastembed 0.9.1, onnxruntime 1.32.0, tokenizers 0.23.3, numpy 2.3.5. No runtime model/package download, silent fallback or replacement model is allowed. Windows preparation downloads the exact existing approved MiniLM and diagnostic BGE assets before isolation; inference does not download anything.

## One authorized execution

The separate branch `res11/or-query-qualification-20261209` triggers one source-only Windows job after independent review of its exact commit. No application package is installed. There is no workflow_dispatch, automatic retry, parameter sweep, new calibration, alternate profile, control-model rerun or automatic production activation.

The only inference fixtures are the original three topic fixtures:

| Axis | Unchanged SHA256 |
| --- | --- |
| gold | fcec3da96b0c744a10ca81f49f6737b077a4e1567e405037330e5a64c9389217 |
| morphology topic projection | 38105e6d93062767fea9efd87e5668a0c7f3055ddb2963bfc1846f6ea791b287 |
| frozen edition topic | 6c00f0189df8bf0365fcfb952b573461800510d72a54b236bef1bf5f95994101 |

Each case executes once in a separate process, preserving first stdout, stderr, exit status, runtime and native process peak working set. Outputs may not be overwritten. Native Windows outbound block rules cover both actual Python executables before inference and are verified afterwards. Owned firewall state is restored, and all textual outputs are uploaded even on failure. Native connection attempts remain NOT_MEASURED: active policy is not a packet capture. Exact HEAD/source/fixture/profile hashes are checked before and after execution. Peak working set is the whole inference-process high-water mark including model loading, not a machine-independent memory guarantee.

## Unchanged three-topic prerequisite guard

The exact #3606 reference JSON is copied unchanged from donor `163c596a995579f10658dbf4dd8615a18c66ce6c`, SHA256 `444468db431c8654cf95dbf482860ead676c89bc883426f6c725c94954af9ece`. Its authority is original source `1b47041eba2482b74e3c1b48f88f49530ecb97cc`, run `48290860519`, artifact `16276647207`. No newly executed baseline may replace it.

The numeric guard remains maximum recall and MRR loss **.05**, separately for overall and every existing language in each topic axis; maximum FPR **.25** for each topic axis and **.10 pooled** over the unchanged 6+8+4 = 18 topic negatives. Comparison tolerance remains 1e-12. Thus at most one pooled false positive can pass. Metric receipts are independently recomputed from unchanged fixture document ordinals before applying these limits. Precision/NDCG and all original per-query misses are retained, without inventing a new gate for them.

This runner reports a **three-topic prerequisite diagnostic** only. The existing ordinary-profile qualification requires all five original receipts and additional source/composition checks; it is not claimed or replaced here. The two answer-axis receipts are not fabricated or inferred from topic results. No fresh holdout is read or executed before this prerequisite passes and a further explicit integration decision is made. Neither this run nor a passing prerequisite marks Plan 6, D12-B, model licensing, resource admission or product integration DONE.
