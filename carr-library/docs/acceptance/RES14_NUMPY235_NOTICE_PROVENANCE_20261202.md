# RES-14 — NumPy 2.3.5 selected Windows wheel notice qualification (2026-12-02)

Scope: package notice declaration for the exact locked CP311 Windows x64 wheel, **not** native-dependency clearance, reproducible wheel/build attestation, or authorization to redistribute. Base `1c80f82bc0c3cac8b279b77be4273152ac64e0b5`. The core profile already carries the distinct NumPy 2.4.6 wheel's publisher License-Expression; this change does not transfer it to 2.3.5 or alter the core profile.

## Exact source and historical evidence

Historical actual selected-wheel evidence: Actions artifact 15575155224, semantic-wheel-evidence.json. Wheel `numpy-2.3.5-cp311-cp311-win_amd64.whl`, SHA-256 `a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c`. Four text notices and no missing declared files. The old License header is retained in the historical report only as a 4096-character preview plus full SHA-256; the preview is not the whole field.

Exact NumPy upstream revision: [c3d60fc8393f3ca3306b8ce8b6453d43737e3d90](https://github.com/numpy/numpy/tree/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90).
- [LICENSE.txt](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/LICENSE.txt) (Git blob f37a12cc4cccf83af4517809791777e71c1df2a9), [LICENSES_bundled.txt](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/LICENSES_bundled.txt) (b3d8aa8bed06eb259663551a13223bd851771b26) and [Windows wheel notice](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/tools/wheels/LICENSE_win32.txt) (aed96845583b47ea6f8add359a4392243259eabc). The [build script](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/tools/wheels/cibw_before_build.sh) appends the bundled and Windows notices.
- The normalized test fixture concatenates these three source documents with the explicit LF separator before the bundled file. Convert main and bundled source files to CRLF, leave the separator and Windows file LF. Exact 46,841-byte result: `596b953e1dcbe829b32ae444387efa15003fc6abdeca8a2179f364a6364c286e`.
- For the parser-returned legacy License field, normalize the fixture to LF and replace each LF with LF plus nine spaces, including **both terminal folded lines**. Exact 55,325 UTF-8 bytes: `9c6fafd6916bb00a57a06ce44af52ee0ab2b7c89a382156c1a2ee83d465e9cd9`. This was reconstructed from public source, not invented from the preview.
- [libdivide license](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/numpy/_core/include/numpy/libdivide/LICENSE.txt), CRLF 1039 bytes `d544761558b510866c21f7e8a2d5716fca76e0b98117e3b6b86314db7244d150` matches the historical wheel path `numpy/_core/include/numpy/random/LICENSE.txt`. This proves bytes, not source layout or code identity.
- [masked arrays license](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/numpy/ma/LICENSE), CRLF 1616 bytes `d78dbb208b80d92b4d333e41a4baae50d12444f46e53199fa7726a91de6e2da7`.
- [random license](https://github.com/numpy/numpy/blob/c3d60fc8393f3ca3306b8ce8b6453d43737e3d90/numpy/random/LICENSE.md), CRLF 3582 bytes `b4bc2f4fa1c95778f1ed3dd8f14706bece399475b978f9f34b5d3cd72521b48a`.

All four source-to-historical-wheel notice digests and the full legacy field digest matched during this review. A new actual-wheel replay on the candidate and Windows/Linux CI must still be recorded independently.

## Notice expression rationale

`BSD-3-Clause AND MIT AND Zlib AND BSD-3-Clause-Open-MPI AND (GPL-3.0-or-later WITH GCC-exception-3.1) AND (NCSA OR BSD-3-Clause)`

- NumPy, masked arrays, lapack-lite, and OpenBLAS: BSD-3-Clause.
- dragon4: MIT; libdivide: Zlib.
- Windows notice: LAPACK BSD-3-Clause-Open-MPI; GCC runtime GPL-3.0-or-later with the stated GCC-exception-3.1.
- Random notice offers NCSA OR BSD-3-Clause; preserve the choice rather than treating both as simultaneous requirements.
- Meson, spin and tempita are explicitly described by the bundled source notice as repository/sdist files not installed in built NumPy packages. They are not added as runtime obligations solely on the basis of that paragraph.

No claim is made that this expression exhausts every compiled native component, or that the conditions of the GCC exception have been established for the final distribution. Inspect the actual DLLs, versions, binary provenance, corresponding source and notices, and the final distribution profile separately. Keep the product redistribution gate NOT_ESTABLISHED. No installer, runtime binary, private data or lock-file changes are part of this candidate.

## Reproduction

From carr-library, run `python -m pytest -q tests/packaging/test_res14_wheel_license_evidence.py`. The exact reconstruction test checks both digest contracts; the existing parameterized embedded-license test checks the four member paths/hashes, identity, conflicts, inventory and marker. Additional tests refuse absent, duplicated, changed, truncated and differently folded legacy fields. The actual wheelhouse audit must independently test the exact selected wheel.
