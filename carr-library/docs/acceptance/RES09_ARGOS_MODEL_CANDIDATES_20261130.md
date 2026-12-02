# RES-09: exact Ukrainian/English model candidates (2026-11-30)

Current status (2026-12-01): ARCHIVES_MEASURED / PIN_MATCH / SELECTED_TREE_MATCH; engine dependency preflight PASS. Actual inference and distribution qualification remain open. No package is adopted or distribution-cleared by this note. Earlier dated sections are historical.

The official Argos model index was read at commit `ff90de60728f7c1338ff6b75974e4c89b2442d22`, blob `c64b1a1664df1a3dd1c213b693fbfe18de2efebb`:
https://github.com/argosopentech/argospm-index/blob/ff90de60728f7c1338ff6b75974e4c89b2442d22/index.json

| Direction | Package | Package version | Declared Argos version | Upstream training/rights statement |
|---|---|---|---|---|
| en -> uk | translate-en_uk | 1.4 | 1.4 | Argos Open Tech, CC0 training work |
| uk -> en | translate-uk_en | 1.9 | 1.9.0 | OPUS-MT, CC-BY 4.0 |

Declared sources:
- https://argos-net.com/v1/translate-en_uk-1_4.argosmodel (index also lists IPFS CID QmbXofcXVEPX4kY8WcqHt7WzGACudXKf7VXYsFjDBy1wTs; this is not an independently measured archive SHA-256).
- https://argos-net.com/v1/translate-uk_en-1_9.argosmodel

Rights evidence: the upstream owner classified these specific package versions separately in the November 21, 2026 model-license audit: https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442 . This is more specific than the August 2 general statement in https://github.com/argosopentech/argos-translate/issues/533 . The owner notes uneven training-source documentation; verify both downloaded READMEs and all bundled components, preserve OPUS-MT attribution and notices, and resolve outstanding dataset/component obligations. Do not blanket-label both directions MIT/CC0. The official index has no license or archive SHA-256 field in either row.

Actual execution boundary: local Python 3.13.5 environment has no LibreTranslate, Argos Translate, CTranslate2, wx or installed Argos model directory. HTTPS HEAD probes for both archive URLs failed DNS resolution; no archive was obtained. No model byte hash, package content, compatibility with the chosen LibreTranslate release, local inference or translation quality is asserted.

Next qualification on an isolated supported runtime (no final product install):
1. Acquire these exact archives from the recorded sources and record SHA-256/size, package metadata, license and notices, all contained file hashes, runtime/dependency versions and exact environment. Do not automatically install arbitrary packages or enable egress at inference.
2. Stage only the two reviewed translation directions and any explicitly reviewed sentence-splitting resources. Verify cold offline startup, the adapter's /languages response, real inference in both directions, and rejection of missing directions. The configured model label and language catalog alone cannot attest the loaded weights.
3. Run independent bilingual gold cases (names, digits, ambiguity, long document, quote/markup, paragraph boundaries), evaluate meaning/format separately, then run ordinary product queue/cancel/resume/export with exact original/derivative hashes and zero remote reservation. Record native Windows/NVDA separately.

## 2026-12-01 — candidate runtime and offline-start contract

