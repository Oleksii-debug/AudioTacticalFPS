# OmniVoice AVX2/FMA product integration

This donor starts from exact product `fbeb864ae99a9b54d9dccad48d2f9230abfbc134`. It adds a separate saved-profile runtime family, the current-product native worker, a fixed native/model identity contract, local toolkit preparation, explicit enrollment and resource handoff through Reader, Studio, VoiceRegistry and managed voice aliases.

## Runtime identity and preparation

The family is `resonance-omnivoice-avx2-fma-v1`; it never changes an existing legacy OmniVoice profile. Enrollment explicitly selects `CPU-AVX2` and the currently qualified language `uk`. The profile binds the complete toolkit manifest, current application interpreter, exact copied reference and transcript. Existing `CPU` and explicit Vulkan profile dispatch retain their legacy behavior.

Run `packaging/prepare_omnivoice_avx2_toolkit.py` with a local original producer archive, the two exact local GGUFs, a fresh destination and the explicit personal noncommercial acknowledgement. The helper authenticates the entire fixed archive before ZIP parsing, validates every member spelling/type/size and CRC, requires exact matching build-a/build-b DLLs, baseline guards and original notices, and writes only four selected build-a files plus the two GGUFs. It creates independent single-link files, verifies the complete manifest and publishes without replacement. Preparation performs no download, compilation, native execution, registration or inference.

The producer is `f72400e646a550d70cf5d77b1170c7ea9c559337`, run `47221659574`, job `144665532015`, artifact `15782596861`. Its original ZIP is 5,165,163 bytes, SHA256 `6dc44998b6558f9e56b4848313ec303ee967fdd58cc428513e9ac537315ff691`. DLL, guard, GGUF and notice byte identities remain in the source contract.

## Owned execution and resources

Reader and Studio already reserve their configured speech pool. The family borrows that exact live current-process lease from the canonical library broker, requires at least two CPU slots and exactly the complete positive declared memory pool from the actual broker snapshot, compares the published live record and retains a deep snapshot of the request identity. Checkpoints re-read the typed memory policy and refuse a changed pool. This is cooperative exclusion of the configured pool; it is not an RSS measurement or a physical memory cap. No nested reservation occurs.

Every invocation retains its current product sources, toolkit, interpreter and private request inputs until the owned process family positively settles. Pending cleanup preserves the first failure and keeps the lease and inputs held. The worker restricts its actual process to two permitted CPUs, checks affinity readback and the fixed two-thread environment, executes the exact baseline CPUID/XCR0 observer before the optimized DLL load, validates ABI4/default canaries and observes the native two-thread configuration. The 600-second bound, 8 steps, guidance 2 and seed 19 are unchanged.

The original standalone inference `4658ac9ef4ced69ac942e8ba5a32c1686402711c` used an older consumer source. Its result is evidence for the fixed third-party runtime only; it does not qualify this product integration, an installed saved profile, voice similarity or listening quality.

## Source gate and remaining qualification

Four complete source-test modules accompany this donor: toolkit preparation, native contracts, resource/receipt admission and real Reader/Studio/managed-alias handoff. Their native and model boundaries use inert fixtures; actual broker locks, preparation I/O, manifest identity, scheduling and publication remain real.

The required gate is recorded in `omnivoice-avx2-source-gate-plan.json`. Preserve the full prior 311-module source inventory and add all four modules in full on the reviewed Windows/Linux runners. A reduced focused green run cannot satisfy the required product gate. Source execution for this donor is **NOT_RUN** until original CI results for the exact composed source have been collected and reviewed.

This donor creates no branch, workflow run, app build, installer, active toolkit or voice profile. Root review and the complete exact-source gate precede any application build. Installed saved-profile execution, cancellation/cleanup, Reader/Studio use and real listening remain separate later gates. Voice cloning remains the final product stage.
