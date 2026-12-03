# Fixed OmniVoice CPU inference qualification

This source-only receiver is a qualification experiment. It cannot register an
OmniVoice profile, change the product's existing KX-47 pins, or grant runtime
admission. No application wheel, executable or installer is built or installed.

## Two explicit source branches

The same reviewed immutable controller can be used on two separate branches:

- verification/res02-omnivoice-cpu-inference-contracts-20261203 runs the five
  complete source modules only. Its native job is not selected; the source
  receipt records native inference and artifact acquisition as NOT_RUN.
- verification/res02-omnivoice-cpu-inference-20261203 first requires the same
  complete source gate, then selects actual inference. Absence, failure, changed
  attempt or missing artifact from the fixed producer is a failure.

This rebind creates neither branch nor pull request. Its source-contract branch
is currently at reviewed 644b21b674e392fa2177827ad5a91b2e59cfc3ca; the actual
inference branch remains absent. The new
workflow is the sole push receiver for either proposed branch; all 63 inherited
workflow blobs and push branch selectors are recorded in
docs/acceptance/omnivoice-cpu-inference-20261203/receiver-audit.json.
The producer workflow and branch remain unchanged by this consumer. The current
rebind audit is `docs/acceptance/omnivoice-cpu-inference-20261203/rebind-dcdf.json`.

## Immutable producer and consumer identities

The original producer is run **47145374195**, attempt **1**, push head
dcdf454a207f839ebf4d53418222d64097c25526, branch
verification/res02-omnivoice-cpu-source-20261203. Its only admitted artifact name
is res02-omnivoice-cpu-observations-dcdf454a207f839ebf4d53418222d64097c25526.
That producer's full control tree is eaca6c6e041835a1a0bc31f66174be4f71f673de.
It retains product 4fb660975d74a13e4d20b484bfb60d2715fb83b4,
tree b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c.

The inference consumer and every model/source readmission use
4fb660975d74a13e4d20b484bfb60d2715fb83b4,
tree b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c and
application source c0bbd74f553e238af8c39d2030144f75dd8e7620.
This is the independently qualified capture-startup cleanup correction.
The helper now carries the exact qualified dcdf producer source, with the
consumer's already-reviewed `product_binding` and optional `expected_product`
source-admission functions preserved byte for byte. Both default and consumer
tuples select the same exact 4fb product. The producer CLI is unchanged.
No runtime receipt selects source code.

## Original artifact admission

The controller queries only the literal repository Actions API using a
read-only token. It requires completed success for the original attempt, exactly
one unexpired matching artifact, a finite authenticated size and SHA256 digest,
and repeated matching metadata. Blob redirects use HTTPS on the existing
GitHub Actions/Azure blob host allowlist; the API token is never forwarded.
The final original-run observation must still identify attempt 1. In addition,
the authenticated artifact must be ID15747965505, exactly3,996,960 bytes with
SHA256 d1641ed1b83b34d0108917815dbce6c969270a4d501fb048f2e735418bbc0e41.
These values were observed in the completed successful producer's API metadata;
the consumer must independently download and hash the full original ZIP.

The complete ZIP is downloaded to a new external owned file, bounded to 512 MiB,
and hashed against the authenticated metadata. The existing product snapshot
reader retains that authenticated file through ZIP parsing; parsing uses the
already verified stream, and identity plus the authenticated hash are checked
again before extraction can return. Mutation/replacement or post-verification
failure cannot admit the extracted native package. Up to 4,096 plain non-aliased
entries and 512 MiB expanded bytes are permitted. Every file is read to EOF with
its ZIP CRC checked. Only eleven fixed qualification/build/DLL/PE/layout/native
receipt members are extracted. The two producer upload paths have the documented
least common ancestor at runner temp, so the exact selected prefix is
omnivoice-cpu-observations/. Another archive layout is refused.

Both independently located DLLs must match their own original build receipts,
each other, and the measured qualified identity:2,370,048 bytes with SHA256
b119b3335bb17a4d16971ccf6165e32b7981a7f3f01b6a44210817d4c7765665. The receiver independently parses each actual PE image, checks
its export/dependency policy, and compares the exact compiled C layout with
the independent ctypes declaration. Original source, tool-lock and native ABI
receipts must agree. No archived layout executable is extracted or run.
The new owned child repeats native ABI, defaults, runtime and resolved system
dependency observation on its current host before inference. The ABI observer is
exact qualified blob851e13bba8a8700dc4cab3e64d1949ed6291a5b2: all eager and
package delay dependencies remain mandatory; System32-declared delayed edges
are separately recorded with their actual parent/hash and are not forced by
the static walk. Normal loading of the candidate DLL and ABI/default checks
still execute before inference.

## Public inputs and process ownership

