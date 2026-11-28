# Windows x64 / CPython 3.11 wheelhouse preflight (candidate)

## Integrated desktop build update — 2026-11-26

The current application pins pypdf 7.1.1 (publisher wheel SHA256 `04c5680d4b4cfa04ab505b09393fc949860c34a4dad6565284d11a2f5c3ce8b1`), replacing the historical synthetic-only 5.9.0 smoke pin. The offline PDF smoke and tampered-wheel test use that same pin. The native uv resolver/SBOM wrappers now pin uv 0.13.9, upstream commit `6b2d39dcc390293d51c9c0d2bbcd650f4bcbfdce` (MIT/Apache-2.0), and preserve hash verification, Windows target selection and negative checks. The earlier evidence below remains historical. Current packaging entrypoints and offline installation instructions are in `docs/RUNNING.md`; application wheels retain all vendored license files.


Reuse upstream uv 0.10.0 (MIT/Apache-2.0, https://github.com/astral-sh/uv/tree/0ba432459aa4e84d793fd8cfc98d13cf619316bb) from PR #35 and packaging 25.0 (Apache-2.0/BSD-2-Clause, https://github.com/pypa/packaging/tree/f58537628042c7f29780b9d33f31597e7fc9d664) for PEP 508 root requirement parsing. Build tools only, not new application dependencies. Use reviewed, already available binaries; no automatic download or source build.

From carr-library, `python packaging/windows_wheelhouse.py approved-roots.in approved-wheelhouse windows.lock --approved-manifest approved.json` resolves a hash-pinned Windows x64 / CPython 3.11 target using uv's existing resolver and hash-mode dry run. Supply one exact named version per line in the root requirements and a directory of approved wheels, with upstream provenance and hashes reviewed separately. The required external approval JSON is a nonempty object mapping each exact wheel filename to its independently approved lowercase 64-character SHA256. Include every wheel and no other files. Do not generate the approval from the same untrusted staging directory. The manifest and output must be outside the wheelhouse. Native packaging.parse_wheel_filename validates names and uv resolves dependencies; the wrapper checks inventory and hashes before invoking uv, checks generated hashes against the approval and rechecks staging bytes before publishing. Run in a network-disabled environment for stronger isolation. Do not use untrusted inputs or mutable wheelhouses; uv offline flags do not replace OS isolation, and hashes generated from local wheels are not independent proof of upstream authenticity. No source distribution builds or interpreter downloads. The output is a target resolution candidate, not an installer or a security approval. Existing locks are preserved.

## Evidence (historical initial candidate)

`python -m unittest discover -s tests/packaging -p test_windows_wheelhouse.py -v` on Linux / CPython 3.13.5 / uv 0.10.0 / packaging 25.0: 7 tests passed, exit 0, 11.506 s. Actual uv subprocesses resolved a local distribution-provided pip 25.1.1 universal wheel (SHA256 20568e5d750393b2a331d6b261886cbe5d62aca3f54d49a39815b7474d34cd9c) and synthetic tagged transitive wheels. Windows-only dependency selected; Linux-only wheel, wrong Python ABI, absent dependency and direct root URL rejected; preexisting lock preserved. uv warned the host Python 3.11 interpreter was absent; it used 3.13.5 for build context, with builds disabled. Target tags were explicitly enforced in the negative cases. No Windows binary execution, actual installation or isolated network observation.

## Semantic model packaging

FastEmbed 0.9.1 upstream commit https://github.com/qdrant/fastembed/tree/2099c36036115e689ea9b3b5bf1aafa79dc01190 (Apache-2.0), reviewed pyproject.toml: Windows Python 3.11 resolution must include ONNX Runtime (>=1.17.0, excluding 1.20.0, 1.24.0, 1.24.1), numpy>=1.23.2, tokenizers, pillow, huggingface-hub, mmh3, py-rust-stemmers and remaining transitive dependencies. The source build backend requires uv_build>=0.13.0,<0.14.0, not established in the current offline environment. Prefer an independently verified wheel built from the reviewed revision; do not silently substitute a same-version wheel of unknown provenance. Keep semantic model dependencies optional and separate from core search. PR #37 handles model manifest validation. PR #46 separately pins MiniLM revision and three publisher large-file hashes and tests the Hub checksum API. Actual weights and live full-repository verification remain unavailable; no model package or real inference tested. No training, paid API, private corpus or automatic download.

Full integrated dependency lock, actual Windows wheels/installer, real offline installation, ONNX inference, NVDA and independent acceptance remain NOT_RUN. PR #19's old pypdf smoke pin is not a release-approved runtime pin. Do not use this candidate to bypass those gates or the authorized CI restriction.

## 2026-11-26 approved-inventory regression

At prior exact head `38b355bbd7a76afbcfc8b670dabcbde4d1c09913`, seven existing tests passed (9.244 s, exit 0). A separate executable reproduction created a valid synthetic native wheel, recorded its SHA256, appended a benign ZIP member after approval, then ran the original resolver. Actual uv returned success and the generated lock included the changed (unapproved) digest. This is an approval-boundary gap, not a bug in uv's resolver; the earlier documentation explicitly assumed separately reviewed bytes.

The updated wrapper retains the real uv 0.10.0 resolver and reuses packaging 25.0 `parse_wheel_filename`. Local `packaging/utils.py` Git blob `23450953df74eccd9c13cd2a955ce09d1f968565` exactly matches the reviewed upstream commit `f58537628042c7f29780b9d33f31597e7fc9d664`. SHA256 uses Python 3.11+ standard-library `hashlib.file_digest`. No new dependency or resolver implementation. Review also rechecked eight upstream cairnsearch blobs (including MIT LICENSE) at the pinned PR17 and publisher revisions; no modification to those files.

`python -m unittest discover -s tests/packaging -p test_windows_wheelhouse.py -v` on Linux CPython 3.13.5: **12 passed, 0 failed, 0 skipped, exit 0, 11.989 s**. Seven existing target cases retained; five added regression methods cover changed valid wheel, added/missing wheel, invalid/duplicate/case-colliding approval JSON and mutation after a genuine uv dry run (injected via test hook). Actual local distro pip wheel verified against the prior known SHA256 and resolved with actual uv. Synthetic test wheels are not Windows execution. Tested blobs: implementation `7688d1ac85239bfd3c72dd4b965649793cf5ab39`; tests `47d5f306cbd8c837353290491258da757e7c37c5`. Exact GitHub readback matches both.

Trust boundary: approval must be independently reviewed and protected from modification; this code does not authenticate the approver, assess licensing or malware, protect against concurrent privileged writers/TOCTOU, or replace OS-level network isolation. Use a quiescent, access-controlled wheelhouse. Generated lock is still a candidate, not the release lock. No actual Windows installation, unified runtime wheelhouse, model inference, CI or release result established.

## Optional active Word binding

Both Windows profiles additionally admit the exact `comtypes==1.5.0`
wheel recorded in `word-com-binding.json`. The desktop inventory has 22
dependencies and the semantic inventory has 57. All earlier pins, including
each profile's NumPy version, are retained. The addition has no upstream
runtime dependencies; it is a manually reviewed SBOM addition, not a new uv
resolution. `pip --require-hashes` verifies the published wheel identity.
The upstream MIT notice is copied by the existing bundle notice inventory.

The Python `word` extra applies only to Windows. Microsoft Word is not
distributed or launched by installing this binding. Binding import and API
shape checks do not establish that a real Office session, document mutation,
or NVDA interaction was exercised.

## Installed signed-update client

Both Windows profiles include the six existing `trusted-client` requirements:
`cryptography==50.0.2`, `cffi==2.1.1`, `tuf==7.0.1`,
`securesystemslib==1.6.0`, `urllib3==2.8.0` and `pycparser==3.12`.
The Windows wheel identities and license members are retained in
`trusted-client-dependencies.json`. The desktop profile adds three missing
packages for 22 pins; the semantic profile adds two for 57. Its existing
urllib3 pin and both admitted hashes remain unchanged.

All earlier lock pins, root requirements and dependency edges remain present.
The semantic urllib3 SBOM entry retains its original reference and marker and
gains the reviewed hash/license metadata. Other existing component objects
remain unchanged. This additive closure reuses the current reviewed wheels;
it is not represented as a newly executed resolver run.

The installed client has its verification dependencies available without a
separate manual package installation. Trusted-root approval, signed release
metadata, account policy and managed activation retain their existing gates.
