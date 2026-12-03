# RES-14 — exact release notice evidence, 2026-12-02

Scope: source/notice identity only, not a reproducible-wheel proof, distribution clearance, or product release. Working head for this evidence: `faac2ecab3ea086602d8875611402c7eb3f20bdf`. Semantic lock blob: `1179b719c5e61dd8098ffe353d3160ddc5599b8e`. Previous selected Windows CP311 x64 wheel evidence: [run 46818948946](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46818948946), artifact 15575155224, `semantic-wheel-evidence.json`. All five distinct selected wheel SHA-256 values were checked against their exact current name/version lock blocks. No new wheel download or installed-product run was performed for this document.

## Verification

The release tag of each upstream project was resolved through GitHub to the indicated commit. The retrieved LICENSE contents were hashed directly; SHA-256 matches all six recorded expected document hashes. Colorama, markdown-it-py and mdurl have actual embedded notices; Loguru and Tokenizers use the existing pinned supplemental notice documents. The latter two source blobs were also compared to the retained repository blob identity. These five wheels had neither License-Expression nor a legacy License field in the recorded actual METADATA. No classifier-based SPDX inference was used. The SPDX identifications describe the listed upstream notices; separate binary/dependency and rights review remains required.

### colorama 0.4.6 — LICENSE.txt

