# Correct FFmpeg 6 plain-C admission without changing the x64 target

The actual Windows qualification [47096428894](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47096428894/job/144218516496) stopped after configure and before the SDK make/library build: the validator rejected `ARCH_X86_64`. The complete original job log is retained alongside this record. Its original 12 SDK source checks passed; that result does not qualify the changed source.

The immutable FFmpeg [configure source](https://github.com/FFmpeg/FFmpeg/blob/ea3d24bbe3c58b171e55fe2151fc7ffaca3ab3d2/configure) matches the existing source lock byte for byte. At line 7364, disabling assembly clears `ARCH_LIST`, including all three x86 architecture macros. The fixed profile already uses `--disable-asm`, so the previous requirement that `ARCH_X86_64` equal 1 was contradictory. This diagnosis follows from that exact source; the failed generated config.h was not retained by the original collector.

The correction requires `ARCH_X86`, `ARCH_X86_32` and `ARCH_X86_64` to remain zero for this plain-C profile. The actual target remains x64: the fixed MSVC path/developer environment, the compiler's x64 identity, and the machine/DLL/PE32+ checks for every library are unchanged. Original source hashes, configure flags, the seven-library inventory, licensing-mode restrictions, external-library refusals and native C-API validation are also unchanged.

All 12 original source cases remain. A 13th case accepts the valid plain-C configuration, changes one synthetic DLL to x86, reseals both its per-library digest and the complete inventory, and verifies that the real x64 PE guard still rejects it. This does not load or execute a DLL. The builder now preserves the two already bounded original configuration texts in its existing diagnostic logs before admission, including failure.

Independent read-only review of the exact two changed blobs and the primary configure source passed. Corrected source execution, native SDK/PyAV compilation and MusicGen inference remain **NOT_RUN**. No workflow, producer branch, runtime lock or model pin was changed by this checkpoint.
