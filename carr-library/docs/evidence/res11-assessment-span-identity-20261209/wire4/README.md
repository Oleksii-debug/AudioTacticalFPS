# Wire/4: duplicate assessment identity correction

Status: deterministic implementation and independent source review DONE; integration into the model-qualified parent remains pending a deliberate source freeze. This is not completion of Plan 6 or proof of model quality.

Base: d064ec6d07486d79fa0eb4b8f7973b8f597f5ae2, whose runtime is the frozen a26b7887611bc7c56df898ca7ec881c2ed048d55. Existing PR: #3748, parent workline #3668.

The grouped wire/4 parser already canonicalizes source order in its duplicate identity. This change canonicalizes each source's validated span set as well. It sorts only the comparison key. Original references, quotation order, prompts, schema, bounds, authority, approval, requests, stored records and persistence remain unchanged.

## Sequential result

1. Reproduce on exact base — DONE. The six service tests produced 4 PASS and 2 FAIL. The failing cases were the answer and abstain duplicates with the same spans reordered.
2. Implement the bounded correction — DONE. The sole expression change is tuple(basis) to tuple(sorted(basis)) inside bound.append, after the existing exact source/span validation.
3. Run the required source suites — DONE. 172 PASS, 0 FAIL, 0 ERROR, 0 SKIP: 6 new service cases, 104 complete local-answer cases and 62 complete provider-schema cases. Primary logs, commands and compressed original JUnit XML are retained here.
4. Independent review — DONE. The entire module is byte-identical to the base after reversing that expression and its two comments. A separate two-source synthetic matrix covers all eight combinations of source and inner-span order for answer and abstain, plus four kinds of genuinely different evidence: baseline 12/24 PASS, corrected 24/24 PASS. This is an independent structural probe, not 24 more product-suite or model-quality samples.
5. Receive into the active model-qualified parent — PENDING_SOURCE_FREEZE. The d064 campaign-v8 pins the previous service hash and author provenance to a26. Updating only its hash would misrepresent that freeze. This patch does not change or restart that campaign and cannot inherit its exact-source acceptance automatically.

## Identities and boundaries

Corrected source SHA256: 9f7ee65fd05b5c741c26291ee86857173fc71d6857a965006be3d01c35cb418c; Git blob 25bde7b18c09da812e38bf76d9b7c3fa1c758c2c.

New test SHA256: a31a30b6ad84a834fd349ce4ca91a973ab97a1d9bf1e48dac2af2e91d8638e4d; Git blob 9d36cf91d5b9fcb6c7850e993b815cc643e4200f.

All counts describe exact local deterministic execution. No new model call, heldout authoring, Windows run, corpus/label change, quality threshold change, or whole-plan promotion was made. The qualification receipt predates publication and preserves that historical state. Inbound schema acceptance is identical to d064; this patch does not add a legacy wire reader.

The parent folder retains the earlier wire/3 correction and its exact original evidence at a379cc4444265e1b8085e59ff2c6428312e3fd12. Those earlier results are not silently relabeled as the current wire/4 execution.