Native qualification explicitly selects the two immutable public GGUFs at
Serveurperso/OmniVoice-GGUF revision 361609388ae572a820d085185bbbe2a2aac4b30e.
Their names, byte counts and hashes remain compiled into
prepare_res02_omnivoice_models.py. That helper reuses the product's actual bounded
HTTPS downloader, held verified readers, exact inventory checks and no-replace
complete-directory publication.

The reference uses the existing pinned public Ukrainian Piper preparation and
the same authored public text from res02_omnivoice_reader_probe.public_reference.
Its temporary library/profile is confined to the new owned work directory. No
private recording or user profile is accepted. Existing pinned FFmpeg 9.1 is
prepared from its exact original archive and actually checked before the public
Piper output is resampled to 24 kHz mono PCM16.

The CPU worker's original bounded stdin mode remains supported. The receiver
uses its optional exact hash-bound public request file so it can reuse the
product's unchanged run_process(..., owned_tree=True, allow_failure=True).
All DLL, layout, receipt, request, reference and model readers remain held while
that family runs. The 600-second deadline is not permission to release readers:
a retained cleanup owner is observed until its actual quiescent event, including
repeated interruption of event probes or fallback waits. Earlier failures
remain primary after cleanup.

The worker explicitly selects CPU and one processor slot, repeats actual input
hashes before/after, bounds native buffers/PCM and retains native allocations
through synthesis and cleanup. The parent independently checks the complete
non-silent WAV and binds its digest to the child report.
Actual nonzero child stdout/stderr are retained. If the product runner raises
before returning its buffers, the controller records diagnostics=NOT_RETURNED,
the actual exception and any retained PCM; it fabricates no original output.

## Required source gate

Each complete module is loaded without test selection or skips:

| Module | Cases |
|---|---:|
| tests/packaging/test_res02_omnivoice_cpu_producer.py |39|
| tests/packaging/test_res02_omnivoice_models.py |22|
| tests/packaging/test_res02_omnivoice_cpu_inference_worker.py |27|
| tests/reader/test_res02_omnivoice_reader_probe.py |25|
| tests/packaging/test_res02_omnivoice_cpu_inference.py |28|
| Total |141|

These are synthetic source boundary cases, including real file/ZIP/hash
operations and injected native/API boundaries. They do not count as model
download, DLL build, native execution, reader integration, listening or NVDA.
The corrected producer's portable39 passed on Linux3.11.18 and Windows3.11.9;
its actual Windows3.11.18 native job passed both builds and native ABI checks.
That result does not transfer to this rebound consumer's141 cases or inference:
execution of this consumer candidate is **NOT_RUN** at preparation.

Commands, from a clean separate controller checkout:

    python -I -B -X utf8 carr-library/scripts/qualify_res02_omnivoice_cpu_inference.py plan
    python -I -B -X utf8 carr-library/scripts/qualify_res02_omnivoice_cpu_inference.py contracts --product <exact-4fb-checkout> --control-commit <this-full-commit> --output <new-external-source-results>
    python -I -B -X utf8 carr-library/scripts/qualify_res02_omnivoice_cpu_inference.py qualify --product <exact-4fb-checkout> --control-commit <this-full-commit> --work <new-external-owned-work> --output <new-external-observations> --accept-personal-noncommercial-public

Actual qualification additionally requires Windows x64 CPython 3.11.18, the
workflow's exact third-party closure and an Actions read token in GH_READ_TOKEN.
The receiver exposes no producer/run/artifact/DLL/model-source selector.

## Primary archive/API contracts

- [Pinned upload-artifact documentation](https://github.com/actions/upload-artifact/blob/cf430e030ddbb5b0abf93d22962f4752f3646cd9/README.md):
  multiple upload paths use their least common ancestor; artifact size and digest
  describe the ZIP uploaded by the action.
- [GitHub Actions run API](https://docs.github.com/en/rest/actions/workflow-runs):
  original run and specific attempt identity, status and conclusion.
- [GitHub Actions artifact API](https://docs.github.com/en/rest/actions/artifacts):
  run-scoped listing, authenticated digest/size and archive download.

## Preserved actual producer evidence and limits

Exact original evidence is retained at unreferenced proof
7e6b86400c1a8e3b33c54ccc8635f9c92a92a689 under
`docs/evidence/res02-omnivoice-cpu-source-20261203/qualified-dcdf/`.
It includes the complete three primary logs, the literal final JSON and artifact
API metadata. The native primary is77,947 UTF-8 bytes with SHA256
8093158fb7117df85a3cdbb39389334891531ee0261df916a7330c3e7d94962d.
The producer's original success means two raw outputs matched in its one pinned
runner environment; it is not cross-runner reproducibility or language quality.
Earlier failures and their original evidence are unchanged. The consumer still
cannot register this new CPU family or alter the legacy KX-47 runtime/profile.