- Selected wheel SHA-256: `4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6`.
- Release tag: `0.4.6`; exact [source document](https://github.com/tartley/colorama/blob/3de9f013df4b470069d03d250224062e8cf15c49/LICENSE.txt); commit `3de9f013df4b470069d03d250224062e8cf15c49`; blob `3105888ec149d10cad51c11d332779e94b548661`.
- Exact document SHA-256: `cac35c02686e5d04a5a7140bfb3b36e73aed496656e891102e428886d7930318`; match with recorded selected-wheel embedded/supplemental notice: PASS.
- Reviewed document identity: BSD-3-Clause.

### markdown-it-py 4.3.0 — LICENSE

- Selected wheel SHA-256: `7aa1511a46c39138de78d9eba92ce47e63124d8003fc98b3a351909e04239efa`.
- Release tag: `v4.3.0`; exact [source document](https://github.com/executablebooks/markdown-it-py/blob/d504583a458edfa399ee800074244fceec288862/LICENSE); commit `d504583a458edfa399ee800074244fceec288862`; blob `582ddf59e08277fe6e78cee924d2c84805fe36fe`.
- Exact document SHA-256: `4a2260d6e2cd0f5a151a1e86dbfe7d3ed552b1e2beabf9941c1ba5c49cbce484`; match with recorded selected-wheel embedded/supplemental notice: PASS.
- Reviewed document identity: MIT.

### markdown-it-py 4.3.0 — LICENSE.markdown-it

- Selected wheel SHA-256: `7aa1511a46c39138de78d9eba92ce47e63124d8003fc98b3a351909e04239efa`.
- Release tag: `v4.3.0`; exact [source document](https://github.com/executablebooks/markdown-it-py/blob/d504583a458edfa399ee800074244fceec288862/LICENSE.markdown-it); commit `d504583a458edfa399ee800074244fceec288862`; blob `7ffa058cb78f8fb9beb974d9fd429004d2d2e585`.
- Exact document SHA-256: `792c48c5a849a15fdf9e37e8bcf9e6d1dd13b32b46c642a748a0a46a9919d473`; match with recorded selected-wheel embedded/supplemental notice: PASS.
- Reviewed document identity: MIT (separate upstream notice).

### mdurl 0.1.2 — LICENSE

- Selected wheel SHA-256: `84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8`.
- Release tag: `0.1.2`; exact [source document](https://github.com/executablebooks/mdurl/blob/596bf1c8752de45fa576a52c315d6d8cc5bb1a4e/LICENSE); commit `596bf1c8752de45fa576a52c315d6d8cc5bb1a4e`; blob `2a920c59d8abdd485a774087915986448495fd7c`.
- Exact document SHA-256: `7c605df6e28667a9603118e98274f64a49ce3eed0d26fccce9534a345e0ef955`; match with recorded selected-wheel embedded/supplemental notice: PASS.
- Reviewed document identity: MIT (includes Node/Joyent notice).

### loguru 0.7.3 — LICENSE

- Selected wheel SHA-256: `31a33c10c8e1e10422bfd431aeb5d351c7cf7fa671e3c4df004162264b28220c`.
- Release tag: `0.7.3`; exact [source document](https://github.com/Delgan/loguru/blob/ae3bfd1b85b6b4a3db535f69b975687c79498be4/LICENSE); commit `ae3bfd1b85b6b4a3db535f69b975687c79498be4`; blob `5285f420ff222526f9afa7acf507362367132f9c`.
- Exact document SHA-256: `b35d026cc7aca9d5859a02eb87ddf7a386a24c986838651bd1f283f94e003327`; match with recorded selected-wheel embedded/supplemental notice: PASS.
- Reviewed document identity: MIT.

### tokenizers 0.23.3 — LICENSE

- Selected wheel SHA-256: `1f0823bb00c5fdc98e487354d54dd55a03848d61a1a0bf29a68c77f24f3b26c3`.
- Release tag: `v0.23.3`; exact [source document](https://github.com/huggingface/tokenizers/blob/301277072263fb3830eb66eec7e47adadf76f1dc/LICENSE); commit `301277072263fb3830eb66eec7e47adadf76f1dc`; blob `261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64`.
- Exact document SHA-256: `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4`; match with recorded selected-wheel embedded/supplemental notice: PASS.
- Reviewed document identity: Apache-2.0.

## Admission and remaining work

- [PR #1115](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1115) separately implements exact upstream notice admission for Loguru and Tokenizers. Do not copy its declaration to other wheels or claim it merged before GitHub confirms it. Colorama, markdown-it-py and mdurl remain missing SBOM fields until an embedded-notice contract is implemented and the exact candidate passes CI. Preserve both markdown-it-py notices and the complete mdurl notice.
- The original historical FreeType and supplemental provenance record is restored byte-for-byte from PR #902 at `d3fe391797351869f77a643012bc32a6339797af`, blob `afa349dd7bd844964ccf6cb11e7bd8160b8713b9`.
- Native components, model weights, voice rights, producer signatures, actual Windows installation and rollback remain separate acceptance gates. Commercial redistribution: NOT_ESTABLISHED.

## Additional review: defusedxml and quickjs-ng

Both selected wheels occur in the core and semantic records of artifact 15575155224. The exact JSON digests were verified separately (core `8ef0758f78f4085860c4766339e2666a9b998c21a2c6e8d5bd8b680a9c1f363d`; semantic `a91eaa8eac8834ec45db9374eb62fbd0326e24d647509b60014708ddabe593bc`). Source bytes were checked against Git blob identity before comparison. This is historical selected-wheel evidence, not a fresh download or native dependency clearance.

- **defusedxml 0.7.1**: tag `v0.7.1`, [LICENSE at ebff1b493751e2f0775314bdd4188d64f07ea184](https://github.com/tiran/defusedxml/blob/ebff1b493751e2f0775314bdd4188d64f07ea184/LICENSE), blob `311690c68fe4af37f8136cc05e62e9d51942b46a`. Selected wheel SHA-256 `a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61`. Exact embedded document `defusedxml-0.7.1.dist-info/LICENSE`, 2409 bytes, SHA-256 `b80ce9da8c42a1f91079627fbbe2bf27210ae108a0ffe5f077d5b08e076c24c8`. Source bytes match both historical records exactly. Legacy field `PSFL` hashes to `0c2f49e924f843224c80690cefd02e03d44fcf8e4e21cb3a8af5ba0b4e0990e0`. Reviewed document expression: PSF-2.0.
- **quickjs-ng 0.18.0.2**: tag `v0.18.0.2`, [LICENSE at 354856ccce6262895565a1497e2893a16d0cbd85](https://github.com/genotrance/quickjs-ng/blob/354856ccce6262895565a1497e2893a16d0cbd85/LICENSE), blob `e608446086584de7607482f2d4354be6f83c5769`. Selected wheel SHA-256 `b8d7376657094402ea6c214c9017633fb015568d0242ed1cb41c19620388864d`. Source LICENSE 1075 bytes SHA-256 `1d98bbf860c3c0f04281941e41e5534a4e5c3588daa7356b065c2a182de27c2a`; LF-to-CRLF conversion yields exactly 1096 bytes and SHA-256 `eac6e04a1feb150e577c140f4897b23be9e95384292482b4da74f493358c6f4d`, matching `quickjs_ng-0.18.0.2.dist-info/licenses/LICENSE` in both profiles. No License or License-Expression field was recorded. Reviewed wrapper document expression: MIT. Native QuickJS notices and rights remain separate.

The exact reviewed embedded contract now binds these two identities and rejects incomplete, substituted, or conflicting notices. Historical projection: 4 FAIL / 72 PASS before adding records, 76 PASS after adding records. Actual fresh wheel audit and Linux/Windows integration CI are still NOT_RUN at this evidence stage. No distribution clearance.