SOURCE_REVIEWED only; neither wheels nor model weights were acquired or executed.
A candidate for the existing numeric-loopback HTTP adapter is
[LibreTranslate v1.10.0](https://github.com/LibreTranslate/LibreTranslate/tree/29aea44cc80100401497fb62db813a3f3a504e84)
(released 2026-11-24). Its pyproject.toml (blob b3769bc68b269aa3fa1a94db3457aab6be4cf958)
requires **argos-translate-lt==1.12.1**, not an arbitrary release of the original
Argos distribution, and minisbd==0.9.5. The Python import remains argostranslate.
Published PyPI SHA-256 metadata, not measured local file hashes:

- libretranslate wheel: 0a246734c254e288926f65ecf1f1982d538748f560b25acc05703c6a99a59d3d
- argos_translate_lt-1.12.1-py3-none-any.whl:
  bc0649c67f59c6417909b30ccd3b7f7fbe5c6958515a6a46c4762f9bf90977f8

Sources: https://pypi.org/project/libretranslate/1.10.0/ and
https://pypi.org/project/argos-translate-lt/1.12.1/.
The latter's published attestation identifies
[the LibreTranslate fork at d382e538fc423aa3bb3b9e631e5806d28d1f02d8](https://github.com/LibreTranslate/argos-translate/tree/d382e538fc423aa3bb3b9e631e5806d28d1f02d8).
Its requirements specify ctranslate2>=4.0,<5 and sentencepiece>=0.2.0,<0.3;
these are ranges, not a fully reviewed wheel lock.

Cold-start risks established by reading those exact sources:

1. LibreTranslate init.py (2542ba4b2888eee8ba495daeded95304c212cca8)
   may update the remote package index when fewer than two packages are
   installed or force/update flags are enabled. Its boot catches exceptions;
   successful startup alone is not proof of offline execution.
2. The --load-only option filters downloadable candidates in the installer;
   it is not an installed-package allowlist or network sandbox.
3. Argos settings.py (87f87aff5b4320cf46ac9f05c400251d06e136a0)
   uses ARGOS_PACKAGES_DIR (plural), XDG_DATA_HOME, XDG_CONFIG_HOME and
   XDG_CACHE_HOME. SNAP can introduce additional package roots.
   package.py (a57045da676e05dd065b6e2ad884f870f259c504) enumerates
   package-root subdirectories. Keep unrelated models out of the qualification root.
4. Explicitly select ARGOS_MODEL_PROVIDER=OPENNMT and ARGOS_DEVICE_TYPE=cpu
   for the candidate CPU route. The fork also has remote-provider choices;
   do not inherit an existing user's configuration or credentials.
5. The default SBD path uses MiniSBD. sbd.py
   (ec8aa41eef7bff3534564c56a18b8d0ca8c020b6) can choose a bundled ONNX
   file or resolve a cache/download by language, and initializes SBDetect
   lazily. Include reviewed sentence-boundary assets for both directions;
   a successful /languages response does not test this dependency.
6. translate.py (d5b374727c2e558a6eb282168a765b44830caae9)
   constructs CTranslate2.Translator lazily from the selected package's
   model directory. Archive/tree hashes are not proof of loaded weights.

Qualification procedure (NOT_RUN): create a disposable clean environment;
pin and review the complete dependency set and runtime/SBD/model licenses;
stage only the two approved translation archives and independently approved
SBD assets; compare archive and installed trees using the existing RES-09
auditors before startup. Use separate empty configuration/data/cache roots,
no SNAP roots, no provider credentials, no update/force-update flags.
Allow only numeric loopback and enforce external egress denial for the
server and its children. Start the server on 127.0.0.1, then measure cold
inference for both directions using the existing local runtime probe,
including cancellation/resume and durable provenance. Capture actual
network observations, loaded-model evidence and runtime versions. Do not
substitute synthetic HTTP responses for inference. Review LibreTranslate's
AGPL obligations independently from fork, wheel, SBD and model licenses.
No final application build or installation is required for these checks.


## 2026-12-01 — actual archive acquisition, not inference

The local container still has no DNS resolution or engine/model files. To remove the
acquisition blocker without touching the application installation or canonical branch,
a separate standard public GitHub Actions runner executed the existing read-only
archive verifier. Diagnostic commit `dcd3423b866bb8929dbc7b147d13c899ed534d3b`;
exact product tree `e77bd91877774933fa74e4104d5b016a9d45d58c`.
[Run 46691312900](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46691312900),
[completed successful archive job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46691312900/job/142799184294)
and [metadata-only artifact](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46691312900/artifacts/15512670092).

| Direction | Actual HTTPS status | Bytes | Measured archive SHA-256 |
|---|---:|---:|---|
| en -> uk 1.4 | 200 | 119889246 | `037ebc690c0f7287bff01b09006f76707d7089134205a91ef3d823a3c73811e3` |
| uk -> en 1.9 | 200 | 76077099 | `374fd797fd403875c241d018398c77f239b092c6ba5ed7488320838fa1532850` |

Both actual downloads passed the paired metadata/version, member hashing and
ZIP-integrity verification using the existing script. The artifact digest reported
by upload-artifact is `sha256:40a6389d145050c553d425e74a07e2c03b69bf6abeeb0df13d62b052a7de5fbe`.
This is measured-unpinned acquisition evidence, not an upstream signed hash, an
approval of the licenses, or evidence of installed/loaded weights. Raw archives
were temporary and were **not** uploaded, packaged or committed.
Use the measured hashes as explicit experimental pins on a separate re-download;
if either differs, fail before extraction. Model and runtime/SBD rights remain
REVIEW_REQUIRED; actual model inference, distribution, Windows/NVDA remain NOT_RUN.


## 2026-12-01 — pinned re-acquisition, expanded model files and runtime dependencies

[Diagnostic job 142804863887](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46692896970/job/142804863887) at
`ab532f9d8e4134c04e76328dec0d57855a4fef33` verified both archive pins on a separate download,
extracted only those audited archives into an empty disposable package root, and
verified exact installed-file sets and hashes before starting the server.
[Preflight evidence](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46692896970/artifacts/15511661588)
ZIP SHA-256: `d2817cc1d034301bfa929f36e97efd3aa8caa764a0a537cad57f9c4b122b61f8`.

| Direction | File count | Expanded bytes | model/model.bin SHA-256 |
|---|---:|---:|---|
| en -> uk | 7 | 134767955 | `5c0388223ba321fc3906d34092b298d3afb2c79014285ca1d5f01eeb242fc21c` |
| uk -> en | 8 | 83972003 | `e16c5ecdf4ded1c317288186020f9cf369d1423063052c4f846ed4d630b391d1` |

Both selected package trees returned SELECTED_TREE_MATCH / PIN_MATCH.
The embedded en->uk README credits OPUS, Wiktionary/Wiktextract, Stanza,
WikiMatrix and CCAligned, but contains no blanket package license.
The uk->en README explicitly identifies the original OPUS-MT model as CC BY 4.0
and names Jörg Tiedemann and Santhosh Thottingal with their 2020 EAMT publication.
Its README title says version 1.0; actual package metadata is 1.9, which is the
audited package version. Neither archive contains a separate LICENSE file.
Retain the README notices, review each model/tokenizer/SBD component and data
obligations, and do not infer unrestricted distribution from these notices.

The actual isolated server environment installed LibreTranslate 1.10.0,
argos-translate-lt 1.12.1, MiniSBD 0.9.5, CTranslate2 4.9.1,
SentencePiece 0.2.3 and ONNX Runtime 1.32.0. Both independent server and client
venvs passed pip check. The three top-level engine wheels matched published SHA-256
pins (MiniSBD wheel `a573a3bb62349a5a7f22f6e12c8305814dbe6765d83bcb034c6f780d1e69d1df`).
Transitive pip install reports record the resolved artifacts but are not an
approved complete distribution lock. No Carr installation or build was performed.

Neither archive contains MiniSBD ONNX files. Independently staged and measured
the official MiniSBD v0.0.1 release assets, matching the release metadata pins:
- en.onnx: `6fa9f3a3b201687bd43e329b2b0736789efc97b37883b5b759b31988dca9f353`
- uk.onnx: `e4ef6e40816766834f7a7f39b068e733fe842e70babfdab699950ef01131a158`

The first runtime experiment stopped before server startup because a sysfs
interface-list assertion read the original mount's network view even though
netlink reported only loopback in the new namespace. The diagnostic workflow was
corrected to check namespace-local netlink, separate namespace identity,
absence of default routes and zero effective capabilities. This is diagnostic
infrastructure, not a production translator defect. Runtime inference is not
established by the preflight artifact.
