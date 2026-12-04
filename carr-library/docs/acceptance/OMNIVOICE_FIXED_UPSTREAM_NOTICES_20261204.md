# Four fixed upstream OmniVoice notice originals

## Purpose and exact scope

This candidate adds a sibling to the accepted model-card capture. Its only network inputs are four fixed, small UTF-8 texts and the corresponding public Hugging Face revision and directory metadata. It does not download weights, tokenizers, executable runtimes or application dependencies; it does not execute received text.

The complete original capture remains at commit f32ee54cd4dca226b263b72a34f52de7d62ce4f8, tree 965f21180c198109945e77160cc6068318637318. All of that parent's files remain unchanged. The new collector requires that exact direct parent, unchanged application source tree 1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c, unchanged original 96-pair corpus blob 38e65befbed5872258cb8a0da12fa882f98d9a25, and a clean exact checkout before and after collection.

## Fixed documents

| Identifier | Repository | Revision | Original path | Required ordinary Git blob |
| --- | --- | --- | --- | --- |
| omnivoice-april-readme | k2-fsa/OmniVoice | 1d8c8a8fd2510535edab4f55aeae328b3e8a456e | README.md | 35baac15316d81cd8bb69420ce5befee40f9351b |
| omnivoice-july-readme | k2-fsa/OmniVoice | c5fdb5ccb189668d56333f77ba2629f4cd7535f4 | README.md | d34ff79ef4f3c48658aa47044df30a88607ee304 |
| omnivoice-tokenizer-license | k2-fsa/OmniVoice | c5fdb5ccb189668d56333f77ba2629f4cd7535f4 | audio_tokenizer/LICENSE | 000139f87ffdc03106fc422a3bd3cebebb9808b3 |
| higgs-tokenizer-license | bosonai/higgs-audio-v2-tokenizer | 8e4ffa88afb96da78dd04984dca0415a289f872b | LICENSE | 3275de3797b6932a91d4a7b3db41494f933305e6 |

The four Git OIDs came from the earlier fixed raw-file responses. The reviewed capture must still recover and authenticate the actual bytes; a normalized web rendering is not an original byte receipt.

For each document, the collector reads the exact revision API and nonrecursive directory tree, then the raw text, then both metadata endpoints again. The metadata must identify the literal public repository and revision; the selected ordinary, non-LFS file must have the fixed OID and a positive length within 256 KiB. The raw bytes must match that length and Git object identity. Both selected metadata/card bindings must remain equal. Irrelevant API counters may change, and their original bytes remain separate.

The tokenizer directory is queried at its fixed audio_tokenizer path. The primary Hugging Face API documents RepoFile.path as repository-relative, so its exact retained target is audio_tokenizer/LICENSE. No basename rewriting, directory recursion, arbitrary selector, additional raw link or model route is admitted.

Primary path-shape reference: https://huggingface.co/docs/huggingface_hub/v1.19.0/en/package_reference/hf_api

## Evidence and source entrance

A complete capture makes exactly twenty finite requests: before info/tree, one text, after info/tree for each of four documents. It retains twenty byte-exact originals and one capture.json. Repeated July revision metadata is deliberately retained independently for each document. A failed later document preserves the already acquired originals and the original first error, without requesting later targets or representing an incomplete collection as complete.

The original transport and evidence limits remain: one checked credential-free same-repository/revision/path raw-file redirect; no proxy or credential forwarding; 25-second HTTP calls; a shared 300-second collection deadline; 1 MiB per API response; 256 KiB per text; 256 directory entries; 8 MiB aggregate retained originals; 6144-byte raw chunks; 16 KiB maximum frame. The primary framing marker is RES14_OMNIVOICE_UPSTREAM_NOTICES. Every original has length/SHA-256 metadata, ordered chunks and a matching completion frame. capture.json additionally records Git blob hashes and the exact source observations. Short writes and flush/close failures are not silently accepted.

The fresh literal workflow is verification/res14-omnivoice-upstream-notices-20261204. It preserves the original CPython 3.11.9 setup and a new --without-pip environment, four complete Python compilations, the original complete 20-method module and the new complete 24-method module: 44 actual methods, zero skips. It emits all actual IDs and compiled byte identities. The job/source/capture limits remain ten/two/six minutes, contents:read, with the same pinned checkout/setup/upload actions. The optional artifact contains only the two original primary logs. The old collector, old tests, old workflow and prior accepted evidence are untouched.

Source tests and four-document acquisition are NOT_RUN in this preparation. Root must review the complete source/tests, workflow and inherited trigger closure and perform fresh ref/PR checks before publication.

## Distinct notice authorities

The accepted Serveurperso/OmniVoice-GGUF revision 361609388ae572a820d085185bbbe2a2aac4b30e has its own historical README: blob 722917ad4cfa15681e6dbf6bdeaef14deb88b5be, 3031 bytes, SHA-256 f48c3918f37603cc2821433d0a5c454d097e3dfd4a89fe463056719bab6ae00b. Its Apache-era declaration and absence of the eleven optional notice files remain unchanged evidence. A later model-page declaration is not substituted for that original.

The two k2 README revisions document different dated declarations. The two tokenizer license files are distinct original blobs from distinct repositories and are retained separately, including their incorporated references. Neither the OmniVoice code license nor the Boson code license substitutes for a tokenizer's own terms. Already retained MIT runtime/ggml notices remain separate from these four HF texts. Previously retrieved Meta Llama 3 license and use-policy originals are incorporated-reference evidence, not evidence that this GGUF contains Meta model weights.

The known converter obtained its upstream checkpoint without an immutable HF revision. Exact GGUF-to-upstream-weight revision mapping therefore remains NOT_ESTABLISHED. This capture does not resolve that mapping or independently grant redistribution, commercial-use or delivery rights. Personal enrollment consent and existing product limits are unchanged. No application build, installation, model inference, listening or personal voice-cloning acceptance follows from a notice capture.
