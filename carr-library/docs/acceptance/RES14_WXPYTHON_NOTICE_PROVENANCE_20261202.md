# RES-14 — wxPython 4.2.4 exact notice reconstruction (2026-12-02)

Scope: source notice identity, not a reproducible-wheel proof or native redistribution clearance. Base: `06a88e29f4fd0fd1ccec6558a09041f9cc20c5a5`. Both selected Windows CP311 x64 profiles use wheel SHA-256 `f48fe7b9f22c7733a06b5901559b5b7e4835fa852cbef0f620ffd0a0030aaf73`. Historical actual wheel evidence: Actions artifact 15575155224, core JSON SHA-256 `8ef0758f78f4085860c4766339e2666a9b998c21a2c6e8d5bd8b680a9c1f363d`, semantic JSON SHA-256 `a91eaa8eac8834ec45db9374eb62fbd0326e24d647509b60014708ddabe593bc`. The current qualification run [46951228559](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46951228559) separately passed actual wheel evidence; this reconstruction compared the historical exact notice digests.

## Exact source contract

- [Phoenix release](https://github.com/wxWidgets/Phoenix/tree/6573a469930db94e018509f1894cc575a3c6dbbc), tag wxPython-4.2.4. The [build config](https://github.com/wxWidgets/Phoenix/blob/6573a469930db94e018509f1894cc575a3c6dbbc/buildtools/config.py) function updateLicenseFiles combines preamble.txt, licence.txt, lgpl.txt, and sip/siplib/LICENSE, each followed by two LF characters after text-mode reading. The GPL document is copied separately but is not part of this concatenation.
- [Release announcement](https://wxpython.org/news/2025-10-28-wxpython-424-release/index.html) identifies wxWidgets v3.2.8.1; bundled libtiff and PCRE2 are separately updated. wxWidgets tag resolves to `896e4f587615b832ce27b8325357cb504997e1d3`.
- [Build requirements](https://github.com/wxWidgets/Phoenix/blob/6573a469930db94e018509f1894cc575a3c6dbbc/pyproject.toml) pin SIP 6.12.0; its release tag resolves to `4f0ca7fd43b941311e070051f637d931e17fa5d7`. The exact module LICENSE exists in both ABI source directories 13/9 and 12/16 with the same Git blob `0e4caa6b57a69369056fa2611edd7e6e390c02d4`. The ABI identity of the actual binary remains a separate question.

| Source path | Git blob | UTF-8 bytes | SHA-256 |
| --- | --- | ---: | --- |
| wxWidgets docs/preamble.txt | 2a95d6dd95ee877469dad91a3f0d2b76d078d258 | 2033 | 6941626b9c6b0be4346b8e284c85fde87b207238083e8e04ec09ad9a68c37d19 |
| wxWidgets docs/licence.txt | 0a25857e6c88e66a3c92e9db5573efb8c9d27a58 | 2497 | e8453be21aea2b7cc9a39d5b0475190bbfa0a60605b4178377590b94d9c43eae |
| wxWidgets docs/lgpl.txt | 5bc8fb2c8f757e34a0d8f4644f589d57609e213f | 25383 | b7993225104d90ddd8024fd838faf300bea5e83d91203eab98e29512acebd69c |
| SIP sipbuild/module/source/13/9/LICENSE | 0e4caa6b57a69369056fa2611edd7e6e390c02d4 | 1300 | 3859cfca971e429d6b79bdfeb1dc9e43aa9592f7295bf28fdd62824097909383 |
| Phoenix wx/lib/pubsub/LICENSE_BSD_Simple.txt | 9a7ace03f2ee7236369221a998228996a5ac4800 | 1313 | 42b972151ea0ca1fba614bec8a057abafba9aefca49130e1d86473aad33a2950 |

Exact connector-read source contents were hashed (SHA-256 implementation self-tested against the standard abc vector). Concatenation reproduces `wxpython-4.2.4.dist-info/licenses/LICENSE.txt` exactly: UTF-8/LF, 31221 bytes, SHA-256 `0d5cca7fb8ee32d9313e3b1660a009846caaef4fe166e493c7ca4dfd95a0ab5c`. Alternative CRLF and CP1252 encodings do not match. PubSub separately matched 1313 bytes, SHA-256 and Git blob (local hashlib/git hash-object). Both historical profiles record these same two notices. Thus 2/2 notice document identities are established. The legal text identifies wxWindows Library Licence 3.1 with the LGPL exception, and the SIP and PubSub notices are two-condition BSD-style texts. Native libtiff, PCRE2 and the full linked dependency/license inventory, exact legal expression and redistribution review remain OPEN. No final compilation, install or signature was performed.

## Independent reproduction (read-only, no install)

Run from an environment with network access. The following recipe checks the five pinned files before concatenation. Local direct network replay was NOT_RUN in this session (DNS unavailable); the connector-based exact reconstruction and PubSub hash check were executed as described above.

```python
from hashlib import sha256
from urllib.request import urlopen

W = "https://raw.githubusercontent.com/wxWidgets/wxWidgets/896e4f587615b832ce27b8325357cb504997e1d3/docs/"
S = "https://raw.githubusercontent.com/Python-SIP/sip/4f0ca7fd43b941311e070051f637d931e17fa5d7/"
P = "https://raw.githubusercontent.com/wxWidgets/Phoenix/6573a469930db94e018509f1894cc575a3c6dbbc/"
inputs = [
    (W + "preamble.txt", 2033, "6941626b9c6b0be4346b8e284c85fde87b207238083e8e04ec09ad9a68c37d19"),
    (W + "licence.txt", 2497, "e8453be21aea2b7cc9a39d5b0475190bbfa0a60605b4178377590b94d9c43eae"),
    (W + "lgpl.txt", 25383, "b7993225104d90ddd8024fd838faf300bea5e83d91203eab98e29512acebd69c"),
    (S + "sipbuild/module/source/13/9/LICENSE", 1300, "3859cfca971e429d6b79bdfeb1dc9e43aa9592f7295bf28fdd62824097909383"),
    (P + "wx/lib/pubsub/LICENSE_BSD_Simple.txt", 1313, "42b972151ea0ca1fba614bec8a057abafba9aefca49130e1d86473aad33a2950"),
]
def read_exact(url, size, expected):
    with urlopen(url, timeout=30) as response:
        raw = response.read(size + 1)
    if len(raw) != size or sha256(raw).hexdigest() != expected:
        raise ValueError("source notice identity differs: " + url)
    return raw

raw = [read_exact(*record) for record in inputs]
combined = "".join(
    part.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n") + "\n\n"
    for part in raw[:4]
).encode("utf-8")
if len(combined) != 31221 or sha256(combined).hexdigest() != "0d5cca7fb8ee32d9313e3b1660a009846caaef4fe166e493c7ca4dfd95a0ab5c":
    raise ValueError("compound notice differs")
print("2/2 notice identities PASS")
```

Redistribution clearance: NOT_ESTABLISHED. SBOM and locks are unchanged by this evidence record.


## Qualification follow-up — selected wheel notice expression

The original evidence document above was recovered byte-for-byte from #1292 in commit 970d95edfae5fb572d4ca99c611011246054e810 (original blob 9cd56092460c827f6e74236cc756f59f4887a643). This follow-up resolves the notice-expression portion, not the native dependency inventory. The exact upstream wxWidgets licence.txt states GNU Library GPL v2 or later plus the wxWindows 3.1 exception. SIP's module LICENSE and the included PubSub notice each state the two-clause BSD conditions. The [SPDX wxWindows entry](https://spdx.org/licenses/wxWindows.html) is deprecated in favor of a base license plus [WxWindows-exception-3.1](https://spdx.org/licenses/WxWindows-exception-3.1.html). The exact reviewed notice expression is therefore:

`LGPL-2.0-or-later WITH WxWindows-exception-3.1 AND BSD-2-Clause`

This is the existing reviewed-embedded:LICENSE contract (notice-level scope). It does not assert that every linked native dependency is covered by this expression. The exact selected wheel hash is present in the wxPython 4.2.4 block of both current CP311 locks; both license inventory rows must match their exact paths and digests, readable nonblank flags, and the parser-returned legacy License field SHA-256 `89643cd33e971bdf98244c8ab7060c6e26d973919d5ac4e2d7c2489013688e65`. Both profile records from historical artifact 15575155224 matched the pinned JSON hashes above; 2 positive and 42 negative projected-contract tests passed using those historical records and synthetic mutations. Before the new table row, both positive cases were refused. This is not a new binary wheel download. New candidate repository tests, full CI, native inventory, external rights approval, final build/install/signing and actual rollback: NOT_RUN or NOT_ESTABLISHED. Both lock files unchanged; only the wxPython row in each SBOM was modified.
