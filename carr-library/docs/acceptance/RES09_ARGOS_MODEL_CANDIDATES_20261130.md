# RES-09: exact Ukrainian/English model candidates (2026-11-30)

Status: DECLARED_DIRECTION / UPSTREAM_RIGHTS_EVIDENCE; actual weights and runtime NOT_RUN. No package is adopted or distribution-cleared by this note.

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
