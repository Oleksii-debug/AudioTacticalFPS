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

Neither branch nor a pull request is created by this candidate. The new
workflow is the sole push receiver for either proposed branch; all 63 inherited
workflow blobs and push branch selectors are recorded in
docs/acceptance/omnivoice-cpu-inference-20261203/receiver-audit.json.
The original producer workflow, branch and queued run remain unchanged.

## Immutable producer and consumer identities

The original producer is run **47080579252**, attempt **1**, push head
2d31f0970c8c15b4be4ec1b268b86c3e47873d7c, branch
verification/res02-omnivoice-cpu-source-20261203. Its only admitted artifact name
is res02-omnivoice-cpu-observations-2d31f0970c8c15b4be4ec1b268b86c3e47873d7c.
That producer retains product 151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1,
tree 8c323afbca5249e9065c9db45b605db93c450c3b.

The inference consumer and every model/source readmission use
4fb660975d74a13e4d20b484bfb60d2715fb83b4,
tree b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c and
application source c0bbd74f553e238af8c39d2030144f75dd8e7620.
This is the independently qualified capture-startup cleanup correction.
The producer's default tuple and CLI remain unchanged; the model/consumer
supplies its compiled three-SHA tuple to the existing source checker.
No runtime receipt selects source code.

## Original artifact admission

The controller queries only the literal repository Actions API using a
read-only token. It requires completed success for the original attempt, exactly
one unexpired matching artifact, a finite authenticated size and SHA256 digest,
and repeated matching metadata. Blob redirects use HTTPS on the existing
GitHub Actions/Azure blob host allowlist; the API token is never forwarded.
The final original-run observation must still identify attempt 1.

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

Both independently located DLLs must match their own original build receipts
and each other. The receiver independently parses each actual PE image, checks
its export/dependency policy, and compares the exact compiled C layout with
the independent ctypes declaration. Original source, tool-lock and native ABI
receipts must agree. No archived layout executable is extracted or run.
The new owned child repeats native ABI, defaults, runtime and resolved system
dependency observation on its current host before inference.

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
Execution of this candidate is **NOT_RUN** at preparation.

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
