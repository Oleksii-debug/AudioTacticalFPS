# Actual signed-client success on source8ad6: original evidence

This evidence-only package preserves the first Windows job-log capture and exact terminal metadata for [run47587810338](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47587810338), attempt1, source **8ad6aaa133e2c3659032ac4ddb28f17471a8119f**, root tree **5d7cd9d809f287580183df1976f78f04622ef356**. Existing coordination is [7448408975](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2227#issuecomment-7448408975).

## Actual terminal results

- Windows job **145886883923**: **SUCCESS**, completed **2026-12-06T00:32:59Z**.
- Linux job **145886883761**: **SUCCESS**, completed **2026-12-06T00:31:32Z**.
- Overall run: **SUCCESS**, updated **2026-12-06T00:32:59Z**.

Windows step5 completed the eleven whole signed-client/security modules with **233 PASS /0 FAIL /0 SKIP**, and the strict final footer says11 completed,11 passing,0 failing. This includes the corrected `tests/security/test_independent_review_boundaries.py` module: **5 PASS /0 FAIL /0 SKIP**, pytest exit0. All five IDs, including both `[close]` and `[deadline]`, are present as PASSED in the original log.

The exact8ad6 fixture has Git blob **529ba909201701dd2eba89225b987bd092c21a06**, SHA-256 **273935609be221b1707b00964eb6bca09271c5d67e914c2c5ae130d765890b2d**. It byte-matches the accepted source-only PR2555 postimage.

Windows step6 installed the desktop profile successfully. Step7 completed the real Windows Credential Manager anchor round trip, **1 PASS /0 FAIL /0 SKIP**, through its existing strict module. Step8 completed **10 native UI checks**, including real Help routing, accessible status controls, readable terms/profile, explicit checkbox acceptance and durable verification of the reviewed signed grant. The native receipt identifies the installed `site-packages/carr_library/ui/trust_status.py`.

The same native receipt explicitly retains **NVDA:NOT_RUN**, **production_authority:NOT_CONFIGURED** and **production_installer_upgrade:NOT_RUN**. This is the actual selected signed-client route, not full-product, canonical-owner, human NVDA or production rollout acceptance.

Linux success is established by its terminal job/step metadata. Windows-only steps6–8 were skipped on Linux as declared by that route. No Linux log was captured, and no Linux case total is inferred here.

## Unchanged originals

The Windows log was captured **once**, after terminal success and after checking current coordination for an existing capture. No artifact download, rerun, test execution, workflow dispatch or source correction was performed by this monitoring lane.

`windows-job-145886883923-original.log` preserves **121094 bytes**, UTF-8 BOM, **1116 CRLF** and its terminal newline. SHA-256:

`d532bf8c1056cc415605eda665f6dd2fb9dcbeaa8d93ce526a553a7ed117cbfb`

The archive also preserves the exact terminal run JSON, exact two-job JSON, fixture identity/content, capture receipt and finite result summary. The result summary includes every corrected case ID, every module receipt and the full native JSON. All six files remain byte-for-byte unchanged.

The old f921 Windows4PASS/1FAIL and local baseline5PASS/fixed5PASS retain their separate identities in [prior evidence2772fb53](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/2772fb5308f0609e4471f91ae49a8f0e99162b69/carr-library/docs/acceptance/res15-signed-client-deadline-fixture-20261206). This package adds a genuine later Windows5PASS on8ad6; it does not rewrite any earlier outcome.

## Archive integrity

`original-evidence.zip.base64` is standard Base64 with one trailingLF. The ZIP contains **6 members /153546 original uncompressed bytes**.

- Decoded ZIP: **30134 bytes**, SHA-256 **c19da021862fd138ab1e7b7e533316a30605911ce5c9600f176889bd7c80343c**.
- Encoded file: **40181 bytes**, SHA-256 **9c9deecb7c208be8711a46975791b1c416bb0aa9f2b2d7a4c0da475011d8cb88**.

`archive-manifest.json` lists each original member's exact size and SHA-256. Decode with Python:

```python
from pathlib import Path
import base64, hashlib

encoded = Path("original-evidence.zip.base64").read_bytes()
assert hashlib.sha256(encoded).hexdigest() == "9c9deecb7c208be8711a46975791b1c416bb0aa9f2b2d7a4c0da475011d8cb88"
archive = base64.b64decode(encoded)
assert hashlib.sha256(archive).hexdigest() == "c19da021862fd138ab1e7b7e533316a30605911ce5c9600f176889bd7c80343c"
Path("original-evidence.zip").write_bytes(archive)
```

The archive commit has sole parent8ad6 and adds only this acceptance directory on `evidence/res15-signed-client-8ad6-native-9e5c-20261206`. It changes no product/control file or source/owner/consumer ref, and creates no receiving dependency or additional qualification.
