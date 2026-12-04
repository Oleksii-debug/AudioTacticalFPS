# Hy-MT3 generation BOS declaration correction

## Original failure retained

The exact original metadata-only run **47333742941**, attempt 1, job **145043702164**, ran control **8887142844729a44908bf554a3540ee5801ee7d7**. All **20 complete source methods passed**. Inspection then failed with:

> ValueError: The original generation BOS/pad IDs disagree with the complete tokenizer metadata.

The primary was fetched once: **259,742 bytes**, SHA-256 `becd30ea6a80400d2837bfafc3941568a713813cefa2bc769691847c03572d02`. All **88 frames**, **41 chunks** and **23 original files / 156,134 bytes** were reconstructed exactly. The complete failure proof is **7506be8e9a5caac998a11fa91a7f33052e848524**, tree **a45b618ce2cbb83b1e1322a7f3fd2fc76af1a30e**; all 30 evidence file readbacks are exact. This successor has that proof as its direct parent.

The actual `generation_config.json` is **217 bytes**, Git blob **6029032f51d6ae962d02e6e291144c1a512ddf94**, SHA-256 `f786ed6734246caf78549360455c8bd56f6a8dae891a8e276235edb4a02bef47`. It **omits bos_token_id**, declares pad 127961 and ordered EOS [127960, 127967]. The model configuration and tokenizer separately declare BOS 127958. The failed requirement was the inspector's assumption that generation metadata must repeat the BOS declaration.

Only the seven before-API originals exist: inspection failed before remote after-binding reads. The original result remains null/FAIL. The runtime ZIP's original 36-member inventory and four notice files are retained; no extra notice is invented. No model/header was downloaded and no runtime member executed.

## Narrow correction

The observer now records generation BOS as **ABSENT** when the key is absent. It does not insert a BOS into the original generation object or claim a native default. If the key is present, its value must be the exact integer 127958; explicit null, bool, float, string and wrong integer values are rejected.

The model/tokenizer BOS requirement, generation pad 127961, ordered EOS [127960, 127967], all 209 declared special-token rows, model pointer, metadata revisions and runtime archive identity stay unchanged. The receipt includes an explicit generation BOS declaration record, with native role still **NOT_OBSERVED**.

The fixture now contains the exact captured 217 original bytes. The existing termination method checks their byte count/hash, absence without inserted defaults, a valid explicit integer declaration, and invalid typed/value declarations. All **20 whole methods** remain selected; this corrected source has **NOT_RUN** status until the new source gate executes. The original passing 20-method run is not transferred to the changed implementation.

The original generation file also contains top_p 0.8. It is retained as data, not adopted as an inference recipe or equated to a README recommendation. No previous Hy-MT2 prompt/sampling choice is silently inherited.

## Source, workflow and limits

Only the inspector, its complete test module and two exact workflow branch literals change. Two new review documents are added. The inspector's PARENT/TREE constants bind the complete failure proof; the source_identity function body remains unchanged. All 18 existing acquisition/archive/source/first-error function bodies remain byte-identical.

The new isolated literal is **verification/res09-hymt3-generation-bos-20261204**. The workflow file remains `.github/workflows/res09-hymt3-metadata.yml`; both its push branch and job condition are rebound together. All other workflow bytes, contents:read, action pins, CPython 3.11.9, complete20 source gate, and 10/2/6-minute job/source/inspection limits stay unchanged.

The complete parent tree contains 66 workflows. The 65 unchanged workflows match the previously fetched and reviewed exact blobs/event blocks; the one modified workflow admits only the new literal. No inherited push or automatic completion receiver matches it. Root fresh reference/PR and publication checks remain separate.

All fixed data-read bounds are unchanged: cooperative 300-second total, 25-second socket bound, 1 MiB API JSON, 256 KiB small file, 8 MiB retained originals, 256 ZIP entries, 64 MiB per member and 256 MiB expanded. The model/header/native route remains outside this receiver. Actual native token roles, tensor compatibility, model resource use and translation quality remain unobserved/not accepted.

No ref, PR, CI, model download, native run, application build/install or provider edit has been performed by this correction preparation. The failed 888714 run and all Hy-MT2 quality refusals remain intact.
