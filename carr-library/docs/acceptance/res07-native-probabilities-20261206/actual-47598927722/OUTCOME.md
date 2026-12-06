# DONE: native probability diagnosis for the missing fourth speaker

**Bounded diagnosis: DONE. Fourth-speaker criterion: NOT_ACCEPTED. General quality: NOT_CERTIFIED.**

The successful native run is [47598927722, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47598927722), job 145922398094, at source b74bf9ddd8136920d493bdaa60acea15bca4a0e3. The later [artifact-only inspection 47600801879](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47600801879), job 145928330499, read that same original at cce76df4ac6fe98f19c7ea9c49bffa0a503f680a. It performed no model inference or model download.

## What the actual trace establishes

Both streaming profiles exported all **8 native channels and 3001 frames**, beginning at frame 0, with the exact native cadence **0.009999999776482582 seconds**. Each complete frame-major float32 matrix is **96,032 bytes**. The unchanged 30-second PCM was pushed once. Default geometry had 2112 frames before finish; model-card geometry had 0. Both reached 3001 after finish. The final tail is present, including both reference windows.

| Observation | Retained default geometry | Model-card geometry |
| --- | ---: | ---: |
| Complete native channels | 8 | 8 |
| Frames before / after finish | 2112 / 3001 | 0 / 3001 |
| Original CLI RTTM | Byte-exact | Byte-exact |
| Replay of native default segmentation | Match | Match |
| Hypothesis / reference speakers | 3 / 4 | 3 / 4 |
| DER with unchanged scoring | 28.03521779425394% | 24.2354031510658% |
| Correctly assigned FEO072 time | 0 / 730 ms | 0 / 730 ms |

The full matrices, native segments and original saved replay were independently reconciled. The same retained arithmetic helper rechecked the exact original RTTM, the optimal global assignment and per-reference scores. The remote log contains all raw matrix bytes in 16 indexed chunks. Reassembly matched the original Git blob identities; 1200 separately logged window values and their exact bytes matched the reconstructed matrices.

## Where the fourth identity is lost

The strongest otherwise unused native channel is **speaker 4, zero-based channel 3**. Its maximum over the entire crop is **0.3696002662181854** under default geometry and **0.37190166115760803** under model-card geometry. The other four unused channels are lower. These are native channel identifiers; this analysis does not semantically label that unused channel as FEO072.

No otherwise unused channel crosses the native onset threshold. No fourth-channel hysteresis interval exists, and no fourth-channel segment appears in the duration-filter drop list. The missing identity therefore is not caused by the final minimum-duration filter deleting a fourth-channel candidate.

The model-card case does cross native onset in the second FEO072 reference window on **existing native speaker 2**: its maximum is 0.661476194858551, with 24 of 38 intersecting frames above onset. Its retained interval is approximately 27.891–28.789 seconds. The unchanged optimal global matching assigns speaker 2 to FEO070, so this interval does not establish a separate fourth identity.

The observed duration-filter difference concerns **existing speaker 3**. Its default padded interval lasts approximately 0.508 seconds and is dropped by the unchanged 0.511-second minimum. The model-card interval lasts approximately 0.518 seconds and survives. That helps the known score, while FEO072 remains unmatched.

The trace locates the miss before default segmentation onset. It does not isolate a cause inside the trained network or other earlier native processing: these are the C ABI's exported streaming probabilities before segment postprocessing, not unprocessed neural logits.

## Bound on the documented evaluation alternative

The pinned official NeMo evaluation route uses independent channel binarization at fixed onset/offset 0.5 when postprocessing is bypassed. Its source is [vad_utils.py at a12deb916b25e87ab957e2fbfcff79d9664009e1](https://github.com/NVIDIA-NeMo/Speech/blob/a12deb916b25e87ab957e2fbfcff79d9664009e1/nemo/collections/asr/parts/utils/vad_utils.py), Git blob 7e039e08053f8fb432065b1ee56192871579d88e.

All five otherwise unused channels remain below 0.5 at every frame in both complete matrices. This proves that the documented fixed threshold cannot produce a fourth active channel from these outputs. No threshold sweep, reference-tuned parameter, alternate-protocol DER or alternate global assignment was computed. Native thresholds, references and scoring remain unchanged.

The separately retained [existing full-attention note](existing-full-attention-reference-note.json) records the same first-crop reference semantics and the earlier reported 3/4 speakers, FEO072 0/730 ms and DER 22.78962001853568%. That note is derived from already published primary-log evidence; it does not claim another model run or an independent rescore of the old full-attention RTTM.

## Original evidence and identities

[original-evidence.zip](original-evidence.zip) is the complete, unchanged original artifact **15965229797**: **1,621,245 bytes**, SHA256 **822a58e47be4c6af729c968cbaee248db4abebedd859be04616be72a138f2f36**, Git blob **91ad4c608253dd749eacd4008ef84c0c41437214**. All **49 unique safe members pass CRC**. The [member index](original-member-index.json) records every member hash. Selected [original readbacks](original-readback/) preserve their exact bytes and line endings.

The complete matrix identities are:

- Default: SHA256 2dcd3ef7037ca97ca64681e2ec08861df4850ea3b2e322cba00f90ed472b6b1c; Git blob 6a7b269d1e96d15c9d5b2f34bfdb0d5ae421a87c.
- Model-card: SHA256 76c0f8d2b13b869b0ec937acdcaebadef5d9bab1b51543cf15dc45d5f48e0649; Git blob 06ebb6bcee921d8c0a9924f01e112d0863c75866.

The [full reconstruction receipt](full-matrix-reconstruction.json), [machine-readable diagnosis](diagnosis.json), [original derived job log](derived-inspection/original-job-decoded.log), all 42 parsed records and both unchanged independent root receipts are included. The native job passed its 28 Windows synthetic contracts in 2.955 seconds. Those contracts and the actual native trace are separate evidence.

## Retrieval chronology

Exactly **one immutable original artifact was selected**. It was retrieved **twice through the connector**, materialized once in the explicitly authorized remote inspector, and materialized locally once from the refreshed returned file. The first saved local download URL returned HTTP 403 and read zero bytes; root then authorized the same-artifact refresh. [capture-provenance.json](capture-provenance.json) records these counts, both captured file IDs and the zero-byte failure. There is no claim of only one total request or byte transfer.

The earlier preparation count is preserved separately in preparation-capture-provenance-9251.json; the inspector's recorded count of one was accurate when it ran, before the later refresh. Signed URLs and tokens are excluded from Git evidence.

The earlier 5e10 preflight failure, dba7 child environment failure and ea4a pre-stream cadence refusal remain distinct in their existing evidence folders. They produced no probability matrices. This final packet preserves the subsequent successful native source and observations without relabelling those attempts or closing the unresolved quality criterion.
