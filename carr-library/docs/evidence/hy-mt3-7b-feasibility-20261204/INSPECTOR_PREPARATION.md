# Hy-MT3 fixed metadata inspection preparation

This is a separate prospective metadata-only receiver. It preserves the reviewed Hy-MT2 inspector at parent **af7b3d5c79ec6b37e7c062ec649f3087fb5f6e21**, tree **e66e2ef20910c48bffcd4a150e1b2051346e2c57**, and adds five new paths. The complete application source remains **1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c**. The original 96-case corpus remains blob **38e65befbed5872258cb8a0da12fa882f98d9a25**. Neither a provider nor an inference recipe is registered.

## Exact new inputs

| Input | Immutable binding |
|---|---|
| Official base metadata | `tencent/Hy-MT3-7B`, revision `769b1a2c00af445807aa1b623a43f21549b9feae` |
| Official GGUF repository | `tencent/Hy-MT3-7B-GGUF`, revision `4447cb3fa166b0a9b7219fe942a7fa979ac46423` |
| Raw Git LFS pointer | `Hy-MT3-7B-Q8_0.gguf`, exactly **8,725,748,608 bytes**, SHA-256 `f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849` |
| Existing public CPU runtime ZIP | b6099, source `25726898e855ec6dffba227f2233a63c57184036`, release 237909930, asset 279867192 |
| Exact runtime ZIP bytes | **14,492,619 bytes**, SHA-256 `f4c815459375aec5da1ad065722fa65976d6e80d3a8bcdbd6e7fecfeca55830c` |

The new model pointer is **743,819,712 bytes larger** than the previously measured Hy-MT2 Q8_0 pointer, while staying below the unchanged 10 GiB prospective file cap. The reason for the size difference is **NOT_OBSERVED**. Visible architecture similarity does not establish matching tensors, native compatibility or acceptable resource use.

Only the base LICENSE.txt, README.md, config.json, generation_config.json, tokenizer_config.json, special_tokens_map.json and chat_template.jinja, plus GGUF LICENSE.txt, README.md and the raw LFS pointer are admitted. Every new small original must match its own immutable HF Git object and size, obtained from exact before/after API bindings. No old Hy-MT2 file hash is reused as authority for a new file. Original licenses are retained as evidence; this is not a distribution-rights clearance.

The weight `resolve` URL, a range/header request and the full tokenizer.json are outside the allowlist. The inspector does not download model bytes or a GGUF header. It does not extract, import or execute any runtime ZIP member.

## Metadata observations and remaining gaps

The inspector checks the visible dense configuration fields and preserves the full actual configuration JSON. It requires the observed 662-byte chat template as data, with no rendering. It retains all **209** special-token rows, their exact original fields and the original tokenizer metadata SHA-256. It requires the unique contiguous IDs 127957 through 128165, special=true, unique strings, and the observed control bindings used for BOS, the HF EOS/pad declarations and template markers. The independent inert fixture's unreferenced 127959 string is explicitly synthetic, not a claimed official role.

The original generation EOS list must be exactly **[127960, 127967]**, with matching observed pieces; generation BOS and pad must agree with the tokenizer metadata. These are HF metadata declarations only. Native GGUF BOS/EOS/EOT/EOM, the complete native EOG set, pretokenizer, vocabulary/merges, tensor inventory and runtime compatibility remain **NOT_OBSERVED / NOT_ESTABLISHED**. The prior Hy-MT2 raw EOS 3 / EOT 127960 observation and its correction are not transplanted to Hy-MT3.

Before any later inference proposal, the actual authenticated Hy-MT3 GGUF header and tensors must be observed and admitted separately; the current inspector cannot supply that authority. Its retained README must also establish the exact current translation instruction and suggested settings. The previous model's prompt or settings are not silently adopted because the visible chat template resembles it.

## Reused bounds and ownership

The exact old acquisition, redirect, archive, source-identity and first-error functions are retained; their byte comparison is recorded in the trigger audit. The cooperative collection deadline stays 300 seconds and each socket timeout 25 seconds. API JSON remains bounded to 1 MiB, small metadata to 256 KiB each, all retained originals to 8 MiB. Runtime ZIP limits remain 256 entries, 64 MiB per member and 256 MiB expanded. Every runtime member is read to EOF and CRC/hash inventoried, without extraction.

Only fixed GET requests are made. GitHub API credentials remain confined to the three fixed runtime API URLs and are not forwarded across redirects. HF files may redirect only to the same pinned repository/revision/path cache; the runtime archive may redirect only to the existing admitted public asset hosts. No retry or broader network authority is added.

All original API, metadata, notice, pointer and outcome bytes are emitted in 6 KiB primary frames with counts and hashes. Partial failures retain their original error before later close/readback/framing errors. The optional artifact contains those same primary logs. Actual inspection must recheck exact local source and remote API identity before claiming inspection completion.

## Complete source gate and proposed receiver

The sole proposed literal branch is **verification/res09-hymt3-metadata-20261204**. The workflow uses the same fixed CPython **3.11.9**, fresh `--without-pip` environment, two complete compiled Python files, zero-skip gate and existing action pins. All **20** methods must run: the original 14 boundary methods are retained with the family references and shared metadata fixture rebound, plus six methods for complete controls, generation termination, stale-MT2 refusal, absence of native/model claims, and malformed-control original-byte/first-error retention. All are inert standard-library tests; no received code executes.

The workflow retains the old 10-minute job, 2-minute source step and 6-minute inspection step. It has `contents: read`, a single exact push receiver, no dispatch/PR receiver and no repository write. All **65 inherited complete workflow files** were freshly fetched and matched to their exact Git blobs; all actual event blocks were read. None matches the new branch or provides an automatic completion receiver. The new workflow makes 66 total.

All source and inspection execution is **NOT_RUN** in this preparation. No ref, PR, model download, runtime run, application build/install or provider edit has been made. Root whole-source/contract/trigger review and fresh publication checks remain separate.

## Previous outcomes remain authoritative

The temperature-0.7 Hy-MT2 baseline and temperature-0 comparison are separate measured results. The completed greedy originals and refusal are retained at proof **1508706ee398c9952baa0ad9ce2bf4e70f68f11a**; quality remains **NOT_ACCEPTED** after three major semantic errors and three paragraph defects. This preparation neither relabels those results nor claims a quality improvement. The same fixed 96 sources, references and checklists and prospective two-CPU / 2048-context / 180-request / 600-readiness / 10800-probe / 14400-total limits remain unchanged. Vendor language coverage is not an accepted all-language result.
