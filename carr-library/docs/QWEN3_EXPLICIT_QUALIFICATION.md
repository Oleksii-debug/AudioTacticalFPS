# Explicit Qwen3 source qualification — not yet accepted

This candidate adds a separate, opt-in Qwen3 translation protocol. It does not
replace a selected Qwen2.5, LibreTranslate or Google profile, and does not install
or provision a runtime. Source tests and model execution are NOT_RUN.

The parent is the coherent product c7371ebf004449b1cd915dbc6f17ca791fcd345c.
Existing Qwen2.5 source remains byte-identical. Its literal request fingerprint is
checked by the new wire regression. All current source-control, finite JSON,
approval-type, ledger, source-metadata and per-validation reuse checks remain.

## Fixed candidate

- Official repository: Qwen/Qwen3-8B-GGUF.
- Immutable original revision: 7c41481f57cb95916b40956ab2f0b139b296d974.
- File: Qwen3-8B-Q6_K.gguf; 6,725,899,040 bytes.
- SHA256: cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6.
- Family alias: qwen3-8b-q6_k-nonthinking.
- Explicit adapter: qwen3-local-translation.
- Protocol: qwen3-translation-native-nonthinking/1.
- Existing pinned runtime: llama.cpp b6000,
  4762ad7316dcdec20016ab5985fb46a27902204d, Windows x64 CPU.
- Runtime archive: 14,374,025 bytes,
  b32ae2698268562f951c983cac8333607b9d5b546de17fd800a02fbc58b06b6d.
  Every original runtime member pin is retained by the qualification lock.

The actual official LICENSE and README were acquired by the separate read-only
collector run47133280977/job144348487170, without downloading weights or executing
the runtime. LICENSE: 11,544 bytes / SHA256
5de36594c10839788a8c589443a8ef9d8b8d17c65a1b5807206ae037fc36c6bd /
Gitblob6f9739bb281a3d2ade8fb5f6dd6dde597a739c80.
README.md: 7,577 bytes / SHA256
913fd918b4afb4511accca0874f701248b024013e804fa7a463639ead74e4dcb /
Gitblob3b55dd0ba5cb12c559f87dea67edf8c48154ec62.
Both come from the fixed revision's literal raw paths. The license is Apache2.0.

## No-thinking and request identity

The source instruction is exactly the existing general translation instruction:
no case-specific hints, substitutions or source edits are introduced. The
publisher's hard non-thinking two-message template is rendered before a native
/completion call. The assistant prefix closes an empty think block before model
generation. No soft /no_think instruction, reasoning-stripper or repair is used.

Primary template:
QwenLM/Qwen3 at7a2f61ffc7a20d47efcd2bf97f6f2bf52729042e,
docs/source/assets/qwen3_nonthinking.jinja,
Gitblob2f196ec2df32c5cb3534ac1a7d2f564bb14c6d6a.
b6000's own Qwen3 template699ff8df401fe4788525e9c1f9b86a99eadd6230
has the same enable_thinking=False suffix. Its model loader71f89e19 supports
the QWEN3 36-layer8B architecture; actual load remains unexecuted here.

The sampling policy is fixed before inference: temperature0.7, top_p0.8,
top_k20, min_p0, presence_penalty1.5, repeat_penalty1, frequency_penalty0,
repeat_last_n64, seed42, no streaming/cache reuse, context4096, input2048,
output1536. b6000's native field names and float32 serialization were inspected.
A response must echo the exact prompt, model alias, settings and finite token
counts, and finish with EOS without truncation. Only the exact decimal setting
or its IEEE754 binary32 value is admitted; there is no arbitrary float tolerance.
The JSON-object and exact-identifier checks remain strict.

The new family has distinct job7 and language-cache6 identities. These do not
admit the separate unactivated HPLT schema6/cache5 on this base. Historical data
never gains fresh profile, ledger or network authority from backup restoration.

## Required actual acceptance

The next source controller will retain the exact public runtime/model files
through owned execution, and exercise actual TranslationService, DirectTransport,
approval ledger, pause/reopen and structured exports. The original64 case corpus
and the separately frozen16 HPLT holdout will be reused byte-for-byte, with their
original provenance. That holdout is no longer fresh for Qwen3. References and
checklists never enter model requests.

Every original output, raw response, timing and identity must be retained.
Successful execution does not establish linguistic quality. This family remains
NOT_ACCEPTED until all80 outputs have an independent semantic review, including
meaning, Ukrainian language, names/numbers/identifiers and omitted/added content.
No current profile/default, installed launcher or menu is activated by this draft.
